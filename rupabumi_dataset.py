"""Rupabumi: pembuat paket dataset GIS terbuka per provinsi dan kab/kota (Indonesia).
Sumber: Overture Maps (OSM dll.), Copernicus DEM, ESA WorldCover, Hansen GFC, JRC GSW, Meta HRSL.
Tanpa Google Earth Engine. Semua unduhan dari bucket resmi tanpa akun."""
import os, re, sys, math, glob, json, shutil, zipfile, datetime, warnings, traceback, gc
import numpy as np, pandas as pd, geopandas as gpd, shapely, pyogrio
import pyarrow as pa, pyarrow.parquet as pq, pyarrow.compute as pc, pyarrow.dataset as ds
import s3fs, rasterio, contourpy
from rasterio.merge import merge
from rasterio.mask import mask
from concurrent.futures import ThreadPoolExecutor
warnings.filterwarnings('ignore')

CFG = dict(OUT='/content/drive/MyDrive/Rupabumi_Dataset', CACHE='/content/cache', WORK='/content/work',
           CACHE_DRIVE=True, REL='2026-12-16.0', SHP_PROV=['63'], HAPUS_CACHE_BANGUNAN=True)
IDN = [94.7, -11.2, 141.2, 6.3]
os.environ.update(AWS_NO_SIGN_REQUEST='YES', GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',
                  CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif,.vrt', GDAL_HTTP_MAX_RETRY='5', GDAL_HTTP_RETRY_DELAY='3')
def P(*a): return os.path.join(*a)
def log(*a): print(datetime.datetime.now().strftime('%H:%M:%S'), *a, flush=True)

# ---------------- ruang ----------------
def cek_ruang(perlu_gb=55):
    os.makedirs(CFG['OUT'], exist_ok=True)
    t, u, f = shutil.disk_usage(CFG['OUT'])
    log(f"Ruang di tujuan: terpakai {u/1e9:.1f} GB, sisa {f/1e9:.1f} GB dari {t/1e9:.1f} GB")
    t2, u2, f2 = shutil.disk_usage('/content' if os.path.isdir('/content') else '/')
    log(f"Disk kerja sementara: sisa {f2/1e9:.1f} GB")
    if f/1e9 < perlu_gb: log(f"PERINGATAN: sisa ruang di bawah {perlu_gb} GB. Semua provinsi sampai kab/kota diperkirakan sekitar 45 GB.")
    return f/1e9

# ---------------- Overture ----------------
def ekstrak(theme, typ, out, cols=None, country=None, bbox=None):
    bb = bbox or IDN
    fs = s3fs.S3FileSystem(anon=True, default_block_size=8*2**20)
    files = fs.ls(f"overturemaps-us-west-2/release/{CFG['REL']}/theme={theme}/type={typ}")
    def hits(md):
        names = [md.schema.column(i).path for i in range(md.num_columns)]
        ix = {n: names.index(n) for n in ['bbox.xmin', 'bbox.ymin', 'bbox.xmax', 'bbox.ymax']}
        h = []
        for r in range(md.num_row_groups):
            g = md.row_group(r); s = {k: g.column(i).statistics for k, i in ix.items()}
            try:
                if s['bbox.xmin'].min > bb[2] or s['bbox.xmax'].max < bb[0] or s['bbox.ymin'].min > bb[3] or s['bbox.ymax'].max < bb[1]: continue
            except Exception: pass
            h.append(r)
        return h
    def work(f):
        pf = pq.ParquetFile(f, filesystem=fs); tabs = []
        for r in hits(pf.metadata):
            t = pf.read_row_group(r, columns=cols); b = t.column('bbox')
            m = pc.and_(pc.and_(pc.less_equal(pc.struct_field(b, 'xmin'), bb[2]), pc.greater_equal(pc.struct_field(b, 'xmax'), bb[0])),
                        pc.and_(pc.less_equal(pc.struct_field(b, 'ymin'), bb[3]), pc.greater_equal(pc.struct_field(b, 'ymax'), bb[1])))
            if country: m = pc.and_(m, pc.equal(t.column('country'), country))
            t = t.filter(m)
            if t.num_rows: tabs.append(t)
        return tabs
    tmp = out + '.tmp'; w = None; n = 0
    with ThreadPoolExecutor(8) as ex:
        for tabs in ex.map(work, files):
            for t in tabs:
                if w is None: w = pq.ParquetWriter(tmp, t.schema, compression='zstd')
                w.write_table(t.cast(w.schema) if t.schema != w.schema else t); n += t.num_rows
    if w: w.close(); os.replace(tmp, out)
    log('cache', os.path.basename(out), n, 'baris')
    return n

BASIS = [('divisions', 'division_area', 'ov_division_area', None, 'ID'), ('divisions', 'division', 'ov_division_pts', None, 'ID'),
         ('transportation', 'segment', 'ov_segment', ['id', 'names', 'subtype', 'class', 'road_surface', 'geometry', 'bbox'], None),
         ('base', 'water', 'ov_water', None, None), ('places', 'place', 'ov_places', None, None), ('base', 'infrastructure', 'ov_infra', None, None),
         ('base', 'land_use', 'ov_landuse', None, None), ('base', 'land', 'ov_land', None, None)]
def siapkan_cache():
    C = CFG['CACHE']; os.makedirs(C, exist_ok=True)
    DC = P(CFG['OUT'], '_cache_overture'); 
    for th, ty, nm, cols, ctry in BASIS:
        lok = P(C, nm + '.parquet'); drv = P(DC, nm + '.parquet')
        if os.path.exists(lok): continue
        if CFG['CACHE_DRIVE'] and os.path.exists(drv):
            log('salin cache dari Drive', nm); shutil.copy(drv, lok); continue
        log('unduh Overture', th, ty); ekstrak(th, ty, lok, cols, ctry)
        if CFG['CACHE_DRIVE']: os.makedirs(DC, exist_ok=True); shutil.copy(lok, drv)
    if not os.path.exists(P(C, 'batas_dasar.gpkg')): buat_batas()

def cache_bangunan(kode, bbox):
    out = P(CFG['CACHE'], f'bangunan_{kode}.parquet')
    if not os.path.exists(out):
        log('unduh bangunan Overture untuk provinsi', kode)
        ekstrak('buildings', 'building', out, ['id', 'geometry', 'bbox', 'subtype', 'class', 'height', 'num_floors', 'sources'], None,
                [bbox[0]-0.01, bbox[1]-0.01, bbox[2]+0.01, bbox[3]+0.01])
    return out

# ---------------- batas ----------------
KODE = {'Aceh':'11','Sumatera Utara':'12','Sumatera Barat':'13','Riau':'14','Jambi':'15','Sumatera Selatan':'16','Bengkulu':'17','Lampung':'18','Kepulauan Bangka Belitung':'19','Kepulauan Riau':'21','Daerah Khusus Ibukota Jakarta':'31','Jawa Barat':'32','Jawa Tengah':'33','Daerah Istimewa Yogyakarta':'34','Jawa Timur':'35','Banten':'36','Bali':'51','Nusa Tenggara Barat':'52','Nusa Tenggara Timur':'53','Kalimantan Barat':'61','Kalimantan Tengah':'62','Kalimantan Selatan':'63','Kalimantan Timur':'64','Kalimantan Utara':'65','Sulawesi Utara':'71','Sulawesi Tengah':'72','Sulawesi Selatan':'73','Sulawesi Tenggara':'74','Gorontalo':'75','Sulawesi Barat':'76','Maluku':'81','Maluku Utara':'82','Papua':'91','Papua Barat':'92','Papua Selatan':'93','Papua Tengah':'94','Papua Pegunungan':'95','Papua Barat Daya':'96'}
def slug(s): return re.sub(r'[^a-z0-9]+', '_', s.lower()).strip('_')
def buat_batas():
    C = CFG['CACHE']; OUT = P(C, 'batas_dasar.gpkg')
    d = pd.read_parquet(P(C, 'ov_division_pts.parquet'), columns=['id', 'geometry', 'subtype', 'names', 'local_type', 'hierarchies', 'population', 'wikidata'])
    d['nama'] = d.names.map(lambda x: x['primary'])
    d['jenis'] = d.local_type.map(lambda x: dict(x).get('en') if x is not None else None)
    def hier(h, st):
        if h is None or len(h) == 0: return None
        for e in h[0]:
            if e['subtype'] == st: return e['name']
    for st, col in [('region', 'provinsi'), ('county', 'kabkota'), ('localadmin', 'kecamatan')]:
        d[col] = d.hierarchies.map(lambda h: hier(h, st))
    d['kode_prov'] = d.provinsi.map(KODE)
    a = pd.read_parquet(P(C, 'ov_division_area.parquet'), columns=['division_id', 'geometry', 'subtype', 'class'])
    a = a[a['class'] == 'land'].merge(d.drop(columns=['geometry', 'names', 'local_type', 'hierarchies']).rename(columns={'subtype': 'st_d'}), left_on='division_id', right_on='id')
    a['geometry'] = shapely.from_wkb(a.geometry)
    A = gpd.GeoDataFrame(a, geometry='geometry', crs=4326)
    keep = ['nama', 'jenis', 'provinsi', 'kode_prov', 'kabkota', 'kecamatan', 'wikidata', 'population']
    prov = A[A.subtype == 'region'].copy(); prov['kode_prov'] = prov.nama.map(KODE); prov['slug'] = prov.kode_prov + '_' + prov.nama.map(slug)
    kab = A[A.subtype == 'county'].copy(); kab['slug'] = kab.nama.map(slug); kab['luas'] = kab.to_crs(6933).area
    dup = kab.duplicated(['slug', 'kode_prov'], keep=False)
    for (sl, kp), g in kab[dup].groupby(['slug', 'kode_prov']):
        o = g.sort_values('luas').index
        kab.loc[o[0], ['slug', 'nama']] = ['kota_' + sl, 'Kota ' + kab.loc[o[0], 'nama']]
        for i in o[1:]: kab.loc[i, ['slug', 'nama']] = ['kabupaten_' + sl, 'Kabupaten ' + kab.loc[i, 'nama']]
    kec = A[A.subtype == 'localadmin']; desa = A[A.subtype.isin(['locality', 'neighborhood', 'macrohood'])]
    Pt = d[d.subtype == 'locality'].copy(); Pt['geometry'] = shapely.from_wkb(Pt.geometry); Pt = gpd.GeoDataFrame(Pt, geometry='geometry', crs=4326)
    for L, df, cols in [('provinsi', prov, ['kode_prov', 'nama', 'slug', 'wikidata']), ('kabkota', kab, ['nama', 'provinsi', 'kode_prov', 'slug', 'wikidata', 'population']),
                        ('kecamatan_sebagian', kec, keep), ('desa_kelurahan_poligon_sebagian', desa, keep + ['subtype']),
                        ('desa_kelurahan_titik', Pt, ['nama', 'jenis', 'provinsi', 'kode_prov', 'kabkota', 'kecamatan', 'population', 'wikidata'])]:
        gpd.GeoDataFrame(df[cols + ['geometry']], geometry='geometry', crs=4326).to_file(OUT, layer=L, driver='GPKG')
    log('batas siap', len(prov), 'provinsi', len(kab), 'kab/kota')

# ---------------- vektor ----------------
def baca(src, b, cols):
    f = (pc.field(('bbox', 'xmin')) <= b[2]) & (pc.field(('bbox', 'xmax')) >= b[0]) & (pc.field(('bbox', 'ymin')) <= b[3]) & (pc.field(('bbox', 'ymax')) >= b[1])
    df = ds.dataset(src).to_table(columns=cols, filter=f).to_pandas(); df['geometry'] = shapely.from_wkb(df.geometry)
    return gpd.GeoDataFrame(df, geometry='geometry', crs=4326)
def samakan(x, d):
    if x is None or x.is_empty: return shapely.Point()
    parts = [q for p in shapely.get_parts(x) for q in shapely.get_parts(p) if shapely.get_dimensions(q) == d]
    if not parts: return shapely.Point()
    if len(parts) == 1: return parts[0]
    return {0: shapely.MultiPoint, 1: shapely.MultiLineString, 2: shapely.MultiPolygon}[d](parts)
def potong_v(g, poly):
    if g.empty: return g
    g = g[g.intersects(poly)].copy(); inside = g.within(poly)
    if (~inside).any():
        dim = shapely.get_dimensions(g.loc[~inside].geometry.values)
        cl = shapely.intersection(g.loc[~inside].geometry.values, poly)
        g.loc[~inside, 'geometry'] = [samakan(x, d) for x, d in zip(cl, dim)]
    return g[~g.geometry.is_empty & g.geometry.notna()]
def nama(x):
    try: return x['primary']
    except Exception: return None
def tulis(g, path, L, shp=False):
    if g is None or g.empty: return 0
    g = g.copy()
    for c in g.columns:
        if c != 'geometry' and g[c].dtype == object: g[c] = g[c].map(lambda v: v if v is None or isinstance(v, (str, int, float, bool)) else str(v))
    gt = g.geometry.geom_type.replace({'MultiPolygon': 'Polygon', 'MultiLineString': 'LineString', 'MultiPoint': 'Point'}); n = 0
    for t, suf in [('Point', 'titik'), ('LineString', 'garis'), ('Polygon', 'poligon')]:
        s = g[gt == t]
        if s.empty: continue
        if t == 'Polygon': s = s.set_geometry(s.geometry.map(lambda x: x if x.geom_type == 'MultiPolygon' else shapely.MultiPolygon([x])))
        if t == 'LineString': s = s.set_geometry(s.geometry.map(lambda x: x if x.geom_type == 'MultiLineString' else shapely.MultiLineString([x])))
        nm = L if gt.nunique() == 1 else f'{L}_{suf}'
        s.to_file(path, layer=nm, driver='GPKG'); n += len(s)
        if shp:
            sd = P(os.path.dirname(path), 'shp'); os.makedirs(sd, exist_ok=True)
            s2 = s.copy(); s2.columns = [c[:10] for c in s2.columns]; s2.to_file(P(sd, nm + '.shp'), driver='ESRI Shapefile', encoding='utf-8')
    return n
JALAN = {'motorway':'jalan tol','trunk':'jalan arteri utama (trunk)','primary':'jalan arteri (primary)','secondary':'jalan kolektor (secondary)','tertiary':'jalan lokal utama (tertiary)','unclassified':'jalan lokal (unclassified)','residential':'jalan lingkungan (residential)','living_street':'jalan lingkungan kecil','service':'jalan akses/servis','track':'jalan kebun/hutan (track)','footway':'jalan setapak pejalan kaki','path':'jalan setapak','steps':'tangga','pedestrian':'area pejalan kaki','cycleway':'jalur sepeda','bridleway':'jalur kuda','unknown':'belum diketahui'}
AIR = {'river':'sungai','stream':'anak sungai/kali','canal':'kanal/saluran','drain':'drainase','ditch':'parit/saluran irigasi','lake':'danau','reservoir':'waduk/embung','pond':'kolam','fishpond':'kolam ikan/tambak','ocean':'laut','water':'perairan','spring':'mata air','waterfall':'air terjun','oxbow':'danau tapal kuda','tidal_channel':'alur pasang surut','wastewater':'kolam limbah','basin':'kolam tampung','bay':'teluk','cape':'tanjung'}
ALAM = {'island':'pulau','islet':'pulau kecil','archipelago':'kepulauan','land':'daratan','peak':'puncak gunung/bukit','volcano':'gunung api','ridge':'punggungan','saddle':'sadel','cliff':'tebing','cave_entrance':'mulut gua','hill':'bukit','valley':'lembah','wetland':'lahan basah/rawa','reef':'terumbu','beach':'pantai','sand':'pasir','bare_rock':'batuan terbuka','forest':'hutan (OSM)','wood':'hutan (OSM)','scrub':'semak','grassland':'padang rumput','tree':'pohon','tree_row':'deret pohon'}
FASUM = [('pendidikan',['school','education','learning','college','university','preschool','kindergarten']),('kesehatan',['hospital','health','health_care','clinic','pharmacy','doctor','dentist','medical','midwife']),
 ('ibadah',['place_of_worship','religious','mosque','church','temple']),('pemerintahan_layanan_publik',['government','police','fire_station','post_office','public_service','community_and_government','social_or_community']),
 ('transportasi',['airport','station','bus','port','ferry','transport','gas_station','fuel','parking']),('keuangan',['bank','atm','financial','credit_union']),
 ('wisata_akomodasi',['lodging','hotel','tourist','attraction','historic','park','beach','museum','resort']),('makanan_minuman',['restaurant','cafe','eatery','food','coffee','bar','bakery','eat_and_drink']),
 ('perdagangan_jasa',['store','shop','market','retail','service','dealer','manufacturer','business']),('alam_geografi',['geographic','mountain','river','island','lake','land_feature','water_feature'])]
def kelompok(tx):
    try: h = ' '.join(list(tx['hierarchy']) + [tx['primary'] or ''])
    except Exception: return 'lainnya'
    tok = set(re.split(r'[ _]', h))
    for k, ws in FASUM:
        if any((w in h) if '_' in w else (w in tok) for w in ws): return k
    return 'lainnya'
def vektor(poly, od, temas, shp=False, bangunan=None):
    C = CFG['CACHE']; b = poly.bounds; os.makedirs(od, exist_ok=True)
    if 'batas' in temas:
        p = P(od, 'batas_wilayah.gpkg')
        for L in ['provinsi', 'kabkota', 'kecamatan_sebagian', 'desa_kelurahan_poligon_sebagian', 'desa_kelurahan_titik']:
            g = gpd.read_file(P(C, 'batas_dasar.gpkg'), layer=L, bbox=b)
            g = g[g.intersects(poly.buffer(-0.001))] if L in ('provinsi', 'kabkota') else potong_v(g, poly)
            tulis(g.drop(columns=[c for c in ['slug'] if c in g]), p, L, shp)
    if 'jalan' in temas:
        g = baca(P(C, 'ov_segment.parquet'), b, ['id', 'names', 'subtype', 'class', 'road_surface', 'geometry', 'bbox'])
        g = potong_v(g[g.subtype.isin(['road', 'rail'])], poly)
        if len(g):
            g['nama'] = g.names.map(nama); g['permukaan'] = g.road_surface.map(lambda v: v[0]['value'] if v is not None and len(v) else None)
            g['kelas_id'] = g['class'].map(JALAN).fillna(g['class']); g['panjang_m'] = g.to_crs(g.estimate_utm_crs()).length.round(1)
            p = P(od, 'jalan_dan_rel.gpkg')
            tulis(g[g.subtype == 'road'][['id', 'nama', 'class', 'kelas_id', 'permukaan', 'panjang_m', 'geometry']].rename(columns={'id': 'id_overture', 'class': 'kelas_osm'}), p, 'jalan', shp)
            tulis(g[g.subtype == 'rail'][['id', 'nama', 'class', 'panjang_m', 'geometry']].rename(columns={'id': 'id_overture', 'class': 'kelas_osm'}), p, 'rel_kereta', shp)
        del g; gc.collect()
    if 'sungai' in temas:
        g = potong_v(baca(P(C, 'ov_water.parquet'), b, ['id', 'names', 'subtype', 'class', 'is_intermittent', 'is_salt', 'wikidata', 'geometry', 'bbox']), poly)
        if len(g):
            g['nama'] = g.names.map(nama); g['jenis'] = g['class'].map(AIR).fillna(g['class']); g = g[g['class'] != 'swimming_pool']
            tulis(g[['id', 'nama', 'subtype', 'class', 'jenis', 'is_intermittent', 'is_salt', 'wikidata', 'geometry']].rename(columns={'id': 'id_overture', 'subtype': 'tipe_osm', 'class': 'kelas_osm', 'is_intermittent': 'musiman', 'is_salt': 'asin'}), P(od, 'sungai_dan_perairan.gpkg'), 'perairan', shp)
    if 'fasum' in temas:
        g = potong_v(baca(P(C, 'ov_places.parquet'), b, ['id', 'names', 'basic_category', 'taxonomy', 'confidence', 'addresses', 'websites', 'operating_status', 'geometry', 'bbox']), poly)
        if len(g):
            g['nama'] = g.names.map(nama); g['kelompok'] = g.taxonomy.map(kelompok)
            g['kategori_alt'] = g.taxonomy.map(lambda t: ';'.join(t['alternates']) if t is not None and t['alternates'] is not None else None)
            g['alamat'] = g.addresses.map(lambda a: a[0]['freeform'] if a is not None and len(a) else None)
            g['situs'] = g.websites.map(lambda a: a[0] if a is not None and len(a) else None)
            g = g[g.operating_status.isna() | (g.operating_status != 'permanently_closed')]
            tulis(g[['id', 'nama', 'kelompok', 'basic_category', 'kategori_alt', 'alamat', 'situs', 'confidence', 'geometry']].rename(columns={'id': 'id_overture', 'basic_category': 'kategori', 'confidence': 'keyakinan'}), P(od, 'fasum_dan_poi.gpkg'), 'poi', shp)
    if 'infrastruktur' in temas:
        g = potong_v(baca(P(C, 'ov_infra.parquet'), b, ['id', 'names', 'subtype', 'class', 'height', 'surface', 'geometry', 'bbox']), poly)
        if len(g):
            g['nama'] = g.names.map(nama); g = g[g.subtype != 'barrier']
            tulis(g[['id', 'nama', 'subtype', 'class', 'height', 'surface', 'geometry']].rename(columns={'id': 'id_overture', 'subtype': 'tipe', 'class': 'kelas', 'height': 'tinggi_m', 'surface': 'permukaan'}), P(od, 'infrastruktur.gpkg'), 'infrastruktur', shp)
    if 'lahan' in temas:
        g = potong_v(baca(P(C, 'ov_landuse.parquet'), b, ['id', 'names', 'subtype', 'class', 'geometry', 'bbox']), poly)
        if len(g):
            g['nama'] = g.names.map(nama)
            tulis(g[['id', 'nama', 'subtype', 'class', 'geometry']].rename(columns={'id': 'id_overture', 'subtype': 'tipe', 'class': 'kelas'}), P(od, 'penggunaan_lahan_osm.gpkg'), 'penggunaan_lahan', shp)
    if 'alam' in temas:
        g = potong_v(baca(P(C, 'ov_land.parquet'), b, ['id', 'names', 'subtype', 'class', 'elevation', 'wikidata', 'geometry', 'bbox']), poly)
        if len(g):
            g['nama'] = g.names.map(nama); g['jenis'] = g['class'].map(ALAM).fillna(g['class'])
            tulis(g[['id', 'nama', 'subtype', 'class', 'jenis', 'elevation', 'wikidata', 'geometry']].rename(columns={'id': 'id_overture', 'subtype': 'tipe', 'class': 'kelas', 'elevation': 'tinggi_mdpl'}), P(od, 'bentang_alam_pulau_gunung.gpkg'), 'bentang_alam', shp)
    if 'bangunan' in temas and bangunan:
        g = potong_v(baca(bangunan, b, ['id', 'height', 'num_floors', 'class', 'subtype', 'sources', 'geometry', 'bbox']), poly)
        if len(g):
            g['sumber'] = g.sources.map(lambda s: s[0]['dataset'] if s is not None and len(s) else None)
            g['luas_m2'] = g.to_crs(g.estimate_utm_crs()).area.round(1)
            tulis(g[['id', 'subtype', 'class', 'height', 'num_floors', 'sumber', 'luas_m2', 'geometry']].rename(columns={'id': 'id_overture', 'subtype': 'tipe', 'class': 'kelas', 'height': 'tinggi_m', 'num_floors': 'jumlah_lantai'}), P(od, 'bangunan.gpkg'), 'bangunan', shp)
        del g; gc.collect()

# ---------------- raster ----------------
def _ns(la): return ('N' if la >= 0 else 'S') + f'{abs(la):02d}'
def _ew(lo): return ('E' if lo >= 0 else 'W') + f'{abs(lo):03d}'
def tiles_dem(b, res=30):
    out = []; tag = '10' if res == 30 else '30'
    for la in range(math.floor(b[1]), math.floor(b[3]) + 1):
        for lo in range(math.floor(b[0]), math.floor(b[2]) + 1):
            n = f'Copernicus_DSM_COG_{tag}_{_ns(la)}_00_{_ew(lo)}_00_DEM'
            out.append(f'/vsis3/copernicus-dem-{res}m/{n}/{n}.tif')
    return out
def tiles_wc(b):
    return [f'/vsis3/esa-worldcover/v200/2021/map/ESA_WorldCover_10m_2021_v200_{_ns(la)}{_ew(lo)}_Map.tif'
            for la in range(math.floor(b[1]/3)*3, math.floor(b[3]/3)*3 + 1, 3) for lo in range(math.floor(b[0]/3)*3, math.floor(b[2]/3)*3 + 1, 3)]
def tiles10(b, fmt):
    out = []
    for top in range(math.ceil(b[3]/10)*10, math.floor(b[1]/10)*10, -10):
        for lo in range(math.floor(b[0]/10)*10, math.floor(b[2]/10)*10 + 1, 10):
            out.append(fmt(f'{abs(top):02d}' + ('N' if top >= 0 else 'S'), f'{abs(lo):03d}' + ('E' if lo >= 0 else 'W')))
    return out
H = '/vsicurl/https://storage.googleapis.com/earthenginepartners-hansen/GFC-2024-v1.12/Hansen_GFC-2024-v1.12_{L}_{ns}_{ew}.tif'
def jfmt(ns, ew):
    return f"/vsicurl/https://storage.googleapis.com/global-surface-water/downloads2021/occurrence/occurrence_{ew[:-1].lstrip('0')+ew[-1]}_{(ns[:-1].lstrip('0') or '0')+ns[-1]}v1_4_2021.tif"
POP = '/vsis3/dataforgood-fb-data/hrsl-cogs/hrsl_{k}/hrsl_{k}-latest.vrt'
PROF = dict(driver='GTiff', compress='deflate', tiled=True, blockxsize=256, blockysize=256, BIGTIFF='IF_SAFER')
def potong_r(paths, geom, out, nodata, dtype=None, predictor=1):
    srcs = []
    for p in paths:
        try: srcs.append(rasterio.open(p))
        except Exception: pass
    if not srcs: return False
    tmp = out + '.tmp.tif'
    kw = dict(PROF, predictor=predictor)
    merge(srcs, bounds=geom.bounds, nodata=nodata, dtype=dtype, dst_path=tmp, dst_kwds=kw)
    for s in srcs: s.close()
    with rasterio.open(tmp) as s:
        a, t = mask(s, [geom], crop=True, nodata=nodata)
        p = s.profile.copy(); p.update(height=a.shape[1], width=a.shape[2], transform=t)
    with rasterio.open(out, 'w', **p) as d: d.write(a)
    del a; os.remove(tmp); gc.collect(); return True
def raster(geom, od, temas):
    b = geom.bounds; os.makedirs(od, exist_ok=True)
    if 'dem30' in temas: potong_r(tiles_dem(b, 30), geom, P(od, 'dem_copernicus_glo30.tif'), -9999, 'float32', 3)
    if 'dem90' in temas: potong_r(tiles_dem(b, 90), geom, P(od, 'dem_copernicus_glo90.tif'), -9999, 'float32', 3)
    if 'worldcover' in temas: potong_r(tiles_wc(b), geom, P(od, 'tutupan_lahan_esa_worldcover_2021.tif'), 0)
    if 'hansen' in temas:
        for L, nL in [('treecover2000', 'tutupan_pohon_2000_persen'), ('lossyear', 'tahun_hilang_hutan_2001_2024'), ('gain', 'pertambahan_hutan_2000_2012')]:
            potong_r(tiles10(b, lambda ns, ew: H.format(L=L, ns=ns, ew=ew)), geom, P(od, f'hutan_hansen_{nL}.tif'), 255)
    if 'jrc_air' in temas: potong_r(tiles10(b, jfmt), geom, P(od, 'air_permukaan_jrc_kejadian_1984_2021.tif'), 255)
    if 'penduduk' in temas: potong_r([POP.format(k='general')], geom, P(od, 'penduduk_meta_hrsl_30m.tif'), -9999, 'float32', 3)
    if 'penduduk_kelompok' in temas:
        for k, nk in [('children_under_five', 'balita'), ('youth_15_24', 'pemuda_15_24'), ('elderly_60_plus', 'lansia_60plus'), ('women', 'perempuan'), ('men', 'laki_laki'), ('women_of_reproductive_age_15_49', 'perempuan_usia_subur_15_49')]:
            potong_r([POP.format(k=k)], geom, P(od, f'penduduk_meta_hrsl_30m_{nk}.tif'), -9999, 'float32', 3)

def turunan_dem(od):
    f = P(od, 'dem_copernicus_glo30.tif')
    if not os.path.exists(f): return
    with rasterio.open(f) as s:
        z = s.read(1).astype('float32'); nd = s.nodata; tr = s.transform; prof = s.profile.copy(); bnd = s.bounds
    m = (z == nd) | np.isnan(z); z2 = np.where(m, np.nan, z).astype('float32'); del z
    lat = (bnd.top + bnd.bottom)/2; dx = abs(tr.a)*111320*math.cos(math.radians(lat)); dy = abs(tr.e)*110540
    mean = np.nanmean(z2) if np.isfinite(np.nanmean(z2)) else 0
    gy, gx = np.gradient(np.where(m, mean, z2).astype('float32'), dy, dx); gy = gy.astype('float32'); gx = gx.astype('float32')
    mag = np.hypot(gx, gy); slope = np.degrees(np.arctan(mag)).astype('float32'); pct = (mag*100).astype('float32')
    asp = np.arctan2(-gx, gy); del gx, gy; sl = np.arctan(mag); del mag
    az, alt = math.radians(315), math.radians(45)
    hs = np.clip(255*(np.sin(alt)*np.cos(sl) + np.cos(alt)*np.sin(sl)*np.cos(az - asp)), 0, 255).astype('float32'); del sl, asp
    p = prof.copy(); p.update(count=2, dtype='float32', nodata=-9999, predictor=3)
    with rasterio.open(P(od, 'kemiringan_lereng_derajat_persen.tif'), 'w', **p) as o:
        o.write(np.where(m, -9999, slope).astype('float32'), 1); o.write(np.where(m, -9999, pct).astype('float32'), 2)
        o.set_band_description(1, 'lereng_derajat'); o.set_band_description(2, 'lereng_persen')
    del slope, pct
    p = prof.copy(); p.update(count=1, dtype='uint8', nodata=0, predictor=1)
    with rasterio.open(P(od, 'hillshade.tif'), 'w', **p) as o: o.write(np.where(m, 0, np.maximum(hs, 1)).astype('uint8'), 1)
    del hs; gc.collect()
    if not np.isfinite(np.nanmax(z2)): return
    rng = np.nanmax(z2) - np.nanmin(z2); iv = next(v for v in [5, 10, 12.5, 25, 50, 100, 250] if rng/v <= 50)
    lv = np.arange(math.ceil(np.nanmin(z2)/iv)*iv, np.nanmax(z2) + iv, iv)
    Hh, W = z2.shape; xs = tr.c + tr.a*(np.arange(W) + 0.5); ys = tr.f + tr.e*(np.arange(Hh) + 0.5)
    cg = contourpy.contour_generator(xs, ys, np.ma.masked_invalid(z2), line_type='Separate'); rows = []
    for v in lv:
        for ln in cg.lines(v):
            if len(ln) >= 2: rows.append((float(v), shapely.LineString(ln)))
    if not rows: return
    g = gpd.GeoDataFrame({'elevasi_m': [r[0] for r in rows], 'interval_m': iv, 'indeks': [(r[0] % (iv*5) == 0) for r in rows]}, geometry=[r[1] for r in rows], crs=4326)
    g = g[g.geometry.length > abs(tr.a)*5].copy(); g['geometry'] = g.geometry.simplify(abs(tr.a)*0.5)
    nm = f"kontur_{str(iv).replace('.', '_')}m"
    g.to_file(P(od, 'kontur.gpkg'), layer=nm, driver='GPKG')
    if os.path.isdir(P(od, 'shp')): g.to_file(P(od, 'shp', nm + '.shp'), encoding='utf-8')

# ---------------- kemas ----------------
OV = f"Overture Maps Foundation, rilis {CFG['REL']} (data turunan OpenStreetMap dan sumber lain). Diunduh dari bucket resmi overturemaps-us-west-2."
ODBL = ('ODbL 1.0 (Open Database License)', '© OpenStreetMap contributors, Overture Maps Foundation. Data tersedia di bawah Open Database License (https://opendatacommons.org/licenses/odbl/1-0/). Jika Anda menyebar ulang data ini atau turunannya sebagai database, sebarkan di bawah ODbL juga.')
COP = ('Lisensi Copernicus DEM (bebas, termasuk komersial dan sebar ulang, wajib atribusi)', '© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved. Produk ini dibuat dari Copernicus DEM.')
HRSL = ('CC BY 4.0', 'Facebook Connectivity Lab and Center for International Earth Science Information Network - CIESIN - Columbia University. High Resolution Settlement Layer (HRSL). Source imagery for HRSL © 2016 DigitalGlobe. Lisensi CC BY 4.0.')
INFO = {
 'batas_wilayah': ('Batas wilayah administrasi (provinsi, kab/kota, kecamatan, desa/kelurahan)', OV, ODBL, 'Batas provinsi dan kab/kota lengkap. Kecamatan dan poligon desa/kelurahan BELUM lengkap (hanya yang sudah dipetakan di OpenStreetMap), karena itu namanya "sebagian". Titik desa/kelurahan hampir lengkap. Ini bukan batas resmi BIG/Kemendagri; untuk dokumen hukum pakai data resmi.'),
 'jalan_dan_rel': ('Jaringan jalan dan rel kereta', OV, ODBL, 'Kelas jalan mengikuti tag OpenStreetMap (kelas_osm) dengan padanan bahasa Indonesia (kelas_id). BUKAN status fungsi jalan resmi PUPR. panjang_m dihitung di proyeksi UTM.'),
 'sungai_dan_perairan': ('Sungai, saluran, danau, waduk, tambak dan perairan lain', OV, ODBL, 'Garis = sungai/saluran; poligon = badan air. Kelengkapan saluran kecil berbeda antar daerah.'),
 'fasum_dan_poi': ('Fasilitas umum dan tempat (POI): sekolah, puskesmas, rumah sakit, masjid, kantor, toko, dll.', OV + ' Tema places.', ('CDLA Permissive 2.0', 'Overture Maps Foundation, sumber places (antara lain Meta, Microsoft, Foursquare). Lisensi CDLA Permissive 2.0 (https://cdla.dev/permissive-2-0/).'), 'Kolom kelompok adalah pengelompokan otomatis Rupabumi dari kategori Overture, bisa ada yang meleset. keyakinan = skor Overture (0-1). Tempat tutup permanen dibuang.'),
 'infrastruktur': ('Infrastruktur: jembatan, jaringan listrik, menara, bandara, dermaga, halte, dll.', OV, ODBL, 'Dipisah per jenis geometri: _titik, _garis, _poligon. Pagar/barrier dibuang.'),
 'penggunaan_lahan_osm': ('Penggunaan lahan dari OpenStreetMap', OV, ODBL, 'Hanya area yang sudah dipetakan di OSM. Untuk tutupan lahan menyeluruh pakai ESA WorldCover.'),
 'bentang_alam_pulau_gunung': ('Bentang alam: pulau, puncak gunung, gunung api, tebing, gua, rawa, terumbu, pantai, hutan OSM', OV + ' Tema base/land.', ODBL, 'Titik gunung punya tinggi_mdpl bila tercatat di OSM.'),
 'bangunan': ('Jejak bangunan (building footprint)', OV + ' Tema buildings: gabungan OpenStreetMap, Google Open Buildings, Microsoft, Esri.', ODBL, 'Kolom sumber = asal tiap bangunan. luas_m2 dihitung di UTM. Bangunan hasil deteksi citra bisa ada yang keliru.'),
 'dem_copernicus_glo30': ('DEM 30 m (ketinggian permukaan, m, EGM2008)', 'Copernicus DEM GLO-30, bucket resmi copernicus-dem-30m (AWS Open Data).', COP, 'Ini DSM (termasuk pohon dan bangunan), bukan DTM.'),
 'dem_copernicus_glo90': ('DEM 90 m', 'Copernicus DEM GLO-90, bucket resmi copernicus-dem-90m (AWS Open Data).', COP, 'Versi ringan untuk satu provinsi. Untuk detail pakai GLO-30 di paket kab/kota.'),
 'kemiringan_lereng': ('Kemiringan lereng (band 1 derajat, band 2 persen) dari Copernicus DEM 30 m', 'Diturunkan Rupabumi dari Copernicus DEM GLO-30.', COP, 'Dihitung dari DSM, kanopi hutan bisa memberi lereng palsu.'),
 'hillshade': ('Bayangan relief (hillshade) dari Copernicus DEM 30 m', 'Diturunkan Rupabumi dari Copernicus DEM GLO-30.', COP, 'Azimut 315, sudut 45.'),
 'kontur': ('Garis kontur dari Copernicus DEM 30 m', 'Diturunkan Rupabumi dari Copernicus DEM GLO-30.', COP, 'Interval di kolom interval_m. Kontur dari DEM 30 m bersifat perkiraan, tidak setara kontur RBI.'),
 'tutupan_lahan_esa_worldcover_2021': ('Tutupan lahan 10 m tahun 2021 (11 kelas)', 'ESA WorldCover 10 m 2021 v200, bucket resmi esa-worldcover (AWS Open Data).', ('CC BY 4.0', '© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium.'), 'Kode: 10 pohon, 20 semak, 30 rumput, 40 pertanian, 50 terbangun, 60 terbuka, 70 salju, 80 air, 90 lahan basah, 95 mangrove, 100 lumut. 0 = di luar wilayah.'),
 'hutan_hansen': ('Perubahan tutupan hutan 2000-2024 (Hansen/UMD GFC v1.12)', 'Hansen et al. 2013, UMD Global Forest Change v1.12, unduhan resmi storage.googleapis.com/earthenginepartners-hansen.', ('CC BY 4.0', 'Hansen, M. C. et al. 2013. High-Resolution Global Maps of 21st-Century Forest Cover Change. Science 342: 850-853.'), 'tutupan 0-100; tahun_hilang 1-24 = 2001-2024; pertambahan 1 = ada. 255 = luar wilayah.'),
 'air_permukaan_jrc': ('Frekuensi air permukaan 1984-2021 (%)', 'EC JRC Global Surface Water v1.4.', ('Bebas dengan atribusi', 'Source: EC JRC/Google. Pekel, J.-F. et al. 2016. Nature 540: 418-422.'), '0-100 = persen waktu tergenang. 255 = luar wilayah.'),
 'penduduk_meta_hrsl_30m_': ('Sebaran penduduk 30 m per kelompok demografi', 'Meta HRSL per kelompok, bucket resmi dataforgood-fb-data (AWS Open Data).', HRSL, 'Perkiraan jumlah orang per piksel ~30 m (model, bukan sensus).'),
 'penduduk_meta_hrsl_30m': ('Sebaran penduduk 30 m', 'Meta HRSL general population, bucket resmi dataforgood-fb-data (AWS Open Data).', HRSL, 'Jumlah semua piksel = perkiraan total penduduk wilayah (model, bukan sensus).'),
}
def info(stem):
    for k in sorted(INFO, key=len, reverse=True):
        if stem.startswith(k): return INFO[k]
def kemas(src, dst, wil, pre):
    os.makedirs(dst, exist_ok=True); zdir = P(CFG['WORK'], '_zip'); os.makedirs(zdir, exist_ok=True); hasil = []
    today = datetime.date.today().isoformat()
    for f in sorted(glob.glob(P(src, '*.*'))):
        stem = os.path.splitext(os.path.basename(f))[0]; inf = info(stem)
        if not inf or f.endswith('.tmp.tif'): continue
        judul, sumber, (lis, attr), cat = inf
        readme = f"""RUPABUMI - DATASET GIS SIAP PAKAI
=================================
Judul    : {judul}
Wilayah  : {wil}
File     : {os.path.basename(f)}
Sumber   : {sumber}
Lisensi  : {lis}
Dikemas  : {today} oleh Rupabumi (@rupabumi.map)
Sistem koordinat: WGS 84 (EPSG:4326).

Catatan:
{cat}

Cara pakai: seret file .gpkg / .tif ke QGIS. ArcMap 10.8 bisa membuka GeoPackage lewat Add Data; folder shp/ (bila ada) berisi versi SHP.

Atribusi WAJIB saat dipakai (skripsi, laporan, peta, produk):
{attr}

Rupabumi hanya memotong, merapikan, dan memberi label bahasa Indonesia. Hak atas data tetap milik penyedia aslinya. Data apa adanya, tanpa jaminan.
"""
        nmz = f'{pre}_{stem}.zip'; zl = P(zdir, nmz)
        with zipfile.ZipFile(zl, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            z.write(f, os.path.basename(f))
            sd = P(src, 'shp')
            if os.path.isdir(sd) and f.endswith('.gpkg'):
                for L in pyogrio.list_layers(f):
                    for sf in glob.glob(P(sd, L[0] + '.*')): z.write(sf, 'shp/' + os.path.basename(sf))
            z.writestr('BACA_SAYA.txt', readme); z.writestr('LISENSI.txt', f'Lisensi: {lis}\n\n{attr}\n')
        shutil.copy(zl, P(dst, nmz)); os.remove(zl)
        with zipfile.ZipFile(P(dst, nmz)) as z:
            bad = z.testzip()
        if bad: raise IOError(f'zip rusak setelah disalin: {nmz}')
        hasil.append(nmz)
    return hasil

# ---------------- alur ----------------
TV_PROV = ['batas', 'jalan', 'sungai', 'fasum', 'infrastruktur', 'lahan', 'alam']
TR_PROV = ['dem90', 'jrc_air', 'penduduk', 'hansen', 'penduduk_kelompok']
TV_KAB = ['batas', 'jalan', 'sungai', 'fasum', 'infrastruktur', 'lahan', 'alam', 'bangunan']
TR_KAB = ['dem30', 'worldcover', 'hansen', 'jrc_air', 'penduduk']
def _selesai(d): return os.path.exists(P(d, 'SELESAI.txt'))
def proses_wilayah(poly, slug_, dst, nama_tampil, tv, tr, shp=False, bangunan=None, turunan=False):
    if _selesai(dst): log('lewati (sudah selesai)', nama_tampil); return
    od = P(CFG['WORK'], 'raw', slug_); shutil.rmtree(od, ignore_errors=True); os.makedirs(od, exist_ok=True)
    log('mulai', nama_tampil)
    poly = shapely.make_valid(poly)
    vektor(poly, od, tv, shp, bangunan); raster(poly, od, tr)
    if turunan: turunan_dem(od)
    z = kemas(od, dst, nama_tampil, f'rupabumi_{slug_}')
    open(P(dst, 'SELESAI.txt'), 'w').write(f'{datetime.datetime.now().isoformat()}\n' + '\n'.join(z) + '\n')
    shutil.rmtree(od, ignore_errors=True); gc.collect()
    log('selesai', nama_tampil, len(z), 'zip')
def jalankan(provinsi='semua', tingkat=('provinsi', 'kabkota'), kabkota=None):
    """provinsi: 'semua' atau daftar kode, misal ['63','34']. kabkota: daftar slug untuk membatasi (opsional)."""
    siapkan_cache(); B = P(CFG['CACHE'], 'batas_dasar.gpkg')
    prov = gpd.read_file(B, layer='provinsi').sort_values('kode_prov'); kab = gpd.read_file(B, layer='kabkota')
    if provinsi != 'semua': prov = prov[prov.kode_prov.isin([str(x) for x in provinsi])]
    gagal = []
    for _, r in prov.iterrows():
        try:
            if 'provinsi' in tingkat:
                proses_wilayah(r.geometry, r.slug, P(CFG['OUT'], 'paket', 'provinsi', r.slug), 'Provinsi ' + r.nama, TV_PROV, TR_PROV)
            if 'kabkota' in tingkat:
                ks = kab[kab.kode_prov == r.kode_prov]
                if kabkota: ks = ks[ks.slug.isin(kabkota)]
                todo = [k for _, k in ks.iterrows() if not _selesai(P(CFG['OUT'], 'paket', 'kabkota', r.slug, k.slug))]
                bld = cache_bangunan(r.kode_prov, r.geometry.bounds) if todo else None
                for _, k in ks.iterrows():
                    try:
                        proses_wilayah(k.geometry, k.slug, P(CFG['OUT'], 'paket', 'kabkota', r.slug, k.slug), f'{k.nama}, {r.nama}',
                                       TV_KAB, TR_KAB, shp=r.kode_prov in CFG['SHP_PROV'], bangunan=bld, turunan=True)
                    except Exception as e:
                        log('GAGAL', k.nama, repr(e)[:300]); gagal.append(k.nama); traceback.print_exc()
                if bld and CFG['HAPUS_CACHE_BANGUNAN'] and os.path.exists(bld): os.remove(bld)
        except Exception as e:
            log('GAGAL provinsi', r.nama, repr(e)[:300]); gagal.append(r.nama); traceback.print_exc()
    log('SEMUA SELESAI. Gagal:', gagal if gagal else 'tidak ada (jalankan lagi sel ini untuk mencoba ulang yang gagal)')
    return gagal

def nasional_global():
    siapkan_cache(); dst = P(CFG['OUT'], 'paket', 'nasional')
    if _selesai(dst): return
    od = P(CFG['WORK'], 'raw', 'indonesia'); os.makedirs(od, exist_ok=True)
    for L in ['provinsi', 'kabkota', 'kecamatan_sebagian', 'desa_kelurahan_poligon_sebagian', 'desa_kelurahan_titik']:
        gpd.read_file(P(CFG['CACHE'], 'batas_dasar.gpkg'), layer=L).drop(columns=['slug'], errors='ignore').to_file(P(od, 'batas_wilayah.gpkg'), layer=L, driver='GPKG')
    z = kemas(od, dst, 'Indonesia (38 provinsi, 514 kab/kota)', 'rupabumi_indonesia')
    open(P(dst, 'SELESAI.txt'), 'w').write('\n'.join(z)); shutil.rmtree(od, ignore_errors=True)
    # Natural Earth 1:10 juta (domain publik) untuk peta lokasi dan inset
    import urllib.request
    dg = P(CFG['OUT'], 'paket', 'global'); os.makedirs(dg, exist_ok=True); zp = P(dg, 'rupabumi_dunia_natural_earth_10m.zip')
    if not os.path.exists(zp):
        tmp = P(CFG['WORK'], 'ne'); os.makedirs(tmp, exist_ok=True)
        L = ['10m_cultural/ne_10m_admin_0_countries', '10m_cultural/ne_10m_populated_places', '10m_physical/ne_10m_coastline', '10m_physical/ne_10m_rivers_lake_centerlines',
             '10m_physical/ne_10m_lakes', '10m_physical/ne_10m_ocean', '10m_physical/ne_10m_geography_regions_polys', '10m_physical/ne_10m_bathymetry_all',
             '10m_cultural/ne_10m_admin_0_boundary_lines_land', '10m_physical/ne_10m_geographic_lines']
        with zipfile.ZipFile(P(tmp, 'ne.zip'), 'w', zipfile.ZIP_DEFLATED) as z:
            for l in L:
                f = P(tmp, os.path.basename(l) + '.zip'); urllib.request.urlretrieve(f'https://naturalearth.s3.amazonaws.com/{l}.zip', f)
                with zipfile.ZipFile(f) as s2:
                    for n in s2.namelist(): z.writestr(os.path.basename(l) + '/' + n, s2.read(n))
            z.writestr('BACA_SAYA.txt', 'RUPABUMI - Natural Earth 1:10 juta (negara, kota, garis pantai, sungai, danau, laut, batimetri).\nSumber: naturalearthdata.com (unduhan resmi naturalearth.s3.amazonaws.com).\nLisensi: domain publik. Atribusi disarankan: Made with Natural Earth.\nBatas negara Natural Earth mengikuti kebijakan Natural Earth, bukan posisi resmi Indonesia.\n')
            z.writestr('LISENSI.txt', 'Domain publik. Made with Natural Earth.\n')
        shutil.copy(P(tmp, 'ne.zip'), zp); shutil.rmtree(tmp, ignore_errors=True)

# ---------------- katalog ----------------
def katalog():
    from katalog_data import R
    D = CFG['OUT']; K = P(D, 'katalog'); os.makedirs(K, exist_ok=True)
    DIP = ['Overture', 'Copernicus DEM GLO', 'ESA WorldCover', 'Hansen Global Forest', 'JRC Global Surface Water', 'Meta HRSL', 'Kontur, lereng', 'Natural Earth (fisik']
    rows = []
    for i, l in enumerate([x for x in R.strip().split('\n') if x.strip()], 1):
        p = [c.strip() for c in l.split('|')]; p += [''] * (12 - len(p))
        tema, nm, peny, url, lis, simpan, cak, res, fmt, per, akses, cat = p[:12]
        dicek = 'Ya, dipakai langsung Rupabumi' if any(k in nm for k in DIP) else 'Belum; cek halaman lisensi sebelum dikemas'
        status = 'Sudah dikemas' if dicek.startswith('Ya') else {'Ya': 'Bisa dikemas (antrean)', 'Tautkan saja': 'Tautan ke sumber', 'Tidak': 'Tautan ke sumber (dilarang sebar ulang)', 'Cek dulu': 'Tautan dulu, cek lisensi'}.get(simpan, '')
        rows.append(dict(id=f'SRC{i:03d}', tema=tema, nama_dataset=nm, penyedia=peny, url_sumber=url, lisensi=lis, rupabumi_boleh_simpan=simpan, cakupan=cak, resolusi_skala=res, format=fmt, periode_versi=per, akses=akses, catatan=cat, lisensi_dicek=dicek, status_rupabumi=status))
    S = pd.DataFrame(rows)
    B = P(CFG['CACHE'], 'batas_dasar.gpkg'); prov = gpd.read_file(B, layer='provinsi', ignore_geometry=True); kab = gpd.read_file(B, layer='kabkota', ignore_geometry=True)
    TEMA = {'batas_wilayah': 'Batas wilayah', 'jalan_dan_rel': 'Jalan', 'sungai_dan_perairan': 'Sungai dan DAS', 'fasum_dan_poi': 'Fasum dan POI', 'infrastruktur': 'Infrastruktur', 'penggunaan_lahan_osm': 'Tutupan lahan', 'bentang_alam': 'Bentang alam', 'bangunan': 'Bangunan', 'dem_': 'Ketinggian', 'kemiringan': 'Ketinggian', 'hillshade': 'Ketinggian', 'kontur': 'Ketinggian', 'tutupan_lahan_esa': 'Tutupan lahan', 'hutan_hansen': 'Hutan', 'air_permukaan': 'Air permukaan', 'penduduk': 'Penduduk'}
    def cari(stem):
        for k in sorted(TEMA, key=len, reverse=True):
            if stem.startswith(k): return TEMA[k]
        return ''
    Pk = []
    for z in sorted(glob.glob(P(D, 'paket', '**', '*.zip'), recursive=True)):
        rel = os.path.relpath(z, D); parts = rel.split(os.sep); ting = parts[1]; wil = parts[-2]
        stem = re.sub(r'^rupabumi_' + re.escape(wil) + '_', '', os.path.basename(z)[:-4]); inf = info(stem)
        if ting == 'provinsi':
            r = prov[prov.slug == wil]; nmw = 'Provinsi ' + r.nama.iloc[0] if len(r) else wil; pv = r.nama.iloc[0] if len(r) else ''
        elif ting == 'kabkota':
            pk = parts[2][:2]; r = kab[(kab.slug == wil) & (kab.kode_prov == pk)]; nmw = r.nama.iloc[0] if len(r) else wil; pv = r.provinsi.iloc[0] if len(r) else ''
        else: nmw = 'Indonesia'; pv = 'Indonesia'
        Pk.append(dict(tingkat=ting, wilayah=nmw, provinsi=pv, tema=cari(stem), dataset=stem, judul=inf[0] if inf else '', lisensi=inf[2][0] if inf else '',
                       ukuran_mb=round(os.path.getsize(z)/1e6, 2), format='GeoTIFF' if stem.startswith(('dem_', 'kemiringan', 'hillshade', 'tutupan_lahan_esa', 'hutan_', 'air_', 'penduduk')) else 'GeoPackage',
                       status='Tersedia (siap unduh)', lokasi_file=rel))
    PK = pd.DataFrame(Pk); PK.insert(0, 'id', [f'PKT{i:05d}' for i in range(1, len(PK) + 1)])
    ring = pd.DataFrame([dict(bagian='Sumber dataset terkatalog', jumlah=len(S)), dict(bagian='Sumber boleh disimpan Rupabumi', jumlah=int((S.rupabumi_boleh_simpan == 'Ya').sum())),
                         dict(bagian='Sumber tautan/dilarang/cek dulu', jumlah=int((S.rupabumi_boleh_simpan != 'Ya').sum())), dict(bagian='File paket siap unduh', jumlah=len(PK)),
                         dict(bagian='Ukuran paket (GB)', jumlah=round(PK.ukuran_mb.sum()/1000, 2) if len(PK) else 0)])
    import sqlite3
    tmp = P(CFG['WORK'], 'katalog.sqlite'); con = sqlite3.connect(tmp)
    S.to_sql('sumber', con, if_exists='replace', index=False); PK.to_sql('paket_tersedia', con, if_exists='replace', index=False); ring.to_sql('ringkasan', con, if_exists='replace', index=False); con.close()
    shutil.copy(tmp, P(K, 'katalog_dataset_rupabumi.sqlite'))
    with pd.ExcelWriter(P(K, 'katalog_dataset_rupabumi.xlsx')) as w:
        ring.to_excel(w, sheet_name='Ringkasan', index=False); S.to_excel(w, sheet_name='Sumber dataset', index=False); PK.to_excel(w, sheet_name='Paket siap unduh', index=False)
    S.to_csv(P(K, 'sumber_dataset.csv'), index=False); PK.to_csv(P(K, 'paket_siap_unduh.csv'), index=False)
    S.to_json(P(K, 'sumber_dataset.json'), orient='records', force_ascii=False, indent=1); PK.to_json(P(K, 'paket_siap_unduh.json'), orient='records', force_ascii=False, indent=1)
    print(ring.to_string(index=False)); return ring
