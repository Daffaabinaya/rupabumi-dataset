# RUPABUMI FASE 3: data terolah (hasil analisis) per kab/kota.
# Jalan setelah fase 1 (SELESAI.txt) dan fase 2 (SELESAI_FASE2.txt) untuk wilayah yang sama.
# Masukan: zip fase 1 dan 2 wilayah itu (dari folder OUT, atau diambil dengan rclone dari REMOTE),
# ditambah cache nasional fase 2 (sesar, mangrove) dan COG JRC Global Surface Water (transisi air).
# Tanpa Google Earth Engine. Semua masukan berlisensi terbuka; lisensi tiap hasil mengikuti masukan paling ketat.
# Setiap file diberi label: hasil olahan Rupabumi, untuk referensi, bukan data resmi.
# Tidak menulis nama atau email siapa pun ke file. Wilayah dengan SELESAI_FASE3.txt dilewati.
import os, re, gc, io, glob, json, math, time, shutil, zipfile, datetime, subprocess, traceback, warnings
import numpy as np, pandas as pd, geopandas as gpd, shapely, pyogrio, rasterio
from rasterio import features
from rasterio.warp import reproject
from rasterio.enums import Resampling
from rasterio.transform import Affine
from scipy import ndimage as ndi
import rupabumi_dataset as r

warnings.filterwarnings('ignore')
P, log, CFG = r.P, r.log, r.CFG
REMOTE = os.environ.get('REMOTE', '')
MAX_SEL = int(os.environ.get('F3_MAX_SEL', '25000000'))      # batas jumlah sel grid analisis (memori)
F2 = P(CFG['CACHE'], 'fase2'); F3 = P(CFG['CACHE'], 'fase3')
LABEL = 'Hasil olahan Rupabumi, untuk referensi, bukan data resmi.'
VERSI = 'fase3-v1'

# ---------------- sumber dan lisensi ----------------
SUMBER = {
 'cop':   ('Copernicus DEM GLO-30', 'Lisensi Copernicus DEM (bebas, termasuk komersial, wajib atribusi)', r.COP[1]),
 'wc':    ('ESA WorldCover 2021', 'CC BY 4.0', '© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium.'),
 'hansen':('Hansen/UMD Global Forest Change v1.12', 'CC BY 4.0', 'Hansen, M. C. et al. 2013. High-Resolution Global Maps of 21st-Century Forest Cover Change. Science 342: 850-853.'),
 'jrc':   ('JRC Global Surface Water v1.4', 'Bebas dengan atribusi', 'Source: EC JRC/Google. Pekel, J.-F. et al. 2016. High-resolution mapping of global surface water and its long-term changes. Nature 540: 418-422.'),
 'hrsl':  ('Meta HRSL 30 m', 'CC BY 4.0', r.HRSL[1]),
 'wpop':  ('WorldPop 2020 100 m', 'CC BY 4.0', 'WorldPop (www.worldpop.org), University of Southampton. Global High Resolution Population Denominators 2020, constrained, UN adjusted.'),
 'chirps':('CHIRPS v2.0', 'Domain publik (CC0)', 'Funk, C. et al. 2015. The climate hazards infrared precipitation with stations. Scientific Data 2: 150066.'),
 'soil':  ('SoilGrids 2.0', 'CC BY 4.0', 'Poggio, L. et al. 2021. SoilGrids 2.0. SOIL 7: 217-240. Data ISRIC - World Soil Information.'),
 'firms': ('NASA FIRMS (MODIS dan VIIRS)', 'Data NASA, bebas dengan sitasi', "We acknowledge the use of data and/or imagery from NASA's Fire Information for Resource Management System (FIRMS), part of NASA's ESDIS."),
 'gem':   ('GEM Global Active Faults', 'CC BY-SA 4.0', 'Styron, R. and Pagani, M. 2020. The GEM Global Active Faults Database. Earthquake Spectra 36(1_suppl): 160-180.'),
 'gmw':   ('Global Mangrove Watch v3.0', 'CC BY 4.0', 'Bunting, P. et al. 2022. Global Mangrove Extent Change 1996-2020: Global Mangrove Watch Version 3.0. Remote Sensing 14(15): 3657.'),
 'glofas':('JRC CEMS-GloFAS flood hazard v2.1', 'ODbL 1.0', 'European Commission, Joint Research Centre. Global river flood hazard maps, CEMS-GloFAS v2.1.'),
 'osm':   ('Overture Maps (OpenStreetMap dan sumber lain)', 'ODbL 1.0', r.ODBL[1]),
 'poi':   ('Overture Maps Places', 'CDLA Permissive 2.0', 'Overture Maps Foundation, tema places (antara lain Meta, Microsoft, Foursquare). CDLA Permissive 2.0.'),
}
def lisensi_hasil(src):
    lis = [SUMBER[k][1] for k in src if k in SUMBER]
    if any('BY-SA' in l for l in lis): return 'CC BY-SA 4.0 (karya turunan wajib dibagi dengan lisensi yang sama)'
    if any('ODbL' in l for l in lis): return 'ODbL 1.0 (bila disebar ulang sebagai database, sebarkan dengan ODbL juga)'
    return 'CC BY 4.0 (wajib atribusi ke semua sumber di bawah)'

# ---------------- daftar produk (untuk BACA_SAYA) ----------------
GRUP = {
 'kebencanaan': 'Kebencanaan dan keterpaparan penduduk dan bangunan',
 'lahan_pertanian': 'Lahan dan pertanian: kemampuan lahan, lahan kritis, kesesuaian lahan, erosi',
 'hutan_lingkungan': 'Hutan dan lingkungan: deforestasi, fragmentasi hutan, mangrove, ruang terbuka hijau',
 'air_das': 'Air dan DAS: DAS, sub-DAS, jaringan aliran, akumulasi aliran, TWI, frekuensi air',
 'iklim': 'Iklim dari CHIRPS: kelas curah hujan, Oldeman, Schmidt-Ferguson, bulan basah dan kering',
 'morfologi': 'Morfologi: kelas ketinggian, kelas lereng, aspek, kelengkungan, bentuk lahan TPI, kekasaran relief',
 'penduduk_permukiman': 'Penduduk dan permukiman: grid 1 km, area terbangun, klaster permukiman, jaringan jalan',
 'aksesibilitas': 'Aksesibilitas: jarak, waktu tempuh, isokron, penduduk dalam jangkauan',
 'pesisir': 'Pesisir: sempadan pantai dan sungai, zona pesisir, kerentanan pesisir indikatif',
 'pusat_kegiatan': 'Pusat kegiatan: kepadatan dan hotspot POI',
 'statistik': 'Statistik ringkas (CSV) per kab/kota dan per kecamatan',
}
class Produk:
    def __init__(s): s.daftar = []; s.dilewati = []
    def tambah(s, grup, file, judul, metode, src, rujukan='', legenda=None, catatan=''):
        s.daftar.append(dict(grup=grup, file=file, judul=judul, metode=metode, src=list(src), rujukan=rujukan, legenda=legenda, catatan=catatan))
    def lewati(s, tema, alasan): s.dilewati.append((tema, alasan)); log('  fase 3 lewati:', tema, '-', alasan)

# ---------------- grid analisis ----------------
class Grid:
    def __init__(s, tr, shape):
        s.tr = tr; s.shape = shape; s.H, s.W = shape; s.res = abs(tr.a)
        lat = tr.f + tr.e * s.H / 2
        s.dx = s.res * 111320 * math.cos(math.radians(lat)); s.dy = abs(tr.e) * 110540
        s.m2 = s.dx * s.dy; s.ha = s.m2 / 1e4
        s.bounds = (tr.c, tr.f + tr.e * s.H, tr.c + tr.a * s.W, tr.f)
    def turun(s, f):
        H = int(math.ceil(s.H / f)); W = int(math.ceil(s.W / f))
        return Grid(Affine(s.tr.a * f, 0, s.tr.c, 0, s.tr.e * f, s.tr.f), (H, W))
    def dengan_res(s, res):
        W = int(math.ceil((s.bounds[2] - s.bounds[0]) / res)); H = int(math.ceil((s.bounds[3] - s.bounds[1]) / res))
        return Grid(Affine(res, 0, s.bounds[0], 0, -res, s.bounds[3]), (H, W))
    def xy(s, rows, cols):
        return s.tr.c + s.tr.a * (cols + 0.5), s.tr.f + s.tr.e * (rows + 0.5)
    def rc(s, x, y):
        return np.floor((y - s.tr.f) / s.tr.e).astype(np.int64), np.floor((x - s.tr.c) / s.tr.a).astype(np.int64)

RS = {'near': Resampling.nearest, 'bil': Resampling.bilinear, 'avg': Resampling.average, 'max': Resampling.max, 'mode': Resampling.mode}
def ke_grid(path, G, band=1, rs='near', fill=np.nan):
    """Baca raster ke grid G (WGS84). Nilai nodata jadi fill."""
    with rasterio.open(path) as s:
        nd = s.nodata; out = np.full(G.shape, np.nan, 'float32')
        reproject(rasterio.band(s, band), out, src_transform=s.transform, src_crs=s.crs, src_nodata=nd,
                  dst_transform=G.tr, dst_crs='EPSG:4326', dst_nodata=np.nan, resampling=RS[rs])
    if not (isinstance(fill, float) and math.isnan(fill)): out[np.isnan(out)] = fill
    return out
def isi_nan(a, M=None):
    """Isi sel kosong dengan nilai sel terdekat yang berisi (untuk data kasar seperti CHIRPS dan SoilGrids)."""
    bad = np.isnan(a)
    if not bad.any() or bad.all(): return a
    idx = ndi.distance_transform_edt(bad, return_distances=False, return_indices=True)
    return a[tuple(idx)]
def jumlah_titik(G, x, y, w=None):
    """Jumlahkan titik (atau bobot) ke sel grid."""
    rr, cc = G.rc(np.asarray(x), np.asarray(y)); ok = (rr >= 0) & (rr < G.H) & (cc >= 0) & (cc < G.W)
    out = np.zeros(G.shape, 'float64'); np.add.at(out, (rr[ok], cc[ok]), 1.0 if w is None else np.asarray(w)[ok]); return out
def rasterkan(geoms, G, all_touched=True, val=1, dtype='uint8'):
    geoms = [g for g in geoms if g is not None and not g.is_empty]
    if not geoms: return np.zeros(G.shape, dtype)
    return features.rasterize(((g, val) for g in geoms), out_shape=G.shape, transform=G.tr, all_touched=all_touched, fill=0, dtype=dtype)
def jarak(mask, G):
    """Jarak garis lurus (m) ke sel True terdekat."""
    if not mask.any(): return np.full(G.shape, np.inf, 'float32')
    return ndi.distance_transform_edt(~mask, sampling=(G.dy, G.dx)).astype('float32')
def skor(a, batas, nilai):
    """batas naik; nilai panjangnya len(batas)+1."""
    return np.asarray(nilai, 'float32')[np.digitize(a, batas)]
def kelas5(S):
    return np.digitize(S, [1.8, 2.6, 3.4, 4.2]).astype('uint8') + 1
def panjang_per_sel(G, geoms, step_m=20):
    """Panjang garis (km) per sel grid: garis dipecah per ~20 m lalu titik tengah segmen dijumlahkan."""
    if len(geoms) == 0: return np.zeros(G.shape)
    deg = step_m / 111320.0
    g = shapely.segmentize(np.asarray(geoms), deg); xs, ys, ws = [], [], []
    for geom in g:
        for part in shapely.get_parts(geom):
            c = shapely.get_coordinates(part)
            if len(c) < 2: continue
            mx = (c[1:, 0] + c[:-1, 0]) / 2; my = (c[1:, 1] + c[:-1, 1]) / 2
            ddx = (c[1:, 0] - c[:-1, 0]) * 111320 * np.cos(np.radians(my)); ddy = (c[1:, 1] - c[:-1, 1]) * 110540
            xs.append(mx); ys.append(my); ws.append(np.hypot(ddx, ddy) / 1000)
    if not xs: return np.zeros(G.shape)
    return jumlah_titik(G, np.concatenate(xs), np.concatenate(ys), np.concatenate(ws))
def blok(a, f, how='sum'):
    """Agregasi blok f x f (untuk grid 1 km)."""
    H, W = a.shape; H2, W2 = -(-H // f), -(-W // f)
    b = np.zeros((H2 * f, W2 * f), a.dtype if how != 'count' else 'float64'); b[:H, :W] = a
    b = b.reshape(H2, f, W2, f)
    return b.sum(axis=(1, 3)) if how == 'sum' else b.max(axis=(1, 3))

# ---------------- penulisan ----------------
class Penulis:
    def __init__(s, od, G, M, prod):
        s.od = od; s.G = G; s.M = M; s.prod = prod; s.ada = {}; os.makedirs(od, exist_ok=True)
    def saring(s, src): return [k for k in src if s.ada.get(k, True)]
    def tif(s, grup, nama, arrs, dtype, nodata, judul, metode, src, rujukan='', legenda=None, catatan='', desc=None, G=None, M=None, presisi=None):
        G = G or s.G; M = s.M if M is None else M; src = s.saring(src)
        if not isinstance(arrs, (list, tuple)): arrs = [arrs]
        d = P(s.od, grup); os.makedirs(d, exist_ok=True); f = P(d, nama + '.tif')
        prof = dict(driver='GTiff', height=G.H, width=G.W, count=len(arrs), dtype=dtype, crs='EPSG:4326', transform=G.tr, nodata=nodata,
                    compress='deflate', tiled=True, blockxsize=256, blockysize=256, predictor=3 if dtype.startswith('float') else 2 if dtype != 'uint8' else 1, BIGTIFF='IF_SAFER')
        with rasterio.open(f, 'w', **prof) as o:
            for i, a in enumerate(arrs):
                a = np.asarray(a, dtype='float64' if dtype.startswith('float') else None)
                if dtype.startswith('float'): a = np.where(np.isfinite(a), np.round(a, presisi) if presisi is not None else a, nodata)
                if M is not None: a = np.where(M, a, nodata)
                o.write(a.astype(dtype), i + 1)
                if desc: o.set_band_description(i + 1, desc[i])
            o.update_tags(KETERANGAN=LABEL, SUMBER=', '.join(SUMBER[k][0] for k in src), METODE=metode[:900], VERSI=VERSI)
        if legenda: qml(P(d, nama + '.qml'), legenda); legenda_csv(P(d, nama + '_legenda.csv'), legenda)
        s.prod.tambah(grup, nama + '.tif', judul, metode, src, rujukan, legenda, catatan)
    def vek(s, grup, nama, layers, judul, metode, src, rujukan='', catatan='', shp=False):
        d = P(s.od, grup); os.makedirs(d, exist_ok=True); f = P(d, nama + '.gpkg'); n = 0; src = s.saring(src)
        for L, g in layers.items():
            if g is None or len(g) == 0: continue
            g = g.copy(); g['keterangan'] = 'hasil olahan Rupabumi'
            n += r.tulis(g, f, L, False)
            if shp: tulis_shp(g, P(d, 'shp'), L)
        if n: s.prod.tambah(grup, nama + '.gpkg', judul, metode, src, rujukan, None, catatan)
        return n
    def csv(s, grup, nama, df, judul, metode, src, rujukan='', catatan=''):
        if df is None or len(df) == 0: return
        src = s.saring(src); d = P(s.od, grup); os.makedirs(d, exist_ok=True); df.to_csv(P(d, nama + '.csv'), index=False, encoding='utf-8')
        s.prod.tambah(grup, nama + '.csv', judul, metode, src, rujukan, None, catatan)

def nama_pendek(cols):
    """Nama kolom unik maksimal 10 huruf untuk SHP."""
    out, pakai = {}, set()
    for c in cols:
        if c == 'geometry': continue
        n = c[:10]; i = 1
        while n in pakai: i += 1; n = c[:10 - len(str(i))] + str(i)
        pakai.add(n); out[c] = n
    return out
def tulis_shp(g, sd, L):
    os.makedirs(sd, exist_ok=True); mp = nama_pendek(g.columns)
    gt = g.geometry.geom_type.replace({'MultiPolygon': 'Polygon', 'MultiLineString': 'LineString', 'MultiPoint': 'Point'})
    for t, suf in [('Point', 'titik'), ('LineString', 'garis'), ('Polygon', 'poligon')]:
        s = g[gt == t]
        if s.empty: continue
        nm = L if gt.nunique() == 1 else f'{L}_{suf}'
        s.rename(columns=mp).to_file(P(sd, nm + '.shp'), driver='ESRI Shapefile', encoding='utf-8')
    pd.DataFrame({'kolom_shp': list(mp.values()), 'kolom_lengkap': list(mp.keys())}).to_csv(P(sd, L + '_nama_kolom.csv'), index=False)
def qml(path, leg):
    items = '\n'.join(f'          <paletteEntry value="{k}" label="{lab}" color="{c}" alpha="255"/>' for k, lab, c in leg)
    open(path, 'w', encoding='utf-8').write(f'''<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>
<qgis version="3.28">
  <pipe>
    <rasterrenderer type="paletted" band="1" opacity="1" alphaBand="-1" nodataColor="">
      <colorPalette>
{items}
      </colorPalette>
    </rasterrenderer>
  </pipe>
</qgis>
''')
def legenda_csv(path, leg):
    pd.DataFrame(leg, columns=['kode', 'kelas', 'warna']).to_csv(path, index=False, encoding='utf-8')

# palet
P5 = ['#1a9850', '#a6d96a', '#ffffbf', '#fdae61', '#d73027']
def leg5(nama=('Sangat rendah', 'Rendah', 'Sedang', 'Tinggi', 'Sangat tinggi'), warna=P5):
    return [(i + 1, nama[i], warna[i]) for i in range(len(nama))]

# ---------------- masukan ----------------
def _daftar_harus(d):
    """Nama zip yang tercatat di SELESAI.txt dan SELESAI_FASE2.txt wilayah ini."""
    n = set()
    for m in ['SELESAI.txt', 'SELESAI_FASE2.txt']:
        f = P(d, m)
        if os.path.exists(f): n |= {l.strip() for l in open(f) if l.strip().endswith('.zip')}
    return n
def siapkan_masukan(rel, tmp, coba=4):
    """Ekstrak zip fase 1 dan 2 wilayah ke tmp. Zip disalin dari OUT lokal; yang sudah dipindah ke Drive diambil lagi lewat rclone (REMOTE).
    Diulang sampai semua zip yang tercatat di penanda selesai ada (pengunggah latar bisa sedang memindahkan zip)."""
    shutil.rmtree(tmp, ignore_errors=True); zd = P(tmp, '_z'); os.makedirs(zd, exist_ok=True)
    harus = _daftar_harus(P(CFG['OUT'], rel))
    for i in range(coba):
        for z in glob.glob(P(CFG['OUT'], rel, '*.zip')):
            b = os.path.basename(z)
            if '_olahan_' in b or os.path.exists(P(zd, b)): continue
            try: shutil.copy(z, P(zd, b))
            except Exception: pass
        if REMOTE:
            subprocess.run(['rclone', 'copy', f'{REMOTE}/{rel}', zd, '--include', '*.zip', '--exclude', '*_olahan_*', '--ignore-existing', '--transfers', '8', '-q'], check=False)
        ada = {os.path.basename(z) for z in glob.glob(P(zd, '*.zip'))}
        kurang = harus - ada
        if not kurang: break
        log(f'  menunggu {len(kurang)} zip masukan (percobaan {i + 1})'); time.sleep(90)
    n = 0
    for z in sorted(glob.glob(P(zd, '*.zip'))):
        try:
            with zipfile.ZipFile(z) as zz:
                for nm in zz.namelist():
                    if nm.startswith('shp/') or nm in ('BACA_SAYA.txt', 'LISENSI.txt'): continue
                    zz.extract(nm, tmp)
            n += 1
        except Exception as e: log('  zip masukan rusak, dilewati:', os.path.basename(z), repr(e)[:80])
    shutil.rmtree(zd, ignore_errors=True)
    return n

def baca_gpkg(path, prefix=None, cols=None):
    if not path or not os.path.exists(path): return None
    gs = []
    for L, _ in pyogrio.list_layers(path):
        if prefix and not L.startswith(prefix): continue
        g = pyogrio.read_dataframe(path, layer=L, columns=cols)
        if len(g): gs.append(g)
    if not gs: return None
    return gpd.GeoDataFrame(pd.concat(gs, ignore_index=True), geometry='geometry', crs=4326)

class Dasar:
    """Semua lapisan dasar di grid analisis G (dari Copernicus DEM 30 m; diperkasar bila wilayah sangat luas)."""
    def __init__(s, tmp, poly, slug_):
        s.tmp = tmp; s.poly = poly; s.slug = slug_
        dem = s.f('dem_copernicus_glo30.tif')
        if not dem: raise IOError('DEM fase 1 tidak ada untuk wilayah ini')
        with rasterio.open(dem) as q: G0 = Grid(q.transform, (q.height, q.width))
        s.fct = max(1, math.ceil(math.sqrt(G0.H * G0.W / MAX_SEL)))
        s.G = G = G0 if s.fct == 1 else G0.turun(s.fct)
        s.Z = ke_grid(dem, G, rs='avg' if s.fct > 1 else 'near')
        s.M = rasterkan([poly], G, all_touched=False).astype(bool) & np.isfinite(s.Z)
        if s.M.sum() < 20: s.M = rasterkan([poly], G, all_touched=True).astype(bool) & np.isfinite(s.Z)
        s.Zf = isi_nan(s.Z.copy()).astype('float32')
        s.res_m = round((G.dx * G.dy) ** 0.5)
        s.luas_ha = float(s.M.sum() * G.ha)
        # lereng dan aspek
        gy, gx = np.gradient(s.Zf, G.dy, G.dx)
        mag = np.hypot(gx, gy); s.lereng_pct = (mag * 100).astype('float32'); s.lereng_deg = np.degrees(np.arctan(mag)).astype('float32')
        s.aspek = (np.degrees(np.arctan2(-gx, gy)) % 360).astype('float32'); del gx, gy, mag
        # tutupan lahan dan lainnya
        p = s.f('tutupan_lahan_esa_worldcover_2021.tif'); s.wc = ke_grid(p, G, rs='mode', fill=0).astype('uint8') if p else None
        p = s.f('hutan_hansen_tutupan_pohon_2000_persen.tif'); s.tc = ke_grid(p, G, rs='near', fill=0) if p else None
        p = s.f('hutan_hansen_tahun_hilang_hutan_2001_2024.tif'); s.loss = ke_grid(p, G, rs='near', fill=0).astype('uint8') if p else None
        p = s.f('air_permukaan_jrc_kejadian_1984_2021.tif'); s.occ = ke_grid(p, G, rs='near', fill=0) if p else None
        if s.occ is not None: s.occ[s.occ > 100] = 0
        p = s.f('bahaya_banjir_jrc_rp10_kedalaman_m.tif'); s.fl10 = ke_grid(p, G, rs='near', fill=0) if p else None
        p = s.f('bahaya_banjir_jrc_rp100_kedalaman_m.tif'); s.fl100 = ke_grid(p, G, rs='near', fill=0) if p else None
        # iklim
        p = s.f('curah_hujan_chirps_rata_tahunan_*.tif'); s.ch = isi_nan(ke_grid(p, G, rs='bil')) if p else None
        s.ch_bulan_path = s.f('curah_hujan_chirps_rata_bulanan_*.tif'); s.ch_seri_path = s.f('curah_hujan_chirps_bulanan_*.tif')
        # tanah (rata-rata tertimbang 0-30 cm)
        s.tanah = {}
        for nm in ['liat', 'pasir', 'debu', 'karbon_organik', 'ph_h2o', 'ktk']:
            p = s.f(f'tanah_soilgrids_{nm}.tif')
            if not p: continue
            with rasterio.open(p) as q: nb = q.count
            bs = [ke_grid(p, G, band=b, rs='bil') for b in range(1, min(3, nb) + 1)]
            w = [5, 10, 15][:len(bs)]; v = sum(np.where(np.isnan(b), 0, b) * wi for b, wi in zip(bs, w)) / sum(w)
            v[np.isnan(bs[0])] = np.nan; s.tanah[nm] = isi_nan(v)
        if s.tanah:  # satuan biasa
            for nm in ['liat', 'pasir', 'debu']:
                if nm in s.tanah: s.tanah[nm] = s.tanah[nm] / 10.0            # persen
            if 'karbon_organik' in s.tanah: s.tanah['karbon_organik'] = s.tanah['karbon_organik'] / 100.0  # persen C
            if 'ph_h2o' in s.tanah: s.tanah['ph_h2o'] = s.tanah['ph_h2o'] / 10.0
            if 'ktk' in s.tanah: s.tanah['ktk'] = s.tanah['ktk'] / 10.0      # cmol(c)/kg
        # penduduk: titik pusat piksel dijumlahkan ke grid (total tetap)
        s.pop, s.pop_src = None, None
        for p, k in [(s.f('penduduk_meta_hrsl_30m.tif'), 'hrsl'), (s.f('penduduk_worldpop_100m_2020.tif'), 'wpop')]:
            if not p: continue
            with rasterio.open(p) as q:
                a = q.read(1).astype('float32'); nd = q.nodata; t = q.transform
            ok = np.isfinite(a) & (a > 0) & ((a != nd) if nd is not None else True); rr, cc = np.nonzero(ok)
            s.pop = jumlah_titik(G, t.c + t.a * (cc + 0.5), t.f + t.e * (rr + 0.5), a[ok]).astype('float32'); s.pop[~s.M] = 0; s.pop_src = k; del a; break
        # bangunan
        s.bld_n = s.bld_luas = None; s.bld_xy = None
        p = s.f('bangunan.gpkg')
        if p:
            b = pyogrio.read_dataframe(p, columns=['luas_m2'])
            c = shapely.centroid(b.geometry.values); x, y = shapely.get_x(c), shapely.get_y(c)
            s.bld_xy = np.c_[x, y]; s.bld_n = jumlah_titik(G, x, y).astype('float32'); s.bld_luas = jumlah_titik(G, x, y, b.luas_m2.fillna(0).values).astype('float32')
            del b, c
        # vektor
        s.jalan = baca_gpkg(s.f('jalan_dan_rel.gpkg'), 'jalan', ['kelas_osm', 'nama'])
        s.air = baca_gpkg(s.f('sungai_dan_perairan.gpkg'), 'perairan', ['nama', 'kelas_osm', 'jenis'])
        s.poi = baca_gpkg(s.f('fasum_dan_poi.gpkg'), 'poi', ['nama', 'kelompok', 'kategori', 'kategori_alt'])
        s.infra = baca_gpkg(s.f('infrastruktur.gpkg'), 'infrastruktur', ['nama', 'tipe', 'kelas'])
        s.alam = baca_gpkg(s.f('bentang_alam_pulau_gunung.gpkg'), None, ['nama', 'kelas'])
        s.kec = baca_gpkg(s.f('batas_wilayah.gpkg'), 'kecamatan', ['nama'])
        s.firms = baca_gpkg(s.f('titik_panas_firms.gpkg'), 'titik_panas')
        s.pantai = garis_pantai(poly, slug_)
        s.pesisir = s.pantai is not None and s.pantai.length * 111 > 0.5   # > ~0,5 km garis pantai
        s.hid = None; s.jarak_pantai = None; s.abrasi = None
    def f(s, pat):
        x = sorted(glob.glob(P(s.tmp, pat))); return x[0] if x else None

def garis_pantai(poly, slug_):
    """Garis pantai = batas kab/kota yang tidak bersinggungan dengan wilayah darat lain (dari batas_dasar nasional)."""
    B = P(CFG['CACHE'], 'batas_dasar.gpkg')
    if not os.path.exists(B): return None
    b = poly.bounds; bb = (b[0] - 0.05, b[1] - 0.05, b[2] + 0.05, b[3] + 0.05)
    k = gpd.read_file(B, layer='kabkota', bbox=bb)
    lain = k[k.slug != slug_].geometry
    darat = shapely.union_all(shapely.make_valid(lain.values)) if len(lain) else shapely.Polygon()
    garis = shapely.make_valid(poly).boundary
    if not darat.is_empty: garis = garis.difference(darat.buffer(0.0005))
    return None if garis.is_empty else garis

# ---------------- hidrologi (pysheds) ----------------
if not hasattr(np, 'in1d'): np.in1d = np.isin   # pysheds lama memakai np.in1d
ARAH = {64: (-1, 0), 128: (-1, 1), 1: (0, 1), 2: (1, 1), 4: (1, 0), 8: (1, -1), 16: (0, -1), 32: (-1, -1)}
def lompat(rec):
    """Pointer jumping: tiap sel diarahkan ke sel ujung (yang menunjuk dirinya sendiri)."""
    t = rec.copy()
    for _ in range(80):
        t2 = t[t]
        if np.array_equal(t2, t): break
        t = t2
    return t
class Hidro: pass
def hidrologi(D, ambang_km2=None):
    import pyproj
    from pysheds.grid import Grid as PG
    from pysheds.sview import Raster, ViewFinder
    G, M = D.G, D.M; H, W = G.shape; N = H * W
    zz = np.where(M, D.Zf, np.nanmin(D.Zf[M]) - 50).astype('float64')
    vf = ViewFinder(affine=G.tr, shape=G.shape, crs=pyproj.Proj('EPSG:4326'), nodata=np.nan)
    g = PG(viewfinder=vf); dem = Raster(zz, viewfinder=vf)
    dem = g.resolve_flats(g.fill_depressions(g.fill_pits(dem)))
    fdr = g.flowdir(dem); accr = np.asarray(g.accumulation(fdr)).astype('float64').ravel()
    fd = np.asarray(fdr).astype('int32'); zc = np.asarray(dem).astype('float32'); del dem, fdr
    idx = np.arange(N, dtype=np.int64).reshape(H, W); rec = idx.ravel().copy()
    for code, (dr, dc) in ARAH.items():
        rr, cc = np.nonzero(fd == code); r2, c2 = rr + dr, cc + dc
        ok = (r2 >= 0) & (r2 < H) & (c2 >= 0) & (c2 < W)
        rec[rr[ok] * W + cc[ok]] = r2[ok] * W + c2[ok]
    del fd, idx
    Mf = M.ravel(); rec[~Mf] = np.flatnonzero(~Mf)
    keluar = Mf & ~Mf[rec]; rec[keluar] = np.flatnonzero(keluar)          # sel yang mengalir keluar wilayah = outlet
    acc = accr; acc[~Mf] = 0; del accr
    h = Hidro(); h.rec = rec; h.acc = acc; h.zc = zc
    ambang_km2 = ambang_km2 or max(0.5, 0.25 * D.fct ** 2)
    h.ambang_km2 = ambang_km2; thr = ambang_km2 * 1e6 / G.m2
    h.sungai = (acc >= thr) & Mf
    # orde Strahler dan ruas (link)
    s_idx = np.flatnonzero(h.sungai); s_idx = s_idx[np.argsort(acc[s_idx], kind='stable')]
    h.orde, h.ruas = _strahler(s_idx, rec, h.sungai)
    # HAND: tinggi di atas sungai terdekat searah aliran
    r3 = rec.copy(); r3[h.sungai] = np.flatnonzero(h.sungai); tgt = lompat(r3)
    h.hand = (zc.ravel() - zc.ravel()[tgt]).reshape(H, W).astype('float32'); h.hand[h.hand < 0] = 0; del r3, tgt
    # DAS: ujung aliran (outlet ke laut/batas)
    h.das = lompat(rec).reshape(H, W)
    # sub-DAS: tiap ruas orde >= k berhenti di sel paling hilirnya
    so_max = int(h.orde.max()) if h.orde.size else 0
    h.k_sub = max(2, so_max - 3) if so_max >= 3 else 1
    r4 = rec.copy()
    if h.orde.size:
        df = pd.DataFrame({'c': s_idx, 'ruas': h.ruas, 'orde': h.orde, 'acc': acc[s_idx]})
        akhir = df.sort_values('acc').groupby('ruas').tail(1); akhir = akhir[akhir.orde >= h.k_sub].c.values
        r4[akhir] = akhir
    h.sub = lompat(r4).reshape(H, W); del r4
    h.s_idx = s_idx
    sl = np.maximum(np.tan(np.radians(D.lereng_deg)), 0.001)
    a = (acc.reshape(H, W) * G.m2) / math.sqrt(G.m2)
    h.twi = np.log(a / sl).astype('float32'); h.sca = a.astype('float32')
    h.acc_km2 = (acc.reshape(H, W) * G.m2 / 1e6).astype('float32')
    return h
def _akumulasi(order, rec, acc):
    try:
        import numba
        @numba.njit(cache=False)
        def jalan(order, rec, acc):
            for c in order:
                d = rec[c]
                if d != c: acc[d] += acc[c]
            return acc
        return jalan(order, rec, acc)
    except ImportError:
        for c in order.tolist():
            d = rec[c]
            if d != c: acc[d] += acc[c]
        return acc
def _strahler(s_idx, rec, is_s):
    n = len(s_idx); orde = np.zeros(n, 'uint8'); ruas = np.zeros(n, 'int64')
    if n == 0: return orde, ruas
    pos = {c: i for i, c in enumerate(s_idx.tolist())}
    maxo = {}; cnt = {}; nin = {}; up1 = {}; nruas = 0; recl = rec[s_idx].tolist()
    for i, c in enumerate(s_idx.tolist()):
        k = nin.get(c, 0)
        if k == 0: o = 1
        else:
            m = maxo[c]; o = m + 1 if cnt[c] >= 2 else m
        if k == 1 and orde[pos[up1[c]]] == o: L = ruas[pos[up1[c]]]
        else: nruas += 1; L = nruas
        orde[i] = o; ruas[i] = L
        d = recl[i]
        if d != c and d in pos:
            nin[d] = nin.get(d, 0) + 1; up1[d] = c
            if o > maxo.get(d, 0): maxo[d] = o; cnt[d] = 1
            elif o == maxo[d]: cnt[d] += 1
    return orde, ruas
def garis_sungai(D, h):
    """Vektor jaringan aliran dari DEM: satu garis per ruas, dengan orde Strahler."""
    G = D.G; W = G.W
    if not len(h.s_idx): return None
    df = pd.DataFrame({'c': h.s_idx, 'ruas': h.ruas, 'orde': h.orde, 'acc': h.acc[h.s_idx]}).sort_values(['ruas', 'acc'])
    geoms, rows = [], []
    for L, g in df.groupby('ruas', sort=False):
        cs = g.c.values; last = h.rec[cs[-1]]
        if last != cs[-1]: cs = np.append(cs, last)
        if len(cs) < 2: continue
        x, y = G.xy(cs // W, cs % W)
        geoms.append(shapely.LineString(np.c_[x, y])); rows.append((int(L), int(g.orde.iloc[0]), float(g.acc.iloc[-1] * G.m2 / 1e6)))
    if not geoms: return None
    gdf = gpd.GeoDataFrame(rows, columns=['id_ruas', 'orde_strahler', 'luas_hulu_km2'], geometry=geoms, crs=4326)
    gdf['geometry'] = gdf.geometry.simplify(G.res * 0.5)
    gdf['panjang_km'] = (gdf.to_crs(gdf.estimate_utm_crs()).length / 1000).round(3)
    gdf['luas_hulu_km2'] = gdf.luas_hulu_km2.round(2)
    return gdf
def poligon_label(lab, G, M, minpx=1):
    """Ubah raster label (int) jadi poligon per label."""
    lab = lab.astype('int64'); u, inv = np.unique(lab[M], return_inverse=True)
    rel = np.zeros(lab.shape, 'int32'); rel[M] = inv + 1
    shp = [(shapely.geometry.shape(g), int(v)) for g, v in features.shapes(rel, mask=M, transform=G.tr) if v > 0]
    if not shp: return None
    g = gpd.GeoDataFrame({'id': [v for _, v in shp]}, geometry=[s for s, _ in shp], crs=4326).dissolve('id').reset_index()
    g['label'] = u[g.id.values - 1]
    return g

# ================= PRODUK =================
NAMA_BULAN = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni', 'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember']
def _beruntun_maks(b):
    """Jumlah bulan berurutan terpanjang (melingkar Desember ke Januari). b: (12, H, W) bool."""
    bb = np.concatenate([b, b], axis=0); run = np.zeros(b.shape[1:], 'int16'); best = np.zeros_like(run)
    for i in range(24):
        run = np.where(bb[i], run + 1, 0); best = np.maximum(best, run)
    return np.minimum(best, 12)
def daftar_kelas(D, tema, file, arr, leg, bahaya=False, G=None):
    D.kelas.append(dict(tema=tema, file=file, arr=arr, leg=leg, bahaya=bahaya, G=G))

def produk_iklim(D, W):
    out = {}
    if not D.ch_seri_path and not D.ch_bulan_path:
        D.prod.lewati('Iklim', 'data CHIRPS fase 2 belum ada untuk wilayah ini'); return out
    src = ['chirps']; base = D.ch_bulan_path or D.ch_seri_path
    with rasterio.open(base) as q: Gc = Grid(q.transform, (q.height, q.width))
    Mc = rasterkan([D.poly], Gc, all_touched=True).astype(bool)
    if D.ch_bulan_path:
        with rasterio.open(D.ch_bulan_path) as q: C = q.read().astype('float32'); C[C == q.nodata] = np.nan
    if D.ch_seri_path:
        with rasterio.open(D.ch_seri_path) as q:
            S = q.read().astype('float32'); S[S == q.nodata] = np.nan; dS = list(q.descriptions)
        yrs = np.array([int(x[:4]) for x in dS]); mon = np.array([int(x[5:7]) for x in dS])
        if not D.ch_bulan_path: C = np.stack([np.nanmean(S[mon == m], axis=0) for m in range(1, 13)])
    Mc &= np.isfinite(C).all(axis=0)
    if Mc.sum() == 0: D.prod.lewati('Iklim', 'sel CHIRPS kosong'); return out
    C = np.stack([isi_nan(c) for c in C]); A = C.sum(axis=0)
    per = os.path.basename(base).split('_')[-2:]; per = f"{per[0]}-{per[1].replace('.tif', '')}"
    # kelas curah hujan tahunan dan bulanan
    bt = [1000, 1500, 2000, 2500, 3000, 3500, 4000]
    LT = [(1, '< 1.000 mm', '#d73027'), (2, '1.000-1.500 mm', '#f46d43'), (3, '1.500-2.000 mm', '#fdae61'), (4, '2.000-2.500 mm', '#fee090'),
          (5, '2.500-3.000 mm', '#e0f3f8'), (6, '3.000-3.500 mm', '#abd9e9'), (7, '3.500-4.000 mm', '#74add1'), (8, '> 4.000 mm', '#4575b4')]
    kt = (np.digitize(A, bt) + 1).astype('uint8')
    W.tif('iklim', 'olahan_curah_hujan_tahunan_kelas', [kt, A], 'float32', -9999, f'Curah hujan tahunan rata-rata {per} dan kelasnya',
          'Jumlah 12 rata-rata bulanan CHIRPS v2.0 (normal 30 tahun). Band 1 = kelas (1-8, interval 500 mm), band 2 = mm/tahun. Resolusi asli CHIRPS 0,05 derajat (~5,5 km).',
          src, 'Funk dkk. (2015).', LT, desc=['kelas', 'mm_per_tahun'], G=Gc, M=Mc)
    bm = [20, 50, 100, 150, 200, 300, 400, 500]
    LM = [(1, '0-20 mm (rendah)', '#8c510a'), (2, '21-50 mm (rendah)', '#bf812d'), (3, '51-100 mm (rendah)', '#dfc27d'), (4, '101-150 mm (menengah)', '#f6e8c3'),
          (5, '151-200 mm (menengah)', '#c7eae5'), (6, '201-300 mm (menengah)', '#80cdc1'), (7, '301-400 mm (tinggi)', '#35978f'), (8, '401-500 mm (tinggi)', '#01665e'), (9, '> 500 mm (sangat tinggi)', '#003c30')]
    km = [(np.digitize(C[m], bm) + 1).astype('uint8') for m in range(12)]
    W.tif('iklim', 'olahan_curah_hujan_bulanan_kelas', km, 'uint8', 0, f'Kelas curah hujan bulanan rata-rata {per} (12 band, Januari-Desember)',
          'Rata-rata curah hujan tiap bulan CHIRPS dikelaskan memakai pembagian kelas curah hujan bulanan yang lazim dipakai BMKG (0-20, 21-50, 51-100, 101-150, 151-200, 201-300, 301-400, 401-500, >500 mm).',
          src, 'Funk dkk. (2015); kelas mengikuti pembagian yang lazim pada informasi iklim BMKG.', LM, desc=NAMA_BULAN, G=Gc, M=Mc)
    # Oldeman
    bb = _beruntun_maks(C > 200); bk = _beruntun_maks(C < 100)
    huruf = np.digitize(bb, [3, 5, 7, 10]); huruf = 4 - huruf          # 0=A ... 4=E
    sub = np.digitize(bk, [2, 4, 7]) + 1
    old = ((huruf + 1) * 10 + sub).astype('uint8')
    warna = {'A': '#08306b', 'B': '#2171b5', 'C': '#6baed6', 'D': '#fdae6b', 'E': '#d94801'}
    LO = [(h * 10 + s, f"{'ABCDE'[h - 1]}{s}", warna['ABCDE'[h - 1]]) for h in range(1, 6) for s in range(1, 5)]
    W.tif('iklim', 'olahan_iklim_oldeman', [old, bb.astype('uint8'), bk.astype('uint8')], 'uint8', 0, 'Tipe iklim (agroklimat) Oldeman',
          'Dari rata-rata bulanan CHIRPS: bulan basah (BB) > 200 mm, bulan kering (BK) < 100 mm. Zona utama dari jumlah BB berurutan (A > 9, B 7-9, C 5-6, D 3-4, E < 3), subzona dari BK berurutan (1 < 2, 2 = 2-3, 3 = 4-6, 4 > 6). Band 1 kode (11 = A1 ... 54 = E4), band 2 BB berurutan, band 3 BK berurutan.',
          src, 'Oldeman, L. R. 1975. An agro-climatic map of Java. Contr. Centr. Res. Inst. Agric. Bogor No. 17.', LO, desc=['kode_oldeman', 'bulan_basah_berurutan', 'bulan_kering_berurutan'], G=Gc, M=Mc)
    # Schmidt-Ferguson dan jumlah bulan basah/kering
    if D.ch_seri_path:
        th = [y for y in np.unique(yrs) if (yrs == y).sum() == 12]
        BKy = np.stack([(S[(yrs == y)] < 60).sum(axis=0) for y in th]).astype('float32'); BBy = np.stack([(S[(yrs == y)] > 100).sum(axis=0) for y in th]).astype('float32')
        bk_sf = isi_nan(np.where(Mc, BKy.mean(axis=0), np.nan)); bb_sf = isi_nan(np.where(Mc, BBy.mean(axis=0), np.nan))
        Q = np.where(bb_sf > 0, bk_sf / np.maximum(bb_sf, 1e-6), 99).astype('float32')
        sf = (np.digitize(Q, [0.143, 0.333, 0.6, 1.0, 1.67, 3.0, 7.0]) + 1).astype('uint8')
        LS = [(i + 1, f'{t}', c) for i, (t, c) in enumerate(zip(['A sangat basah', 'B basah', 'C agak basah', 'D sedang', 'E agak kering', 'F kering', 'G sangat kering', 'H luar biasa kering'],
                                                                     ['#08306b', '#2171b5', '#4292c6', '#9ecae1', '#fdd0a2', '#fd8d3c', '#d94801', '#7f2704']))]
        W.tif('iklim', 'olahan_iklim_schmidt_ferguson', [sf, Q], 'float32', -9999, f'Tipe iklim Schmidt-Ferguson ({th[0]}-{th[-1]})',
              'Per tahun dihitung bulan kering (< 60 mm) dan bulan basah (> 100 mm) dari CHIRPS bulanan, lalu Q = rata-rata BK / rata-rata BB. Tipe A (Q < 0,143), B (0,143-0,333), C (0,333-0,6), D (0,6-1), E (1-1,67), F (1,67-3), G (3-7), H (> 7). Band 1 kode tipe, band 2 nilai Q.',
              src, 'Schmidt, F. H. dan Ferguson, J. H. A. 1951. Rainfall types based on wet and dry period ratios for Indonesia with Western New Guinea. Verhandelingen No. 42, Djawatan Meteorologi dan Geofisik, Jakarta.', LS, desc=['tipe', 'nilai_Q'], G=Gc, M=Mc)
        W.tif('iklim', 'olahan_jumlah_bulan_basah_kering', [(C > 200).sum(0), (C < 100).sum(0), bb_sf, bk_sf], 'float32', -9999, 'Jumlah bulan basah dan bulan kering',
              'Band 1 dan 2: jumlah bulan basah (> 200 mm) dan kering (< 100 mm) per tahun menurut kriteria Oldeman dari rata-rata bulanan. Band 3 dan 4: rata-rata jumlah bulan basah (> 100 mm) dan kering (< 60 mm) per tahun menurut kriteria Schmidt-Ferguson.',
              src, 'Oldeman (1975); Schmidt dan Ferguson (1951).', desc=['BB_oldeman', 'BK_oldeman', 'BB_schmidt_ferguson_rata', 'BK_schmidt_ferguson_rata'], G=Gc, M=Mc)
        out['bk_sf'] = isi_nan(_kegrid(bk_sf, Gc, D.G))
    else: D.prod.lewati('Schmidt-Ferguson', 'seri bulanan CHIRPS tidak ada')
    # poligon zona iklim
    lay = {}
    for nm, arr, leg in [('oldeman', old, LO), ('kelas_curah_hujan_tahunan', kt, LT)] + ([('schmidt_ferguson', sf, LS)] if D.ch_seri_path else []):
        g = poligon_kelas(arr, Gc, Mc, leg, D.poly)
        if g is not None: lay[nm] = g
    W.vek('iklim', 'olahan_zona_iklim', lay, 'Poligon zona iklim (Oldeman, Schmidt-Ferguson, kelas curah hujan tahunan)', 'Poligon dari raster kelas di atas, dipotong batas wilayah.', src)
    # faktor R erosivitas (Roose 1975, satuan SI) dan curah hujan bulanan di grid analisis
    out['R'] = isi_nan(_kegrid(A * 0.5 * 17.02, Gc, D.G))
    out['ch'] = isi_nan(_kegrid(A, Gc, D.G))
    for k in ['kt', 'old']: pass
    daftar_kelas(D, 'Kelas curah hujan tahunan', 'olahan_curah_hujan_tahunan_kelas', _kegrid(kt, Gc, D.G, 'near'), LT)
    daftar_kelas(D, 'Tipe iklim Oldeman', 'olahan_iklim_oldeman', _kegrid(old, Gc, D.G, 'near'), LO)
    if D.ch_seri_path: daftar_kelas(D, 'Tipe iklim Schmidt-Ferguson', 'olahan_iklim_schmidt_ferguson', _kegrid(sf, Gc, D.G, 'near'), LS)
    return out
def _kegrid(a, Gs, G, rs='bil'):
    out = np.full(G.shape, np.nan, 'float32')
    reproject(a.astype('float32'), out, src_transform=Gs.tr, src_crs='EPSG:4326', dst_transform=G.tr, dst_crs='EPSG:4326', src_nodata=np.nan, dst_nodata=np.nan, resampling=RS[rs])
    return out
def poligon_kelas(arr, G, M, leg, poly=None, minpx=0):
    a = np.where(M, arr, 0).astype('int32')
    if minpx:
        a = features.sieve(a, minpx, mask=M) if a.any() else a
    g = [(shapely.geometry.shape(s), int(v)) for s, v in features.shapes(a, mask=(a > 0), transform=G.tr)]
    if not g: return None
    lab = {k: l for k, l, _ in leg}
    gdf = gpd.GeoDataFrame({'kode': [v for _, v in g]}, geometry=[s for s, _ in g], crs=4326).dissolve('kode').reset_index()
    gdf['kelas'] = gdf.kode.map(lab)
    if poly is not None: gdf = r.potong_v(gdf, shapely.make_valid(poly))
    gdf['luas_ha'] = (gdf.to_crs(6933).area / 1e4).round(2)
    return gdf[['kode', 'kelas', 'luas_ha', 'geometry']]

def produk_morfologi(D, W):
    G, Z, M = D.G, D.Zf, D.M; src = ['cop']; res = f'{D.res_m} m'
    LK = [(1, '< 100 m', '#1a9641'), (2, '100-500 m', '#a6d96a'), (3, '500-1.000 m', '#ffffbf'), (4, '1.000-1.500 m', '#fdae61'),
          (5, '1.500-2.000 m', '#e66101'), (6, '2.000-3.000 m', '#a6611a'), (7, '> 3.000 m', '#ffffff')]
    kt = (np.digitize(Z, [100, 500, 1000, 1500, 2000, 3000]) + 1).astype('uint8')
    W.tif('morfologi', 'olahan_kelas_ketinggian', kt, 'uint8', 0, 'Kelas ketinggian tempat (m dpl)', f'Copernicus DEM dikelaskan menjadi 7 kelas. Resolusi {res}. DEM adalah DSM (termasuk tajuk pohon dan bangunan).', src, '', LK)
    daftar_kelas(D, 'Kelas ketinggian', 'olahan_kelas_ketinggian', kt, LK)
    LL = [(1, '0-8% datar', '#1a9641'), (2, '8-15% landai', '#a6d96a'), (3, '15-25% agak curam', '#ffffbf'), (4, '25-45% curam', '#fdae61'), (5, '> 45% sangat curam', '#d7191c')]
    kl = (np.digitize(D.lereng_pct, [8, 15, 25, 45]) + 1).astype('uint8')
    W.tif('morfologi', 'olahan_kelas_lereng', kl, 'uint8', 0, 'Kelas lereng (SK Menteri Pertanian No. 837/Kpts/Um/11/1980)', f'Lereng persen dari Copernicus DEM ({res}), lima kelas 0-8, 8-15, 15-25, 25-45, > 45%.',
          src, 'SK Menteri Pertanian No. 837/Kpts/Um/11/1980 dan No. 683/Kpts/Um/8/1981 tentang kriteria dan tata cara penetapan hutan lindung dan hutan produksi.', LL)
    daftar_kelas(D, 'Kelas lereng (SK Mentan 837/1980)', 'olahan_kelas_lereng', kl, LL)
    LV = [(1, '0-2% datar', '#1a9641'), (2, '2-7% landai', '#a6d96a'), (3, '7-15% miring', '#d9ef8b'), (4, '15-30% agak curam', '#fee08b'), (5, '30-70% curam', '#fdae61'), (6, '70-140% sangat curam', '#f46d43'), (7, '> 140% terjal', '#a50026')]
    kv = (np.digitize(D.lereng_pct, [2, 7, 15, 30, 70, 140]) + 1).astype('uint8')
    W.tif('morfologi', 'olahan_kelas_lereng_van_zuidam', kv, 'uint8', 0, 'Kelas lereng menurut Van Zuidam', f'Lereng persen dari Copernicus DEM ({res}), tujuh kelas Van Zuidam.', src, 'Van Zuidam, R. A. 1985. Aerial Photo-Interpretation in Terrain Analysis and Geomorphologic Mapping. Smits Publishers, The Hague.', LV)
    daftar_kelas(D, 'Kelas lereng (Van Zuidam)', 'olahan_kelas_lereng_van_zuidam', kv, LV)
    LA = [(1, 'Datar (lereng < 2%)', '#bdbdbd'), (2, 'Utara', '#e41a1c'), (3, 'Timur laut', '#ff7f00'), (4, 'Timur', '#ffff33'), (5, 'Tenggara', '#4daf4a'),
          (6, 'Selatan', '#00ced1'), (7, 'Barat daya', '#377eb8'), (8, 'Barat', '#984ea3'), (9, 'Barat laut', '#f781bf')]
    ka = ((((D.aspek + 22.5) % 360) // 45).astype('uint8') + 2); ka[D.lereng_pct < 2] = 1
    W.tif('morfologi', 'olahan_aspek', ka, 'uint8', 0, 'Arah hadap lereng (aspek)', 'Delapan arah mata angin dari aspek DEM (derajat dari utara searah jarum jam); lereng < 2% = datar.', src, 'Burrough, P. A. dan McDonnell, R. A. 1998. Principles of Geographical Information Systems. Oxford University Press.', LA)
    daftar_kelas(D, 'Arah hadap lereng', 'olahan_aspek', ka, LA)
    # kelengkungan Zevenbergen dan Thorne (1987)
    zp = np.pad(Z, 1, mode='edge'); z = lambda i, j: zp[1 + i:1 + i + G.H, 1 + j:1 + j + G.W]
    Lx, Ly = G.dx, G.dy
    Dd = ((z(0, -1) + z(0, 1)) / 2 - Z) / Lx ** 2; Ee = ((z(-1, 0) + z(1, 0)) / 2 - Z) / Ly ** 2
    Ff = (-z(-1, -1) + z(-1, 1) + z(1, -1) - z(1, 1)) / (4 * Lx * Ly); Gg = (-z(0, -1) + z(0, 1)) / (2 * Lx); Hh = (z(-1, 0) - z(1, 0)) / (2 * Ly)
    den = Gg ** 2 + Hh ** 2; den = np.where(den < 1e-12, np.nan, den)
    prof = (-2 * (Dd * Gg ** 2 + Ee * Hh ** 2 + Ff * Gg * Hh) / den * 100).astype('float32'); plan = (2 * (Dd * Hh ** 2 + Ee * Gg ** 2 - Ff * Gg * Hh) / den * 100).astype('float32')
    W.tif('morfologi', 'olahan_kelengkungan', [np.nan_to_num(prof), np.nan_to_num(plan)], 'float32', -9999, 'Kelengkungan lereng (profil dan planform)',
          'Metode Zevenbergen dan Thorne pada jendela 3x3 sel, satuan 1/100 m (sama dengan ArcGIS). Band 1 profil: negatif = cembung, positif = cekung ke arah lereng. Band 2 planform: positif = menyebar (punggungan), negatif = mengumpul (lembah).',
          src, 'Zevenbergen, L. W. dan Thorne, C. R. 1987. Quantitative analysis of land surface topography. Earth Surface Processes and Landforms 12: 47-56.', desc=['profil', 'planform'], presisi=2)
    del Dd, Ee, Ff, Gg, Hh, den, prof, plan
    # TPI dan bentuk lahan (Weiss 2001)
    def tpi(rad_m):
        ky = max(1, int(round(rad_m / G.dy))); kx = max(1, int(round(rad_m / G.dx)))
        return Z - ndi.uniform_filter(Z, size=(2 * ky + 1, 2 * kx + 1), mode='nearest')
    def std(a):
        v = a[M]; return (a - v.mean()) / (v.std() + 1e-9)
    rk, rb = max(300, 3 * D.res_m), max(2000, 20 * D.res_m)
    sn, ln = std(tpi(rk)), std(tpi(rb))
    lf = np.full(G.shape, 6, 'uint8')
    lf[(sn <= -1) & (ln <= -1)] = 1; lf[(sn <= -1) & (ln > -1) & (ln < 1)] = 2; lf[(sn <= -1) & (ln >= 1)] = 3
    lf[(sn > -1) & (sn < 1) & (ln <= -1)] = 4; lf[(sn > -1) & (sn < 1) & (ln > -1) & (ln < 1) & (D.lereng_deg <= 5)] = 5
    lf[(sn > -1) & (sn < 1) & (ln >= 1)] = 7; lf[(sn >= 1) & (ln <= -1)] = 8; lf[(sn >= 1) & (ln > -1) & (ln < 1)] = 9; lf[(sn >= 1) & (ln >= 1)] = 10
    LF = [(1, 'Ngarai / alur sungai dalam', '#08306b'), (2, 'Alur di lereng tengah, lembah dangkal', '#2171b5'), (3, 'Alur di dataran tinggi, hulu', '#6baed6'),
          (4, 'Lembah berbentuk U', '#9ecae1'), (5, 'Dataran', '#ffffcc'), (6, 'Lereng terbuka', '#c7e9c0'), (7, 'Lereng atas, mesa', '#a1d99b'),
          (8, 'Punggung lokal, bukit di lembah', '#fd8d3c'), (9, 'Punggung lereng tengah, bukit kecil di dataran', '#e6550d'), (10, 'Puncak gunung, punggung tinggi', '#a63603')]
    W.tif('morfologi', 'olahan_bentuk_lahan_tpi', lf, 'uint8', 0, 'Bentuk lahan berbasis TPI (10 kelas Weiss)',
          f'Topographic Position Index = ketinggian sel dikurangi rata-rata sekitarnya, pada radius kecil {rk} m dan besar {rb} m, lalu dibakukan (z-score) di wilayah ini. Kelas mengikuti Weiss (2001).',
          src, 'Weiss, A. 2001. Topographic Position and Landforms Analysis. Poster, ESRI User Conference, San Diego.', LF)
    daftar_kelas(D, 'Bentuk lahan TPI', 'olahan_bentuk_lahan_tpi', lf, LF)
    del sn, ln
    # kekasaran relief
    tri = np.sqrt(sum((z(i, j) - Z) ** 2 for i in (-1, 0, 1) for j in (-1, 0, 1) if (i, j) != (0, 0))).astype('float32')
    k = max(1, int(round(250 / G.dy))); kx = max(1, int(round(250 / G.dx)))
    rel = (ndi.maximum_filter(Z, size=(2 * k + 1, 2 * kx + 1), mode='nearest') - ndi.minimum_filter(Z, size=(2 * k + 1, 2 * kx + 1), mode='nearest')).astype('float32')
    kr = (np.digitize(rel, [5, 25, 75, 200, 500]) + 1).astype('uint8')
    LR = [(1, 'Datar (< 5 m)', '#ffffcc'), (2, 'Berombak (5-25 m)', '#d9f0a3'), (3, 'Bergelombang (25-75 m)', '#addd8e'), (4, 'Berbukit (75-200 m)', '#fdae61'), (5, 'Berbukit curam (200-500 m)', '#f46d43'), (6, 'Bergunung (> 500 m)', '#a50026')]
    W.tif('morfologi', 'olahan_kekasaran_relief', [kr, tri], 'float32', -9999, 'Kekasaran relief',
          'Band 1 kelas relief dari beda tinggi lokal (maksimum dikurangi minimum dalam jendela kira-kira 500 x 500 m); ambang kelas ditetapkan Rupabumi mengikuti konsep beda tinggi Van Zuidam. Band 2 Terrain Ruggedness Index (Riley dkk. 1999) per sel, m.',
          src, 'Riley, S. J., DeGloria, S. D. dan Elliot, R. 1999. A terrain ruggedness index that quantifies topographic heterogeneity. Intermountain Journal of Sciences 5: 23-27; Van Zuidam (1985).', LR, desc=['kelas_relief', 'TRI_m'], presisi=1)
    daftar_kelas(D, 'Kekasaran relief', 'olahan_kekasaran_relief', kr, LR)

def produk_air(D, h, W):
    G, M = D.G, D.M; src = ['cop']; res = f'{D.res_m} m'
    ref_h = 'Fill depresi: Wang dan Liu (2006); arah aliran D8: O\'Callaghan dan Mark (1984); pustaka pysheds (Bartos 2020).'
    W.tif('air_das', 'olahan_akumulasi_aliran_km2', h.acc_km2, 'float32', -9999, 'Akumulasi aliran (luas daerah tangkapan di hulu tiap sel, km2)',
          f'DEM Copernicus ({res}) diisi cekungannya, arah aliran D8, lalu dihitung luas semua sel yang mengalir ke tiap sel. Hanya aliran di dalam wilayah ini.', src, ref_h, presisi=3)
    W.tif('air_das', 'olahan_twi', h.twi, 'float32', -9999, 'Topographic Wetness Index (indeks kebasahan topografi)',
          'TWI = ln(a / tan b), a = luas tangkapan spesifik (m2 per m lebar sel), b = sudut lereng. Nilai tinggi = cenderung basah/tergenang.', src,
          'Beven, K. J. dan Kirkby, M. J. 1979. A physically based, variable contributing area model of basin hydrology. Hydrological Sciences Bulletin 24: 43-69.', presisi=2)
    W.tif('air_das', 'olahan_hand', h.hand, 'float32', -9999, 'HAND: ketinggian di atas aliran terdekat (m)',
          f'Beda tinggi tiap sel dengan sel sungai (jaringan aliran DEM, luas hulu >= {h.ambang_km2} km2) yang dicapainya searah aliran.', src,
          'Nobre, A. D. dkk. 2011. Height Above the Nearest Drainage - a hydrologically relevant new terrain model. Journal of Hydrology 404: 13-29.', presisi=1)
    sg = garis_sungai(D, h)
    lay = {}
    if sg is not None: lay['jaringan_aliran'] = sg
    # DAS
    luas = pd.Series(np.ones(M.sum())).groupby(h.das[M]).sum() * G.ha / 100
    das = h.das.copy(); kecil = luas[luas < 5].index.values; das[np.isin(das, kecil)] = -1; das[~M] = -1
    g = poligon_label(np.where(M, das, -1), G, M)
    if g is not None:
        g['luas_km2'] = (g.to_crs(6933).area / 1e6).round(2)
        g['jenis'] = np.where(g.label == -1, 'gabungan DAS kecil (< 5 km2) di pesisir/tepi', 'DAS')
        g = nama_das(g, D); g.loc[g.label == -1, 'nama_das'] = None
        g['das_id'] = range(1, len(g) + 1); lay['das'] = g[['das_id', 'nama_das', 'jenis', 'luas_km2', 'geometry']]
    ls_ = pd.Series(np.ones(M.sum())).groupby(h.sub[M]).sum() * G.ha / 100
    sub = h.sub.copy(); sub[np.isin(sub, ls_[ls_ < 1].index.values)] = -1; sub[~M] = -1
    gs = poligon_label(np.where(M, sub, -1), G, M)
    if gs is not None:
        gs['luas_km2'] = (gs.to_crs(6933).area / 1e6).round(3); gs = nama_das(gs, D)
        gs.loc[gs.label == -1, 'nama_das'] = None
        gs['jenis'] = np.where(gs.label == -1, 'gabungan sub-DAS kecil (< 1 km2)', 'sub-DAS')
        if sg is not None:
            j = gpd.overlay(sg[['panjang_km', 'geometry']], gs[['id', 'geometry']], how='intersection', keep_geom_type=True)
            j['pj'] = j.to_crs(j.estimate_utm_crs()).length / 1000
            pj = j.groupby('id').pj.sum(); gs['panjang_aliran_km'] = gs.id.map(pj).fillna(0).round(2)
            gs['kerapatan_aliran_km_km2'] = (gs.panjang_aliran_km / gs.luas_km2.clip(lower=1e-6)).round(3)
            gs['kelas_kerapatan'] = pd.cut(gs.kerapatan_aliran_km_km2, [-1, 0.25, 10, 25, 1e9], labels=['rendah (< 0,25)', 'sedang (0,25-10)', 'tinggi (10-25)', 'sangat tinggi (> 25)']).astype(str)
        gs['subdas_id'] = range(1, len(gs) + 1); lay['sub_das'] = gs.drop(columns=['id', 'label'])
    W.vek('air_das', 'olahan_das_dan_aliran', lay, 'DAS, sub-DAS, dan jaringan aliran dari DEM (orde Strahler)',
          f'Dari DEM Copernicus ({res}): isi cekungan, arah aliran D8, akumulasi aliran. Sel dengan luas hulu >= {h.ambang_km2} km2 = aliran. Orde Strahler per ruas. DAS = daerah yang mengalir ke satu titik keluar (laut atau batas wilayah); DAS < 5 km2 digabung. Sub-DAS = daerah tangkapan tiap ruas orde >= {h.k_sub}; sub-DAS < 1 km2 digabung. Kerapatan aliran = panjang aliran / luas sub-DAS (kelas Soewarno 1991). Nama DAS diambil dari sungai bernama terpanjang di OpenStreetMap yang ada di dalamnya.',
          src + ['osm'], ref_h + ' Strahler, A. N. 1957. Quantitative analysis of watershed geomorphology. Transactions AGU 38: 913-920. Soewarno. 1991. Hidrologi: Pengukuran dan Pengolahan Data Aliran Sungai. Nova, Bandung.',
          'DAS dan sub-DAS dihitung di dalam batas kab/kota, sehingga DAS yang melintas batas wilayah ikut terpotong. Garis aliran dari DEM bisa berbeda dari sungai OSM di dataran sangat datar dan rawa.',
          shp=D.shp)
    if D.occ is not None:
        o = D.occ; kf = np.zeros(G.shape, 'uint8'); kf[(o > 0) & (o < 25)] = 1; kf[(o >= 25) & (o < 50)] = 2; kf[(o >= 50) & (o < 75)] = 3; kf[o >= 75] = 4
        LW = [(1, 'Jarang tergenang (1-25% waktu)', '#c6dbef'), (2, 'Musiman (25-50%)', '#6baed6'), (3, 'Sering (50-75%)', '#2171b5'), (4, 'Permanen (>= 75%)', '#08306b')]
        W.tif('air_das', 'olahan_kelas_frekuensi_air', kf, 'uint8', 0, 'Kelas frekuensi air permukaan 1984-2021', 'Frekuensi kejadian air JRC GSW dikelaskan ke 4 kelas. 0 = tidak pernah tergenang.', ['jrc'], 'Pekel dkk. (2016).', LW)
        daftar_kelas(D, 'Kelas frekuensi air permukaan', 'olahan_kelas_frekuensi_air', kf, LW)
def nama_das(g, D):
    g['nama_das'] = None
    if D.air is None or not len(D.air): return g
    s = D.air[D.air.geom_type.isin(['LineString', 'MultiLineString']) & D.air.nama.notna() & D.air.kelas_osm.isin(['river', 'stream', 'canal'])][['nama', 'geometry']]
    if not len(s): return g
    j = gpd.overlay(s, g[['id', 'geometry']], how='intersection', keep_geom_type=True)
    if not len(j): return g
    j['pj'] = j.to_crs(j.estimate_utm_crs()).length
    best = j.groupby(['id', 'nama']).pj.sum().reset_index().sort_values('pj').groupby('id').tail(1).set_index('id').nama
    g['nama_das'] = g.id.map(lambda i: ('DAS ' + re.sub(r'^(sungai|sei|kali|krueng|batang|way|air|ci)\s+', '', best[i], flags=re.I).title()) if i in best.index else None)
    return g

# ---------------- kebencanaan ----------------
WC_NAMA = {10: 'pohon', 20: 'semak', 30: 'rumput', 40: 'pertanian', 50: 'terbangun', 60: 'terbuka', 70: 'salju', 80: 'air', 90: 'lahan basah', 95: 'mangrove', 100: 'lumut'}
def skor_wc(wc, tabel, lain=3):
    out = np.full(wc.shape, lain, 'float32')
    for k, v in tabel.items(): out[wc == k] = v
    return out
def gabung(parts):
    """parts: list (bobot, skor atau None). Bobot dinormalisasi ulang bila ada yang kosong."""
    ok = [(w, s) for w, s in parts if s is not None]; tw = sum(w for w, _ in ok)
    return sum(w * s for w, s in ok) / tw, [w for w, s in parts if s is None]
def teks_bobot(nama_bobot, parts):
    return '; '.join(f'{n} {w:.0%}' + ('' if s is not None else ' (data tidak ada, bobot dibagi ulang)') for (n, w), (_, s) in zip(nama_bobot, parts))
LEG_BAHAYA = leg5()
def produk_bencana(D, h, W, ik):
    G, M = D.G, D.M; res = f'{D.res_m} m'
    air_mask = np.zeros(G.shape, bool)
    if D.air is not None and len(D.air):
        air_mask |= rasterkan(D.air.geometry.values, G).astype(bool)
    if h is not None: air_mask |= h.sungai.reshape(G.shape)
    D.jarak_air = jarak(air_mask, G)
    clay = D.tanah.get('liat'); sand = D.tanah.get('pasir')
    air_perm = (D.wc == 80) if D.wc is not None else np.zeros(G.shape, bool)
    # 1. kerawanan banjir
    parts = [(0.20, skor(D.lereng_pct, [8, 15, 25, 45], [5, 4, 3, 2, 1])),
             (0.25, skor(h.hand, [1, 3, 5, 10], [5, 4, 3, 2, 1]) if h is not None else None),
             (0.15, skor(D.jarak_air, [100, 250, 500, 1000], [5, 4, 3, 2, 1])),
             (0.15, skor(ik.get('ch', D.ch), [1500, 2000, 2500, 3000], [1, 2, 3, 4, 5]) if ik.get('ch', D.ch) is not None else None),
             (0.10, skor(clay, [15, 25, 35, 45], [1, 2, 3, 4, 5]) if clay is not None else None),
             (0.15, skor_wc(D.wc, {50: 5, 90: 5, 95: 4, 40: 4, 20: 3, 30: 3, 60: 3, 10: 1}) if D.wc is not None else None)]
    nb = [('lereng', .2), ('HAND (beda tinggi dengan aliran terdekat)', .25), ('jarak ke sungai/badan air', .15), ('curah hujan tahunan', .15), ('kadar liat tanah', .1), ('tutupan lahan', .15)]
    S, _ = gabung(parts); kb = kelas5(S); kb[air_perm] = 6
    LB = LEG_BAHAYA + [(6, 'Badan air permanen', '#4575b4')]
    W.tif('kebencanaan', 'olahan_kerawanan_banjir', kb, 'uint8', 0, 'Kerawanan banjir (indikatif, 5 kelas)',
          f'Overlay skor berbobot (skor 1-5 tiap faktor): {teks_bobot(nb, parts)}. Skor total dikelaskan interval sama: <= 1,8 sangat rendah ... > 4,2 sangat tinggi. Badan air permanen = kelas 6. Resolusi {res}.',
          ['cop', 'osm', 'chirps', 'soil', 'wc'], 'Pola skoring mengikuti Paimin, Sukresno dan Pramono (2009) Teknik Mitigasi Banjir dan Tanah Longsor, Tropenbos International Indonesia, serta Darmawan, Hani\'ah dan Suprayogi (2017) Jurnal Geodesi Undip 6(1); bobot ditetapkan Rupabumi. HAND: Nobre dkk. (2011).', LB,
          'Indikatif. Bukan peta resmi BNPB/InaRISK dan tidak menggantikan kajian risiko bencana.')
    daftar_kelas(D, 'Kerawanan banjir', 'olahan_kerawanan_banjir', kb, LB, True)
    # 2. HAND dan potensi genangan
    if h is not None:
        kg = np.digitize(h.hand, [1, 2, 5, 10]).astype('uint8'); kg = (5 - kg).astype('uint8')   # 5 = <1 m ... 1 = >10 m
        kg[air_perm] = 6
        LG = [(1, 'Tidak berpotensi (HAND > 10 m)', '#f7fbff'), (2, 'Sangat rendah (5-10 m)', '#c6dbef'), (3, 'Rendah (2-5 m)', '#6baed6'), (4, 'Sedang (1-2 m)', '#2171b5'), (5, 'Tinggi (< 1 m)', '#08306b'), (6, 'Badan air permanen', '#252525')]
        W.tif('kebencanaan', 'olahan_potensi_genangan_hand', kg, 'uint8', 0, 'Potensi genangan dari HAND',
              'Sel yang tingginya dekat dengan aliran terdekat (HAND kecil) berpotensi tergenang saat muka air naik. Kelas HAND < 1, 1-2, 2-5, 5-10, > 10 m. Nilai HAND ada di paket Air dan DAS.',
              ['cop'], 'Nobre dkk. (2011); Rennó, C. D. dkk. 2008. HAND, a new terrain descriptor using SRTM-DEM. Remote Sensing of Environment 112: 3469-3481.', LG)
        daftar_kelas(D, 'Potensi genangan (HAND)', 'olahan_potensi_genangan_hand', kg, LG, True)
    # 3. kerawanan longsor (tanpa data OSM agar lisensi tidak bercampur dengan CC BY-SA)
    js = None
    if D.sesar is not None and len(D.sesar):
        js = jarak_vektor(D.sesar.geometry.values, D, 0.5)
    parts = [(0.35, skor(D.lereng_pct, [8, 15, 25, 45], [1, 2, 3, 4, 5])),
             (0.20, skor(ik.get('ch', D.ch), [1500, 2000, 2500, 3000], [1, 2, 3, 4, 5]) if ik.get('ch', D.ch) is not None else None),
             (0.15, skor(clay, [15, 25, 35, 45], [1, 2, 3, 4, 5]) if clay is not None else None),
             (0.15, skor_wc(D.wc, {10: 1, 95: 1, 20: 3, 30: 3, 50: 3, 40: 4, 60: 5, 90: 1}) if D.wc is not None else None),
             (0.10, skor(js, [500, 1000, 2000, 5000], [5, 4, 3, 2, 1]) if js is not None else None),
             (0.05, skor(D.Zf, [100, 500, 1000, 2000], [1, 2, 3, 4, 5]))]
    nb = [('lereng', .35), ('curah hujan tahunan', .2), ('kadar liat tanah', .15), ('tutupan lahan', .15), ('jarak ke sesar aktif', .1), ('ketinggian', .05)]
    S, _ = gabung(parts); kl = kelas5(S); kl[D.lereng_pct < 5] = 1; kl[air_perm] = 6
    W.tif('kebencanaan', 'olahan_kerawanan_longsor', kl, 'uint8', 0, 'Kerawanan tanah longsor (indikatif, 5 kelas)',
          f'Overlay skor berbobot: {teks_bobot(nb, parts)}. Lereng < 5% langsung sangat rendah. Kelas interval sama. Resolusi {res}.',
          ['cop', 'chirps', 'soil', 'wc'] + (['gem'] if js is not None else []), 'Pola faktor mengikuti model dugaan Puslittanak (2004) dan Paimin dkk. (2009); bobot ditetapkan Rupabumi.', LB,
          'Indikatif. Tanpa data geologi/jenis batuan resmi. Bukan peta zona kerentanan gerakan tanah PVMBG.')
    daftar_kelas(D, 'Kerawanan longsor', 'olahan_kerawanan_longsor', kl, LB, True)
    if js is not None:
        LJ = [(1, '< 1 km', '#a50026'), (2, '1-2 km', '#d73027'), (3, '2-5 km', '#fdae61'), (4, '5-10 km', '#fee090'), (5, '> 10 km', '#e0f3f8')]
        kj = (np.digitize(js, [1000, 2000, 5000, 10000]) + 1).astype('uint8')
        W.tif('kebencanaan', 'olahan_jarak_sesar_aktif', [kj, js / 1000], 'float32', -9999, 'Jarak ke sesar aktif',
              'Jarak garis lurus ke garis sesar aktif GEM terdekat (termasuk sesar di luar wilayah sampai 50 km). Band 1 kelas, band 2 km.', ['gem'], 'Styron dan Pagani (2020).', LJ,
              'Sesar regional GEM, bukan peta sesar PuSGeN 2017.', desc=['kelas', 'jarak_km'], presisi=2)
        daftar_kelas(D, 'Jarak ke sesar aktif', 'olahan_jarak_sesar_aktif', kj, LJ, True)
    else: D.prod.lewati('Jarak sesar aktif', 'tidak ada sesar GEM dalam 50 km')
    # 4. karhutla
    if D.firms is not None and len(D.firms):
        fx = shapely.get_x(D.firms.geometry.values); fy = shapely.get_y(D.firms.geometry.values)
        tahun = pd.to_datetime(D.firms['tanggal'], errors='coerce').dt.year if 'tanggal' in D.firms else pd.Series([2000])
        ny = max(1, int(tahun.max() - tahun.min() + 1)) if tahun.notna().any() else 20
        Gk = D.G.dengan_res(0.01); cnt = jumlah_titik(Gk, fx, fy)
        sig = 1.0; dens = ndi.gaussian_filter(cnt, sig) / (Gk.m2 / 1e6) / ny * 100   # titik per 100 km2 per tahun
        dens = _kegrid(dens.astype('float32'), Gk, G); dens = isi_nan(dens)
        W.tif('kebencanaan', 'olahan_kepadatan_titik_panas', dens, 'float32', -9999, 'Kepadatan titik panas (hotspot) FIRMS per 100 km2 per tahun',
              f'Titik panas MODIS dan VIIRS ({int(tahun.min()) if tahun.notna().any() else "?"}-{int(tahun.max()) if tahun.notna().any() else "?"}) dihitung per sel 0,01 derajat, dihaluskan Gaussian (sigma 1 sel), dibagi luas dan jumlah tahun.',
              ['firms'], 'Giglio, L. dkk. 2016. The collection 6 MODIS active fire detection algorithm. Remote Sensing of Environment 178: 31-41; Schroeder, W. dkk. 2014. The New VIIRS 375 m active fire detection data product. RSE 143: 85-96.', presisi=3)
    else: dens = None
    jj = jarak(rasterkan(D.jalan.geometry.values, G).astype(bool), G) if D.jalan is not None and len(D.jalan) else None
    jp = jarak(D.bld_n > 0, G) if D.bld_n is not None else None
    bk = ik.get('bk_sf')
    parts = [(0.30, skor(dens, [0.5, 2, 5, 10], [1, 2, 3, 4, 5]) if dens is not None else None),
             (0.25, skor_wc(D.wc, {20: 5, 30: 5, 90: 5, 40: 4, 10: 3, 95: 2, 60: 2, 50: 1}) if D.wc is not None else None),
             (0.15, skor(ik.get('ch', D.ch), [1500, 2000, 2500, 3000], [5, 4, 3, 2, 1]) if ik.get('ch', D.ch) is not None else None),
             (0.10, skor(bk, [1, 2, 3, 4], [1, 2, 3, 4, 5]) if bk is not None else None),
             (0.10, skor(jj, [250, 500, 1000, 2000], [5, 4, 3, 2, 1]) if jj is not None else None),
             (0.10, skor(jp, [250, 500, 1000, 2000], [5, 4, 3, 2, 1]) if jp is not None else None)]
    nb = [('kepadatan titik panas', .3), ('tutupan lahan', .25), ('curah hujan tahunan', .15), ('rata-rata bulan kering', .1), ('jarak ke jalan', .1), ('jarak ke permukiman', .1)]
    S, _ = gabung(parts); kk = kelas5(S); kk[air_perm] = 6; 
    if D.wc is not None: kk[D.wc == 50] = 1
    W.tif('kebencanaan', 'olahan_kerawanan_karhutla', kk, 'uint8', 0, 'Kerawanan kebakaran hutan dan lahan (indikatif)',
          f'Overlay skor berbobot: {teks_bobot(nb, parts)}. Area terbangun = sangat rendah, badan air = kelas 6.',
          ['firms', 'wc', 'chirps', 'osm'], 'Faktor mengikuti kajian kerawanan karhutla yang umum (riwayat titik panas, bahan bakar dari tutupan lahan, iklim, akses manusia); bobot ditetapkan Rupabumi. Data titik panas: Giglio dkk. (2016), Schroeder dkk. (2014).', LB,
          'Indikatif. Belum memakai peta gambut (tidak ada data gambut berlisensi terbuka nasional).')
    daftar_kelas(D, 'Kerawanan karhutla', 'olahan_kerawanan_karhutla', kk, LB, True)
    # 5. kekeringan
    parts = [(0.40, skor(bk, [1, 2, 3, 4], [1, 2, 3, 4, 5]) if bk is not None else None),
             (0.30, skor(ik.get('ch', D.ch), [1500, 2000, 2500, 3000], [5, 4, 3, 2, 1]) if ik.get('ch', D.ch) is not None else None),
             (0.15, skor(sand, [20, 35, 50, 65], [1, 2, 3, 4, 5]) if sand is not None else None),
             (0.15, skor(h.twi, [4, 6, 8, 10], [5, 4, 3, 2, 1]) if h is not None else None)]
    if parts[0][1] is None and parts[1][1] is None:
        D.prod.lewati('Kekeringan', 'data CHIRPS tidak ada')
    else:
        nb = [('rata-rata bulan kering per tahun', .4), ('curah hujan tahunan', .3), ('kadar pasir tanah', .15), ('indeks kebasahan topografi', .15)]
        S, _ = gabung(parts); kd = kelas5(S); kd[air_perm] = 6
        W.tif('kebencanaan', 'olahan_kerawanan_kekeringan', kd, 'uint8', 0, 'Kerawanan kekeringan (indikatif, meteorologis dan lahan)',
              f'Overlay skor berbobot: {teks_bobot(nb, parts)}. Bulan kering = rata-rata jumlah bulan < 60 mm per tahun (CHIRPS).',
              ['chirps', 'soil', 'cop'], 'Konsep kekeringan meteorologis dari jumlah bulan kering (Schmidt dan Ferguson 1951); bobot ditetapkan Rupabumi.', LB,
              'Indikatif. Belum memakai data air tanah dan irigasi.')
        daftar_kelas(D, 'Kerawanan kekeringan', 'olahan_kerawanan_kekeringan', kd, LB, True)
    # 6-8. pesisir: tsunami, kenaikan muka laut, perubahan garis pantai
    if D.pesisir:
        jp_ = jarak_vektor([D.pantai], D, 0.0)
        D.jarak_pantai = jp_
        ts = np.zeros(G.shape, 'uint8')
        ts[(D.Zf <= 20) & (jp_ <= 10000)] = 1; ts[(D.Zf <= 10) & (jp_ <= 5000)] = 2; ts[(D.Zf <= 5) & (jp_ <= 3000)] = 3
        ts[air_perm] = 0
        LT_ = [(1, 'Rendah (<= 20 m, <= 10 km dari pantai)', '#fee08b'), (2, 'Sedang (<= 10 m, <= 5 km)', '#fc8d59'), (3, 'Tinggi (<= 5 m, <= 3 km)', '#d73027')]
        W.tif('kebencanaan', 'olahan_zona_genangan_tsunami_indikatif', ts, 'uint8', 0, 'Zona genangan tsunami indikatif dari elevasi dan jarak pantai',
              'Kombinasi ketinggian DEM dan jarak dari garis pantai: tinggi = <= 5 m dan <= 3 km, sedang = <= 10 m dan <= 5 km, rendah = <= 20 m dan <= 10 km.',
              ['cop', 'osm'], 'Pendekatan ambang elevasi-jarak pantai seperti pada pemetaan bahaya tsunami awal (misal BNPB 2012, Perka BNPB No. 2 Tahun 2012 tentang Pedoman Umum Pengkajian Risiko Bencana); ambang ditetapkan Rupabumi.', LT_,
              'SANGAT INDIKATIF. Tidak memodelkan sumber gempa, tinggi gelombang, atau batimetri. Jangan dipakai untuk jalur evakuasi; pakai peta resmi BNPB/BMKG/InaRISK.')
        daftar_kelas(D, 'Zona genangan tsunami indikatif', 'olahan_zona_genangan_tsunami_indikatif', ts, LT_, True)
        dekat = jp_ <= max(G.dx, G.dy) * 1.5
        slr = np.zeros(G.shape, 'uint8')
        for lv, kode in [(2, 2), (1, 1)]:
            low = (D.Zf <= lv) & M; lab, n = ndi.label(low, structure=np.ones((3, 3)))
            if n:
                kena = np.unique(lab[dekat & low]); kena = kena[kena > 0]; slr[np.isin(lab, kena)] = kode
        LS_ = [(1, 'Tergenang bila muka laut naik 1 m', '#08519c'), (2, 'Tambahan bila naik 2 m', '#6baed6')]
        W.tif('kebencanaan', 'olahan_kenaikan_muka_laut_1m_2m', slr, 'uint8', 0, 'Skenario kenaikan muka laut 1 m dan 2 m',
              'Metode bak mandi terhubung: sel dengan ketinggian DEM <= 1 m (atau 2 m) yang tersambung (8 arah) dengan garis pantai.',
              ['cop', 'osm'], 'Pendekatan bathtub terhubung, misalnya Kulp, S. A. dan Strauss, B. H. 2019. New elevation data triple estimates of global vulnerability to sea-level rise. Nature Communications 10: 4844.', LS_,
              'Copernicus DEM adalah DSM dengan galat vertikal beberapa meter dan belum dikoreksi ke muka laut lokal; hasil sangat kasar. Tidak memperhitungkan tanggul dan pasang surut.')
        daftar_kelas(D, 'Kenaikan muka laut', 'olahan_kenaikan_muka_laut_1m_2m', slr, LS_, True)
        D.abrasi = garis_pantai_jrc(D, W)
    else:
        D.jarak_pantai = None; D.abrasi = None
        D.prod.lewati('Tsunami, kenaikan muka laut, perubahan garis pantai', 'wilayah tidak berbatasan dengan laut')
    # 10. gunung api
    gv = gunung_api(D)
    if gv is not None and len(gv):
        rings = []
        for rr in [3, 5, 10, 15]:
            u = shapely.union_all(gv.to_crs(gv.estimate_utm_crs()).buffer(rr * 1000).values)
            rings.append((rr, gpd.GeoSeries([u], crs=gv.estimate_utm_crs()).to_crs(4326).iloc[0]))
        rows = []; prev = None
        for rr, g_ in rings:
            gg = g_ if prev is None else g_.difference(prev); prev = g_
            rows.append(dict(radius_km=f'{0 if rr == 3 else [3, 5, 10][[5, 10, 15].index(rr)]}-{rr} km', batas_km=rr, geometry=gg))
        cin = gpd.GeoDataFrame(rows, crs=4326); cin = r.potong_v(cin, shapely.make_valid(D.poly))
        W.vek('kebencanaan', 'olahan_radius_gunung_api_indikatif', {'radius_gunung_api': cin, 'gunung_api': gv},
              'Radius indikatif gunung api (3, 5, 10, 15 km)', 'Cincin jarak dari titik gunung api OSM (termasuk gunung api di luar wilayah sampai 30 km).', ['osm'],
              'Radius tetap untuk gambaran awal; bandingkan dengan Peta Kawasan Rawan Bencana (KRB) PVMBG yang resmi.', 'Indikatif, bukan KRB. Status keaktifan gunung tidak dibedakan.', shp=D.shp)
        kv = np.zeros(G.shape, 'uint8')
        for i, (_, row) in enumerate(cin.sort_values('batas_km', ascending=False).iterrows()):
            kv[rasterkan([row.geometry], G, all_touched=False).astype(bool)] = 4 - min(i, 3)
        LV_ = [(1, '10-15 km', '#fee08b'), (2, '5-10 km', '#fdae61'), (3, '3-5 km', '#f46d43'), (4, '0-3 km', '#a50026')]
        daftar_kelas(D, 'Radius gunung api', 'olahan_radius_gunung_api_indikatif', kv, LV_, True)
    else: D.prod.lewati('Radius gunung api', 'tidak ada gunung api dalam 30 km')
def jarak_vektor(geoms, D, margin_deg=0.5):
    """Jarak (m) ke geometri, termasuk yang di luar grid sampai margin_deg; dihitung di grid kasar lalu diperhalus."""
    G = D.G; res = max(G.res, 0.001); b = G.bounds
    Ge = Grid(Affine(res, 0, b[0] - margin_deg, 0, -res, b[3] + margin_deg), (int((b[3] - b[1] + 2 * margin_deg) / res) + 1, int((b[2] - b[0] + 2 * margin_deg) / res) + 1))
    m = rasterkan(list(geoms), Ge).astype(bool)
    if not m.any(): return np.full(G.shape, 1e7, 'float32')
    d = jarak(m, Ge)
    out = _kegrid(d, Ge, G); return isi_nan(out)
def gunung_api(D):
    src = P(CFG['CACHE'], 'ov_land.parquet'); b = D.poly.bounds; bb = [b[0] - 0.3, b[1] - 0.3, b[2] + 0.3, b[3] + 0.3]
    g = None
    if os.path.exists(src):
        g = r.baca(src, bb, ['id', 'names', 'class', 'elevation', 'geometry', 'bbox']); g = g[g['class'] == 'volcano']
        if len(g): g['nama'] = g.names.map(r.nama); g = g[['nama', 'elevation', 'geometry']].rename(columns={'elevation': 'tinggi_mdpl'})
    elif D.alam is not None:
        g = D.alam[D.alam.kelas == 'volcano'][['nama', 'geometry']]
    if g is None or not len(g): return None
    g = g.copy(); g['geometry'] = g.geometry.representative_point(); return g.reset_index(drop=True)
def garis_pantai_jrc(D, W):
    """Abrasi (darat jadi air permanen) dan akresi (air permanen jadi darat) 1984-2021 dari layer transisi JRC GSW, sampai 2 km dari pantai."""
    b = D.poly.bounds; geom = shapely.make_valid(D.poly).buffer(0.02)
    url = lambda ns, ew: r.jfmt(ns, ew).replace('/occurrence/occurrence_', '/transitions/transitions_')
    tmp = P(D.tmp, 'jrc_trans.tif')
    try:
        if not r.potong_r(r.tiles10(geom.bounds, url), geom, tmp, 0): raise IOError('kosong')
    except Exception as e:
        D.prod.lewati('Perubahan garis pantai', 'transisi JRC tidak bisa dibaca: ' + repr(e)[:80]); return None
    with rasterio.open(tmp) as s: t = s.read(1); tr = s.transform
    Gt = Grid(tr, t.shape)
    pz = rasterkan([D.pantai.buffer(0.018)], Gt).astype(bool)
    k = np.zeros(t.shape, 'uint8'); k[(t == 2) & pz] = 1; k[(t == 3) & pz] = 2
    if not k.any(): D.prod.lewati('Perubahan garis pantai', 'tidak ada perubahan air permanen di pesisir'); return None
    LP = [(1, 'Abrasi: darat menjadi air permanen', '#d7191c'), (2, 'Akresi/tanah timbul: air permanen menjadi darat', '#1a9641')]
    W.tif('kebencanaan', 'olahan_perubahan_garis_pantai_1984_2021', k, 'uint8', 0, 'Perubahan garis pantai 1984-2021 (abrasi dan akresi)',
          'Dari layer transitions JRC Global Surface Water: kelas New Permanent (darat jadi air permanen) = abrasi, Lost Permanent (air permanen jadi darat) = akresi, dibatasi sampai 2 km dari garis pantai. Resolusi 30 m (asli JRC).',
          ['jrc', 'osm'], 'Pekel dkk. (2016).', LP, 'Termasuk perubahan tambak dan reklamasi; cek dengan citra.', G=Gt, M=k > 0)
    poly = poligon_kelas(k, Gt, k > 0, LP)
    if poly is not None:
        W.vek('kebencanaan', 'olahan_perubahan_garis_pantai_1984_2021', {'perubahan_garis_pantai': poly}, 'Poligon abrasi dan akresi 1984-2021', 'Poligon dari raster di atas.', ['jrc', 'osm'], 'Pekel dkk. (2016).', shp=D.shp)
    kg = _kegrid(k.astype('float32'), Gt, D.G, 'near'); kg = np.nan_to_num(kg).astype('uint8')
    daftar_kelas(D, 'Perubahan garis pantai', 'olahan_perubahan_garis_pantai_1984_2021', kg, LP)
    return kg

# ---------------- lahan dan pertanian ----------------
C_WC = {10: 0.005, 20: 0.1, 30: 0.05, 40: 0.2, 50: 0.01, 60: 0.9, 70: 0, 80: 0, 90: 0.01, 95: 0.001, 100: 0.01}
LTBE = [(1, 'Sangat ringan (< 15 t/ha/th)', '#1a9850'), (2, 'Ringan (15-60)', '#91cf60'), (3, 'Sedang (60-180)', '#fee08b'), (4, 'Berat (180-480)', '#fc8d59'), (5, 'Sangat berat (> 480)', '#d73027')]
# Kriteria kesesuaian (disederhanakan dari Djaenudin dkk. 2011). Tiap faktor: [S1, S2, S3] daftar rentang (bawah, atas); di luar S3 = N.
INF = 1e9
KS = {
 'padi_sawah': dict(nama='Padi sawah', suhu=[[(24, 29)], [(22, 24), (29, 32)], [(18, 22), (32, 35)]], lereng=[[(0, 3)], [(3, 8)], [(8, 15)]],
                    ph=[[(5.5, 7.0)], [(4.5, 5.5), (7.0, 8.0)], [(0, 4.5), (8.0, 14)]], liat=[[(25, 100)], [(15, 25)], [(5, 15)]]),
 'jagung': dict(nama='Jagung', suhu=[[(20, 26)], [(26, 30)], [(16, 20), (30, 32)]], lereng=[[(0, 8)], [(8, 15)], [(15, 25)]],
                ph=[[(5.8, 7.8)], [(5.5, 5.8), (7.8, 8.2)], [(0, 5.5), (8.2, 14)]], banjir=True),
 'kelapa_sawit': dict(nama='Kelapa sawit', suhu=[[(25, 28)], [(22, 25), (28, 32)], [(20, 22), (32, 35)]], ch=[[(1700, 2500)], [(1450, 1700), (2500, 3500)], [(1250, 1450), (3500, 5000)]],
                      bk=[[(0, 2)], [(2, 3)], [(3, 4)]], lereng=[[(0, 8)], [(8, 15)], [(15, 30)]], ph=[[(5.0, 6.5)], [(4.2, 5.0), (6.5, 7.0)], [(0, 4.2), (7.0, 14)]], banjir=True),
 'karet': dict(nama='Karet', suhu=[[(26, 30)], [(24, 26), (30, 34)], [(22, 24), (34, 36)]], ch=[[(2500, 3000)], [(2000, 2500), (3000, 3500)], [(1500, 2000), (3500, 4000)]],
               lereng=[[(0, 8)], [(8, 15)], [(15, 30)]], ph=[[(5.0, 6.0)], [(4.5, 5.0), (6.0, 6.5)], [(0, 4.5), (6.5, 14)]], banjir=True),
 'kopi_robusta': dict(nama='Kopi robusta', suhu=[[(22, 25)], [(25, 28), (19, 22)], [(28, 32), (18, 19)]], ch=[[(2000, 3000)], [(1750, 2000), (3000, 3500)], [(1500, 1750), (3500, 4000)]],
                      lereng=[[(0, 8)], [(8, 15)], [(15, 30)]], ph=[[(5.3, 6.0)], [(6.0, 6.5), (5.0, 5.3)], [(0, 5.0), (6.5, 14)]], banjir=True),
 'kakao': dict(nama='Kakao', suhu=[[(25, 28)], [(20, 25), (28, 32)], [(18, 20), (32, 35)]], ch=[[(1500, 2500)], [(1250, 1500), (2500, 3000)], [(1000, 1250), (3000, 4000)]],
               lereng=[[(0, 8)], [(8, 15)], [(15, 30)]], ph=[[(6.0, 7.0)], [(5.5, 6.0), (7.0, 7.6)], [(0, 5.5), (7.6, 14)]], banjir=True),
 'kelapa': dict(nama='Kelapa', suhu=[[(25, 28)], [(28, 32), (23, 25)], [(32, 35), (20, 23)]], ch=[[(2000, 3000)], [(1300, 2000), (3000, 4000)], [(1000, 1300), (4000, 5000)]],
                lereng=[[(0, 8)], [(8, 15)], [(15, 30)]], ph=[[(5.2, 7.5)], [(4.8, 5.2), (7.5, 8.0)], [(0, 4.8), (8.0, 14)]], banjir=True),
 'ubi_kayu': dict(nama='Ubi kayu (singkong)', suhu=[[(22, 28)], [(28, 30), (18, 22)], [(30, 35), (16, 18)]], ch=[[(1000, 2000)], [(600, 1000), (2000, 3000)], [(500, 600), (3000, 5000)]],
                  lereng=[[(0, 8)], [(8, 15)], [(15, 25)]], ph=[[(5.2, 7.0)], [(4.8, 5.2), (7.0, 7.6)], [(0, 4.8), (7.6, 14)]], banjir=True),
 'tebu': dict(nama='Tebu', suhu=[[(24, 30)], [(30, 32), (22, 24)], [(32, 34), (20, 22)]], ch=[[(1500, 2500)], [(1000, 1500), (2500, 3500)], [(800, 1000), (3500, 4500)]],
              bk=[[(3, 6)], [(2, 3), (6, 7)], [(1, 2), (7, 8)]], lereng=[[(0, 8)], [(8, 15)], [(15, 25)]], ph=[[(5.5, 7.5)], [(5.0, 5.5), (7.5, 8.0)], [(0, 5.0), (8.0, 14)]], banjir=True),
}
LKS = [(1, 'S1 sangat sesuai', '#1a9850'), (2, 'S2 cukup sesuai', '#91cf60'), (3, 'S3 sesuai marginal', '#fee08b'), (4, 'N tidak sesuai', '#d73027')]
def kelas_faktor(v, krit):
    k = np.full(v.shape, 4, 'uint8')
    for i in (2, 1, 0):
        hit = np.zeros(v.shape, bool)
        for lo, hi in krit[i]: hit |= (v >= lo) & (v <= hi)
        k[hit] = i + 1
    return k
def produk_lahan(D, h, W, ik):
    G, M = D.G, D.M; res = f'{D.res_m} m'; out = {}
    R = ik.get('R'); soil = D.tanah
    # USLE
    if R is not None and all(k in soil for k in ['pasir', 'debu', 'liat', 'karbon_organik']) and D.wc is not None:
        SAN, SIL, CLA, Cc = soil['pasir'], soil['debu'], soil['liat'], soil['karbon_organik']; SN1 = 1 - SAN / 100
        K = (0.2 + 0.3 * np.exp(-0.256 * SAN * (1 - SIL / 100))) * (SIL / np.maximum(CLA + SIL, 1e-3)) ** 0.3 * \
            (1 - 0.25 * Cc / (Cc + np.exp(3.72 - 2.95 * Cc))) * (1 - 0.7 * SN1 / (SN1 + np.exp(-5.51 + 22.9 * SN1))) * 0.1317
        sb = np.sin(np.radians(D.lereng_deg)); As = np.minimum(h.sca, 300) if h is not None else np.full(G.shape, 30.0)
        LS = ((As / 22.13) ** 0.4 * (sb / 0.0896) ** 1.3).astype('float32')
        C = skor_wc(D.wc, C_WC, 0.1)
        A = (R * K * LS * C * 1.0).astype('float32')
        tbe = (np.digitize(A, [15, 60, 180, 480]) + 1).astype('uint8'); tbe[D.wc == 80] = 0
        W.tif('lahan_pertanian', 'olahan_erosi_usle', [A, LS], 'float32', -9999, 'Pendugaan erosi USLE (ton/ha/tahun) dan faktornya',
              f'A = R x K x LS x C x P. R (MJ mm/ha/jam/tahun) = Roose (1975), 0,5 x curah hujan tahunan (mm) dikali 17,02 untuk satuan SI. K = Williams (1995) dari pasir, debu, liat, C-organik SoilGrids 0-30 cm. LS = Moore dan Burch (1986) dari akumulasi aliran (panjang lereng maks 300 m) dan lereng DEM {res}. C dari tutupan WorldCover (pohon 0,005; semak 0,1; rumput 0,05; pertanian 0,2; terbangun 0,01; terbuka 0,9; lahan basah 0,01; mangrove 0,001). P = 1 (tindakan konservasi tidak diketahui). Band 1 A (ton/ha/tahun), band 2 LS.',
              ['cop', 'chirps', 'soil', 'wc'], 'Wischmeier, W. H. dan Smith, D. D. 1978. Predicting rainfall erosion losses. USDA Agriculture Handbook 537; Roose, E. J. 1975. Erosion et ruissellement en Afrique de l\'Ouest. ORSTOM; Williams, J. R. 1995. The EPIC model. Dalam Computer Models of Watershed Hydrology; Moore, I. D. dan Burch, G. J. 1986. Soil Science Society of America Journal 50: 1294-1298; Arsyad, S. 2010. Konservasi Tanah dan Air. IPB Press.',
              catatan='Nilai erosi model berskala kasar; P dianggap 1 dan C pertanian dirata-rata, sehingga sawah berteras bisa tampak lebih tererosi dari kenyataan.', desc=['A_ton_ha_th', 'LS'], presisi=1)
        W.tif('lahan_pertanian', 'olahan_tingkat_bahaya_erosi', tbe, 'uint8', 0, 'Kelas bahaya erosi (dari USLE)', 'Erosi USLE dikelaskan: < 15, 15-60, 60-180, 180-480, > 480 ton/ha/tahun. Solum tanah dianggap dalam (> 90 cm) karena data kedalaman solum tidak tersedia.',
              ['cop', 'chirps', 'soil', 'wc'], 'Kelas erosi mengikuti Departemen Kehutanan (1998) dan Arsyad (2010).', LTBE)
        daftar_kelas(D, 'Tingkat bahaya erosi', 'olahan_tingkat_bahaya_erosi', tbe, LTBE, True)
        out['erosi'] = A; out['tbe'] = tbe
    else: D.prod.lewati('Erosi USLE', 'butuh CHIRPS dan SoilGrids fase 2')
    # kemampuan lahan (Arsyad 2010, disederhanakan)
    sl = D.lereng_pct; kl = np.select([sl <= 3, sl <= 8, sl <= 15, sl <= 30, sl <= 45, sl <= 65], [1, 2, 3, 4, 6, 7], 8).astype('uint8')
    fak = [kl]
    if 'tbe' in out: fak.append(np.select([out['tbe'] <= 1, out['tbe'] == 2, out['tbe'] == 3, out['tbe'] == 4], [1, 3, 4, 6], 7).astype('uint8'))
    gen = np.ones(G.shape, 'uint8')
    if D.fl10 is not None: gen[D.fl10 > 0] = 3
    if h is not None: gen[(h.hand < 1) & ((D.wc == 90) if D.wc is not None else False)] = 5
    fak.append(gen)
    if 'pasir' in soil: fak.append(np.where(soil['pasir'] > 70, 5, 1).astype('uint8'))
    km = np.maximum.reduce(fak); km[(D.wc == 80) if D.wc is not None else np.zeros(G.shape, bool)] = 0
    rom = ['I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII']; wk = ['#006837', '#1a9850', '#66bd63', '#a6d96a', '#d9ef8b', '#fee08b', '#fc8d59', '#d73027']
    LKM = [(i + 1, f'Kelas {rom[i]}', wk[i]) for i in range(8)]
    W.tif('lahan_pertanian', 'olahan_kemampuan_lahan', km, 'uint8', 0, 'Kelas kemampuan lahan I-VIII (disederhanakan)',
          'Faktor pembatas terberat menentukan kelas (Arsyad 2010): lereng (0-3 I, 3-8 II, 8-15 III, 15-30 IV, 30-45 VI, 45-65 VII, > 65% VIII), bahaya erosi USLE (ringan III, sedang IV, berat VI, sangat berat VII), genangan (bahaya banjir JRC 10 tahun III, rawa dengan HAND < 1 m V), tekstur sangat kasar (pasir > 70%) V.',
          ['cop', 'chirps', 'soil', 'wc', 'glofas'], 'Arsyad, S. 2010. Konservasi Tanah dan Air. Edisi Kedua. IPB Press; Klingebiel, A. A. dan Montgomery, P. H. 1961. Land-capability classification. USDA Agriculture Handbook 210.', LKM,
          'Belum memakai kedalaman efektif, drainase, batuan, dan salinitas (tidak ada data terbuka nasional).')
    daftar_kelas(D, 'Kemampuan lahan', 'olahan_kemampuan_lahan', km, LKM)
    # lahan kritis (Perdirjen BPDAS PS P.4/V-SET/2013, disederhanakan)
    if D.tc is not None:
        tc_now = D.tc.copy()
        if D.loss is not None: tc_now[D.loss > 0] = 0
        s_tajuk = skor(tc_now, [20, 40, 60, 80], [1, 2, 3, 4, 5]) * 50
        s_lereng = skor(D.lereng_pct, [8, 15, 25, 40], [5, 4, 3, 2, 1]) * 20
        s_erosi = (skor(out['tbe'].astype('float32'), [1.5, 2.5, 3.5, 4.5], [5, 4, 3, 2, 1]) * 20) if 'tbe' in out else 60
        s_tutup = np.where(np.isin(D.wc, [60]) if D.wc is not None else False, 1, 5) * 10
        T = s_tajuk + s_lereng + s_erosi + s_tutup
        lk = (np.digitize(T, [181, 271, 361, 451]) + 1).astype('uint8')
        if D.wc is not None: lk[np.isin(D.wc, [50, 80])] = 6
        LLK = [(1, 'Sangat kritis', '#a50026'), (2, 'Kritis', '#f46d43'), (3, 'Agak kritis', '#fee08b'), (4, 'Potensial kritis', '#a6d96a'), (5, 'Tidak kritis', '#1a9850'), (6, 'Bukan objek (terbangun atau air)', '#bdbdbd')]
        W.tif('lahan_pertanian', 'olahan_lahan_kritis', lk, 'uint8', 0, 'Tingkat kekritisan lahan (indikatif)',
              'Skor x bobot: penutupan tajuk 2024 (Hansen 2000 dikurangi hutan hilang; bobot 50), lereng (20), bahaya erosi USLE (20), lahan terbuka WorldCover (10). Total 100-500: <= 180 sangat kritis, 181-270 kritis, 271-360 agak kritis, 361-450 potensial kritis, > 450 tidak kritis.',
              ['hansen', 'cop', 'chirps', 'soil', 'wc'], 'Peraturan Dirjen BPDAS PS No. P.4/V-SET/2013 tentang Petunjuk Teknis Penyusunan Data Spasial Lahan Kritis (kriteria kawasan hutan lindung), disesuaikan.', LLK,
              'Belum memakai fungsi kawasan, produktivitas, dan manajemen lahan. Bukan data lahan kritis resmi KLHK.')
        daftar_kelas(D, 'Lahan kritis', 'olahan_lahan_kritis', lk, LLK)
    # kesesuaian lahan
    ch = ik.get('ch', D.ch); bk = ik.get('bk_sf'); suhu = 26.3 - 0.6 * D.Zf / 100
    if ch is None or 'ph_h2o' not in soil: D.prod.lewati('Kesesuaian lahan', 'butuh CHIRPS dan SoilGrids fase 2'); return out
    arrs, desc = [], []
    for kode, kr in KS.items():
        f = [kelas_faktor(suhu, kr['suhu']), kelas_faktor(D.lereng_pct, kr['lereng']), kelas_faktor(soil['ph_h2o'], kr['ph'])]
        if 'ch' in kr: f.append(kelas_faktor(ch, kr['ch']))
        if 'bk' in kr and bk is not None: f.append(kelas_faktor(bk, kr['bk']))
        if 'liat' in kr and 'liat' in soil: f.append(kelas_faktor(soil['liat'], kr['liat']))
        if kr.get('banjir') and D.fl10 is not None: f.append(np.where(D.fl10 > 0, 3, 1).astype('uint8'))
        k = np.maximum.reduce(f)
        if D.wc is not None: k[np.isin(D.wc, [50, 80])] = 0
        W.tif('lahan_pertanian', f'olahan_kesesuaian_lahan_{kode}', k, 'uint8', 0, f'Kesesuaian lahan {kr["nama"]} (aktual, disederhanakan)',
              f'Metode faktor pembatas (FAO 1976): kelas akhir = kelas terburuk dari suhu (Braak: 26,3 - 0,6 x ketinggian/100 m), lereng, pH tanah 0-30 cm' + (', curah hujan tahunan' if 'ch' in kr else '') + (', bulan kering' if 'bk' in kr else '') + (', kadar liat' if 'liat' in kr else '') + (', bahaya banjir JRC 10 tahun (S3)' if kr.get('banjir') else '') + '. Ambang tiap kelas tertulis di file kriteria_kesesuaian_lahan.csv. Terbangun dan air tidak dinilai.',
              ['cop', 'chirps', 'soil', 'wc'] + (['glofas'] if kr.get('banjir') else []), 'FAO. 1976. A Framework for Land Evaluation. FAO Soils Bulletin 32; Djaenudin, D., Marwan, H., Subagjo, H. dan Hidayat, A. 2011. Petunjuk Teknis Evaluasi Lahan untuk Komoditas Pertanian. Balai Besar Litbang Sumberdaya Lahan Pertanian, Bogor.', LKS,
              'Disederhanakan: drainase, kedalaman efektif, KTK, kejenuhan basa, salinitas, dan bahaya erosi belum dinilai. Ambang disarikan dari Djaenudin dkk. (2011); cek dokumen aslinya untuk kajian resmi.')
        daftar_kelas(D, f'Kesesuaian lahan {kr["nama"]}', f'olahan_kesesuaian_lahan_{kode}', k, LKS)
    rows = []
    for kode, kr in KS.items():
        for fk in ['suhu', 'ch', 'bk', 'lereng', 'ph', 'liat']:
            if fk in kr:
                for i, kl_ in enumerate(['S1', 'S2', 'S3']): rows.append(dict(komoditas=kr['nama'], faktor={'suhu': 'suhu (C)', 'ch': 'curah hujan (mm/th)', 'bk': 'bulan kering (< 60 mm)', 'lereng': 'lereng (%)', 'ph': 'pH H2O', 'liat': 'liat (%)'}[fk], kelas=kl_, rentang='; '.join(f'{a}-{b}' for a, b in kr[fk][i])))
        if kr.get('banjir'): rows.append(dict(komoditas=kr['nama'], faktor='bahaya banjir JRC 10 tahun', kelas='S3', rentang='ada genangan'))
    W.csv('lahan_pertanian', 'kriteria_kesesuaian_lahan', pd.DataFrame(rows), 'Kriteria kesesuaian lahan yang dipakai', 'Ambang tiap faktor per komoditas. Di luar rentang S3 = N.', ['soil'], 'Djaenudin dkk. (2011).')
    return out

# ---------------- hutan dan lingkungan ----------------
def produk_hutan(D, W):
    G, M = D.G, D.M
    if D.tc is None or D.loss is None: D.prod.lewati('Deforestasi', 'data Hansen fase 1 tidak ada'); return
    h0 = D.tc >= 30; L = D.loss
    k = np.zeros(G.shape, 'uint8'); k[~h0] = 7; k[h0 & (L == 0)] = 1
    for i, (a, b) in enumerate([(1, 5), (6, 10), (11, 15), (16, 20), (21, 24)]): k[h0 & (L >= a) & (L <= b)] = i + 2
    LD = [(1, 'Hutan tetap s.d. 2024', '#00441b'), (2, 'Hilang 2001-2005', '#fee391'), (3, 'Hilang 2006-2010', '#fec44f'), (4, 'Hilang 2011-2015', '#fe9929'),
          (5, 'Hilang 2016-2020', '#ec7014'), (6, 'Hilang 2021-2024', '#cc4c02'), (7, 'Bukan hutan tahun 2000', '#f0f0f0')]
    W.tif('hutan_lingkungan', 'olahan_deforestasi_per_periode', k, 'uint8', 0, 'Kehilangan tutupan hutan per periode 2001-2024',
          'Hutan tahun 2000 = tutupan pohon >= 30% (Hansen). Piksel hilang dikelompokkan per lima tahun menurut tahun hilangnya.', ['hansen'],
          'Hansen dkk. (2013); ambang 30% mengikuti praktik Global Forest Watch.', LD, 'Hansen memetakan tutupan pohon (termasuk kebun), bukan hutan menurut definisi KLHK.')
    daftar_kelas(D, 'Deforestasi per periode', 'olahan_deforestasi_per_periode', k, LD)
    th = [dict(tahun=2000 + y, hutan_hilang_ha=round(float(((L == y) & h0 & M).sum() * G.ha), 2)) for y in range(1, 25)]
    df = pd.DataFrame(th); df['hutan_tersisa_ha'] = round(float((h0 & M).sum() * G.ha), 2) - df.hutan_hilang_ha.cumsum()
    W.csv('hutan_lingkungan', 'statistik_hutan_hilang_per_tahun', df, 'Luas hutan hilang per tahun 2001-2024', 'Jumlah piksel hilang per tahun x luas piksel.', ['hansen'], 'Hansen dkk. (2013).')
    # fragmentasi (pola MSPA sederhana)
    f = h0 & (L == 0) & M; e = max(1, int(round(100 / D.res_m)))
    inti = ndi.binary_erosion(f, structure=np.ones((3, 3)), iterations=e)
    luar = ndi.binary_fill_holes(f)
    lab, n = ndi.label(f, structure=np.ones((3, 3)))
    punya_inti = np.zeros(n + 1, bool); punya_inti[np.unique(lab[inti])] = True
    fr = np.zeros(G.shape, 'uint8'); fr[f] = 3
    lub = luar & ~f; dekat_lub = ndi.binary_dilation(lub, structure=np.ones((3, 3)), iterations=e) & f & ~inti
    fr[dekat_lub] = 2; fr[inti] = 1; fr[f & ~punya_inti[lab]] = 4
    LF = [(1, 'Inti (> 100 m dari tepi)', '#00441b'), (2, 'Perforasi (tepi lubang di dalam hutan)', '#41ab5d'), (3, 'Tepi luar', '#a1d99b'), (4, 'Petak kecil tanpa inti', '#fdae61')]
    W.tif('hutan_lingkungan', 'olahan_fragmentasi_hutan', fr, 'uint8', 0, 'Fragmentasi hutan 2024',
          f'Hutan 2024 (Hansen 2000 >= 30% dan tidak hilang) dibagi: inti (lebih dari 100 m dari tepi), perforasi (tepi di sekitar lubang di dalam hutan), tepi luar, dan petak kecil tanpa inti. Lebar tepi {e} sel.',
          ['hansen'], 'Vogt, P. dkk. 2007. Mapping spatial patterns with morphological image processing. Landscape Ecology 22: 171-177; Riitters, K. dkk. 2000. Global-scale patterns of forest fragmentation. Conservation Ecology 4(2): 3.', LF)
    daftar_kelas(D, 'Fragmentasi hutan', 'olahan_fragmentasi_hutan', fr, LF)
    # mangrove 1996 vs 2020
    if D.mg20 is not None and D.mg96 is not None and (len(D.mg20) or len(D.mg96)):
        a = rasterkan(D.mg96.geometry.values, G, False).astype(bool); b = rasterkan(D.mg20.geometry.values, G, False).astype(bool)
        mk = np.zeros(G.shape, 'uint8'); mk[a & b] = 1; mk[a & ~b] = 2; mk[~a & b] = 3
        if mk[M].any():
            LMg = [(1, 'Mangrove tetap 1996-2020', '#006837'), (2, 'Mangrove hilang', '#d73027'), (3, 'Mangrove bertambah', '#4575b4')]
            W.tif('hutan_lingkungan', 'olahan_perubahan_mangrove_1996_2020', mk, 'uint8', 0, 'Perubahan mangrove 1996-2020', 'Sebaran GMW v3.0 tahun 1996 dibandingkan 2020 pada grid analisis.', ['gmw'], 'Bunting dkk. (2022).', LMg)
            daftar_kelas(D, 'Perubahan mangrove', 'olahan_perubahan_mangrove_1996_2020', mk, LMg)
    else: D.prod.lewati('Perubahan mangrove', 'tidak ada mangrove atau data GMW 1996 belum ada')

# ---------------- penduduk, permukiman, pusat kegiatan ----------------
def titik_xy(g):
    c = shapely.get_coordinates(g.geometry.representative_point().values); return c[:, 0], c[:, 1]
def simpul_jalan(jalan):
    lines = jalan.explode(index_parts=False).geometry.values
    a = shapely.get_point(lines, 0); b = shapely.get_point(lines, -1)
    xy = np.round(np.r_[shapely.get_coordinates(a), shapely.get_coordinates(b)], 6)
    u, n = np.unique(xy, axis=0, return_counts=True)
    return u, n, len(lines)
def produk_permukiman(D, W):
    G, M = D.G, D.M; m = max(1, int(round(0.009 / G.res))); K = G.turun(m); res_k = round(K.res * 111.32, 2)
    luas = blok(M.astype('float64'), m) * G.m2 / 1e6
    ok = luas > 0; cols = {}
    cols['luas_dalam_wilayah_km2'] = luas
    if D.pop is not None:
        p = blok(D.pop.astype('float64'), m); cols['penduduk'] = p; cols['kepadatan_jiwa_km2'] = p / np.maximum(luas, 1e-9)
    if D.bld_n is not None:
        b = blok(D.bld_n.astype('float64'), m); bl = blok(D.bld_luas.astype('float64'), m)
        cols['bangunan'] = b; cols['kepadatan_bangunan_km2'] = b / np.maximum(luas, 1e-9); cols['tutupan_bangunan_persen'] = bl / np.maximum(luas * 1e6, 1e-9) * 100
    if D.wc is not None:
        cols['terbangun_wc_persen'] = blok(((D.wc == 50) & M).astype('float64'), m) / np.maximum(blok(M.astype('float64'), m), 1) * 100
        cols['hijau_persen'] = blok((np.isin(D.wc, [10, 20, 30, 90, 95]) & M).astype('float64'), m) / np.maximum(blok(M.astype('float64'), m), 1) * 100
    if D.jalan is not None and len(D.jalan):
        j = panjang_per_sel(K, D.jalan.geometry.values); cols['jalan_km'] = j; cols['kepadatan_jalan_km_km2'] = j / np.maximum(luas, 1e-9)
        u, n, ne = simpul_jalan(D.jalan); sp = u[n >= 3]; buntu = u[n == 1]
        cols['simpang_jalan'] = jumlah_titik(K, sp[:, 0], sp[:, 1]); cols['kepadatan_simpang_km2'] = cols['simpang_jalan'] / np.maximum(luas, 1e-9)
        cols['ujung_buntu'] = jumlah_titik(K, buntu[:, 0], buntu[:, 1])
        v = len(u); e = ne
        D.konektivitas = dict(jumlah_ruas=e, jumlah_simpul=v, simpang_3_atau_lebih=int((n >= 3).sum()), ujung_buntu=int((n == 1).sum()),
                              indeks_beta=round(e / max(v, 1), 3), indeks_gamma=round(e / max(3 * (v - 2), 1), 3), indeks_alpha=round((e - v + 1) / max(2 * v - 5, 1), 4),
                              kepadatan_simpang_per_km2=round(int((n >= 3).sum()) / max(D.luas_ha / 100, 1e-9), 3))
    if D.poi is not None and len(D.poi):
        x, y = titik_xy(D.poi); pc = jumlah_titik(K, x, y); cols['poi'] = pc; cols['kepadatan_poi_km2'] = pc / np.maximum(luas, 1e-9)
        # Getis-Ord Gi* (tetangga 3x3 termasuk sel sendiri) atas jumlah POI
        xs = np.where(ok, pc, 0); n = ok.sum(); xb = xs[ok].mean(); s = math.sqrt(max((xs[ok] ** 2).mean() - xb ** 2, 1e-12))
        sw = ndi.convolve(xs, np.ones((3, 3)), mode='constant'); w = ndi.convolve(ok.astype('float64'), np.ones((3, 3)), mode='constant')
        gi = (sw - xb * w) / (s * np.sqrt(np.maximum((n * w - w ** 2) / max(n - 1, 1), 1e-12)))
        cols['gi_star_poi'] = gi
        cols['hotspot_poi'] = np.select([gi >= 2.58, gi >= 1.96, gi >= 1.65, gi <= -2.58, gi <= -1.96, gi <= -1.65], [3, 2, 1, -3, -2, -1], 0)
    rr, cc = np.nonzero(ok); x0 = K.tr.c + K.tr.a * cc; y0 = K.tr.f + K.tr.e * rr
    geom = shapely.box(x0, y0 + K.tr.e, x0 + K.tr.a, y0)
    df = pd.DataFrame({k: v[ok] for k, v in cols.items()})
    for c in df.columns:
        if df[c].dtype.kind == 'f': df[c] = df[c].round(3)
    if 'hotspot_poi' in df:
        df['kelas_hotspot_poi'] = df.hotspot_poi.map({3: 'hotspot 99%', 2: 'hotspot 95%', 1: 'hotspot 90%', 0: 'tidak signifikan', -1: 'coldspot 90%', -2: 'coldspot 95%', -3: 'coldspot 99%'})
    gg = gpd.GeoDataFrame(df, geometry=geom, crs=4326); gg.insert(0, 'id_grid', [f'{a}_{b}' for a, b in zip(rr, cc)])
    D.grid1km = gg
    W.vek('penduduk_permukiman', 'olahan_grid_statistik_1km', {'grid_1km': gg}, f'Grid statistik sekitar 1 km ({res_k} km): penduduk, bangunan, jalan, simpang, POI, terbangun, hijau',
          'Tiap sel: jumlah penduduk (' + ('Meta HRSL 30 m' if D.pop_src == 'hrsl' else 'WorldPop 100 m') + ', titik pusat piksel dijumlahkan), jumlah dan luas bangunan (titik tengah bangunan), panjang jalan (garis dipecah per 20 m), simpang (titik temu >= 3 ruas), ujung buntu, POI, persen terbangun dan hijau (WorldCover), kepadatan per km2 dihitung dari luas sel di dalam wilayah. Hotspot POI = Getis-Ord Gi* dengan tetangga 3x3.',
          ['osm', 'poi', 'wc', D.pop_src or 'hrsl'], 'Getis, A. dan Ord, J. K. 1992. The analysis of spatial association by use of distance statistics. Geographical Analysis 24: 189-206.',
          'Penduduk adalah model, bukan sensus BPS. Bangunan dan jalan sebaik kelengkapan Overture/OSM di daerah itu.', shp=D.shp)
    # raster kepadatan penduduk dan POI (kernel)
    if D.pop is not None:
        W.tif('penduduk_permukiman', 'olahan_kepadatan_penduduk_grid', (cols['kepadatan_jiwa_km2']).astype('float32'), 'float32', -9999, 'Kepadatan penduduk (jiwa/km2) per grid sekitar 1 km',
              'Jumlah penduduk per sel dibagi luas sel di dalam wilayah.', [D.pop_src], '', G=K, M=ok)
    if D.poi is not None and len(D.poi):
        Ga = G.dengan_res(max(G.res, 0.0009)); x, y = titik_xy(D.poi); pc = jumlah_titik(Ga, x, y)
        sig = 500 / (Ga.res * 111320); kd = ndi.gaussian_filter(pc, sig) / (Ga.m2 / 1e6)
        Ma = _kegrid(M.astype('float32'), G, Ga, 'near') > 0.5
        W.tif('pusat_kegiatan', 'olahan_kepadatan_poi_kernel', kd.astype('float32'), 'float32', -9999, 'Kepadatan POI (titik/km2, kernel Gaussian 500 m)',
              'Jumlah POI Overture per sel ~100 m dihaluskan dengan kernel Gaussian sigma 500 m, dibagi luas sel.', ['poi'], 'Silverman, B. W. 1986. Density Estimation for Statistics and Data Analysis. Chapman and Hall.', G=Ga, M=Ma, presisi=2)
        hs = gg[gg.get('hotspot_poi', 0) != 0][['id_grid', 'poi', 'gi_star_poi', 'kelas_hotspot_poi', 'geometry']] if 'hotspot_poi' in gg else None
        if hs is not None and len(hs):
            W.vek('pusat_kegiatan', 'olahan_hotspot_poi', {'hotspot_poi': hs}, 'Hotspot dan coldspot POI (Getis-Ord Gi*)', 'Sel grid 1 km dengan Gi* signifikan (90/95/99%).', ['poi'], 'Getis dan Ord (1992).', shp=D.shp)
    # area terbangun dan klaster permukiman
    if D.wc is not None or D.bld_n is not None:
        bt = np.zeros(G.shape, bool)
        if D.wc is not None: bt |= D.wc == 50
        if D.bld_luas is not None: bt |= D.bld_luas / G.m2 > 0.15
        bt &= M; kb = bt.astype('uint8')
        LT_ = [(1, 'Area terbangun', '#e31a1c')]
        W.tif('penduduk_permukiman', 'olahan_area_terbangun', kb, 'uint8', 0, 'Sebaran area terbangun', 'Sel terbangun = kelas terbangun WorldCover 2021 atau tutupan jejak bangunan > 15% sel.', ['wc', 'osm'], '', LT_)
        daftar_kelas(D, 'Area terbangun', 'olahan_area_terbangun', kb, LT_)
        pb = poligon_kelas(kb, G, bt, LT_, minpx=3)
        if pb is not None: W.vek('penduduk_permukiman', 'olahan_area_terbangun', {'area_terbangun': pb}, 'Poligon area terbangun', 'Poligon dari raster area terbangun (petak < 3 sel dibuang).', ['wc', 'osm'], shp=D.shp)
    if D.bld_n is not None and D.bld_n.sum() > 0:
        e = max(1, int(round(50 / D.res_m)))
        ada = ndi.binary_dilation(D.bld_n > 0, structure=np.ones((3, 3)), iterations=e) & M
        lab, n = ndi.label(ada, structure=np.ones((3, 3)))
        jml = np.bincount(lab.ravel(), weights=D.bld_n.ravel(), minlength=n + 1)
        keep = jml >= 10; keep[0] = False
        lab2 = np.where(keep[lab], lab, 0)
        g = poligon_label(lab2, G, lab2 > 0)
        if g is not None:
            pen = np.bincount(lab.ravel(), weights=(D.pop if D.pop is not None else np.zeros(G.shape)).ravel(), minlength=n + 1)
            g['jumlah_bangunan'] = jml[g.label.values].astype(int); g['penduduk'] = pen[g.label.values].round(0)
            g['luas_ha'] = (g.to_crs(6933).area / 1e4).round(2)
            g['kelas'] = pd.cut(g.jumlah_bangunan, [0, 50, 200, 1000, 5000, 1e12], labels=['permukiman kecil (10-49 bangunan)', 'dusun/kampung (50-199)', 'permukiman desa besar (200-999)', 'kota kecil/perkotaan (1.000-4.999)', 'kawasan perkotaan besar (>= 5.000)']).astype(str)
            g['klaster_id'] = range(1, len(g) + 1)
            W.vek('penduduk_permukiman', 'olahan_klaster_permukiman', {'klaster_permukiman': g[['klaster_id', 'kelas', 'jumlah_bangunan', 'penduduk', 'luas_ha', 'geometry']]},
                  'Klaster permukiman dari jejak bangunan', f'Sel berisi bangunan diperlebar {e * D.res_m} m lalu sel yang bersambung digabung jadi satu klaster; klaster < 10 bangunan dibuang. Kelas dari jumlah bangunan (ambang Rupabumi).',
                  ['osm', D.pop_src or 'hrsl'], 'Pendekatan pengelompokan jarak (mirip DBSCAN): Ester, M. dkk. 1996. KDD-96 Proceedings: 226-231.', shp=D.shp)

# ---------------- aksesibilitas ----------------
SPEED_MOTOR = {'living_street': 15, 'track': 15, 'service': 20, 'path': 10, 'footway': 10, 'cycleway': 10, 'pedestrian': 10, 'steps': 5, 'bridleway': 10, 'unknown': 20,
               'residential': 25, 'unclassified': 30, 'tertiary': 35, 'secondary': 40, 'primary': 45, 'trunk': 50}
TARGET = [('faskes', 'fasilitas kesehatan (RS, puskesmas, klinik, bidan)'), ('sekolah', 'sekolah dan kampus'), ('pasar', 'pasar dan swalayan'), ('bandara', 'bandara'),
          ('pelabuhan', 'pelabuhan dan dermaga penyeberangan'), ('spbu', 'SPBU'), ('kantor_pemerintahan', 'kantor pemerintahan dan layanan publik')]
def target_akses(D):
    b = D.poly.bounds; bb = [b[0] - 0.3, b[1] - 0.3, b[2] + 0.3, b[3] + 0.3]; T = {}
    src = P(CFG['CACHE'], 'ov_places.parquet')
    if os.path.exists(src):
        p = r.baca(src, bb, ['id', 'basic_category', 'taxonomy', 'operating_status', 'geometry', 'bbox'])
        p = p[p.operating_status.isna() | (p.operating_status != 'permanently_closed')]
        p['kelompok'] = p.taxonomy.map(r.kelompok); p['kategori'] = p.basic_category.fillna('')
        p['alt'] = p.taxonomy.map(lambda t: ' '.join(t['hierarchy']) if t is not None and t['hierarchy'] is not None else '')
    elif D.poi is not None: p = D.poi.assign(alt=D.poi.kategori_alt.fillna(''), kategori=D.poi.kategori.fillna(''))
    else: return T
    tx = (p.kategori + ' ' + p.alt).str.lower()
    T['faskes'] = p[(p.kelompok == 'kesehatan') & ~tx.str.contains('pharmac|drug|apotek|optic|veterin')]
    T['sekolah'] = p[p.kelompok == 'pendidikan']
    T['pasar'] = p[tx.str.contains(r'(?:^|[ _])(?:market|marketplace|farmers_market|supermarket|traditional_market)(?:$|[ _])')]
    T['bandara'] = p[tx.str.contains('airport') & ~tx.str.contains('shuttle|parking|lounge|hotel')]
    T['pelabuhan'] = p[tx.str.contains(r'(?:^|[ _])(?:seaport|harbor|harbour|ferry|ferry_service|ferry_terminal|port|pier|marina)(?:$|[ _])') & ~tx.str.contains('airport|sport')]
    T['spbu'] = p[tx.str.contains('gas_station|fuel')]
    T['kantor_pemerintahan'] = p[(p.kelompok == 'pemerintahan_layanan_publik') & tx.str.contains('government|town_hall|city_hall|public_service|community_and_government')]
    src = P(CFG['CACHE'], 'ov_infra.parquet')
    if os.path.exists(src):
        i = r.baca(src, bb, ['id', 'subtype', 'class', 'geometry', 'bbox'])
        T['bandara'] = pd.concat([T['bandara'][['geometry']], i[i['class'].isin(['airport', 'international_airport', 'regional_airport', 'aerodrome', 'airstrip'])][['geometry']]])
        T['pelabuhan'] = pd.concat([T['pelabuhan'][['geometry']], i[i['class'].isin(['ferry_terminal', 'pier', 'port', 'harbour', 'harbor'])][['geometry']]])
    return {k: gpd.GeoDataFrame(v[['geometry']], geometry='geometry', crs=4326) for k, v in T.items() if len(v)}
def produk_akses(D, W):
    from skimage.graph import MCP_Geometric
    G, M = D.G, D.M
    Ga = G.dengan_res(max(G.res, 0.0009)); Ma = _kegrid(M.astype('float32'), G, Ga, 'near') > 0.5
    if Ma.sum() < 4: return
    T = target_akses(D)
    if not T: D.prod.lewati('Aksesibilitas', 'tidak ada data POI'); return
    wc = _kegrid(D.wc.astype('float32'), G, Ga, 'near') if D.wc is not None else np.zeros(Ga.shape)
    sm = np.full(Ga.shape, 4.0, 'float32'); sw = np.full(Ga.shape, 3.0, 'float32')     # di luar jalan: jalan kaki 4 / 3 km/jam
    sm[wc == 80] = np.nan; sw[wc == 80] = np.nan
    if D.jalan is not None and len(D.jalan):
        for kls, v in sorted(SPEED_MOTOR.items(), key=lambda t: t[1]):
            g = D.jalan[D.jalan.kelas_osm == kls]
            if not len(g): continue
            rm = rasterkan(g.geometry.values, Ga).astype(bool); sm[rm] = v; sw[rm] = 4.5
    pop = jumlah_titik(Ga, *G.xy(*np.nonzero(D.pop > 0)), D.pop[D.pop > 0]) if D.pop is not None else None
    def waktu(speed, seeds):
        cost = np.where(np.isfinite(speed), 60.0 / (speed * 1000.0), 1e6)   # menit per meter
        mcp = MCP_Geometric(cost, sampling=(Ga.dy, Ga.dx), fully_connected=True)
        c, _ = mcp.find_costs(seeds); return c.astype('float32')
    jarak_b, wm_b, wj_b, desc, rows, iso = [], [], [], [], [], {}
    for k, label in TARGET:
        if k not in T: D.prod.lewati(f'Aksesibilitas {label}', 'tidak ada titiknya dalam 30 km'); continue
        x, y = titik_xy(T[k]); m_ = rasterkan([shapely.Point(a, b) for a, b in zip(x, y)], Ga).astype(bool)
        jarak_b.append(jarak_vektor(T[k].geometry.representative_point().values, type('d', (), {'G': Ga})(), 0.3) / 1000)
        rr, cc = np.nonzero(m_)
        if len(rr) == 0:
            wm_b.append(np.full(Ga.shape, np.nan, 'float32')); wj_b.append(np.full(Ga.shape, np.nan, 'float32')); desc.append(k); continue
        seeds = list(zip(rr.tolist(), cc.tolist()))
        tm = waktu(sm, seeds); tj = waktu(sw, seeds); tm[tm > 5e4] = np.nan; tj[tj > 5e4] = np.nan
        wm_b.append(tm); wj_b.append(tj); desc.append(k)
        if pop is not None:
            tot = pop[Ma].sum()
            for mode, t_ in [('motor', tm), ('jalan kaki', tj)]:
                for th in [15, 30, 60]:
                    rows.append(dict(fasilitas=label, moda=mode, batas_menit=th, penduduk_terjangkau=round(float(pop[Ma & (t_ <= th)].sum())), persen=round(float(pop[Ma & (t_ <= th)].sum() / max(tot, 1e-9) * 100), 2)))
        if k in ('faskes', 'sekolah'):
            for mode, t_ in [('motor', tm), ('jalan_kaki', tj)]:
                for th in [15, 30]:
                    mm = (t_ <= th) & Ma
                    if mm.any():
                        sh = [shapely.geometry.shape(s) for s, v in features.shapes(mm.astype('uint8'), mask=mm, transform=Ga.tr)]
                        iso[f'isokron_{k}_{mode}_{th}menit'] = gpd.GeoDataFrame({'fasilitas': [label], 'moda': [mode.replace('_', ' ')], 'menit': [th]}, geometry=[shapely.union_all(sh)], crs=4326)
    if not desc: return
    ket = ', '.join(f'band {i + 1} = {k}' for i, k in enumerate(desc))
    W.tif('aksesibilitas', 'olahan_jarak_ke_fasilitas_km', jarak_b, 'float32', -9999, 'Jarak garis lurus ke fasilitas terdekat (km)', f'Termasuk fasilitas di luar wilayah sampai 30 km. {ket}.', ['poi', 'osm'], '', desc=desc, G=Ga, M=Ma, presisi=2)
    ref = 'Analisis biaya jarak kumulatif (algoritma Dijkstra pada grid, skimage MCP_Geometric); Weiss, D. J. dkk. 2018. A global map of travel time to cities. Nature 553: 333-336.'
    W.tif('aksesibilitas', 'olahan_waktu_tempuh_motor_menit', wm_b, 'float32', -9999, 'Perkiraan waktu tempuh dengan sepeda motor ke fasilitas terdekat (menit)',
          f'Biaya per sel dari kecepatan: jalan menurut kelas OSM (arteri utama 50, arteri 45, kolektor 40, lokal utama 35, lokal 30, lingkungan 25, servis 20, kebun 15, setapak 10 km/jam; jalan tol tidak dipakai motor), di luar jalan berjalan kaki 4 km/jam, badan air tidak bisa dilalui. Grid ~100 m. {ket}.',
          ['osm', 'poi', 'wc'], ref, catatan='Hanya fasilitas di dalam wilayah yang dihitung waktu tempuhnya; tanpa macet, lampu lalu lintas, dan penyeberangan kapal.', desc=desc, G=Ga, M=Ma, presisi=1)
    W.tif('aksesibilitas', 'olahan_waktu_tempuh_jalan_kaki_menit', wj_b, 'float32', -9999, 'Perkiraan waktu tempuh berjalan kaki ke fasilitas terdekat (menit)',
          f'Kecepatan 4,5 km/jam di jalan dan 3 km/jam di luar jalan; badan air tidak bisa dilalui. {ket}.', ['osm', 'poi', 'wc'], ref, desc=desc, G=Ga, M=Ma, presisi=1)
    if iso: W.vek('aksesibilitas', 'olahan_isokron_faskes_sekolah', iso, 'Isokron 15 dan 30 menit (jalan kaki dan motor) dari faskes dan sekolah', 'Batas area yang bisa dicapai dalam 15 dan 30 menit menurut raster waktu tempuh.', ['osm', 'poi', 'wc'], ref, shp=D.shp)
    if rows: W.csv('aksesibilitas', 'statistik_penduduk_dalam_jangkauan', pd.DataFrame(rows), 'Persentase penduduk dalam jangkauan 15, 30, 60 menit', 'Penduduk (model) di sel dengan waktu tempuh <= batas dibagi total penduduk wilayah.', ['osm', 'poi', D.pop_src or 'hrsl'], ref)

# ---------------- pesisir ----------------
SEMPADAN_SUNGAI = {'river': 100, 'canal': 50, 'stream': 50, 'drain': 10, 'ditch': 10, 'tidal_channel': 100}
def produk_pesisir(D, W):
    G, M = D.G, D.M; lay = {}
    if D.air is not None and len(D.air):
        a = D.air.copy(); utm = a.estimate_utm_crs(); au = a.to_crs(utm)
        bt = (D.wc == 50) if D.wc is not None else None
        garis = au[au.geom_type.isin(['LineString', 'MultiLineString']) & au.kelas_osm.isin(list(SEMPADAN_SUNGAI))].copy()
        if len(garis):
            mid = garis.geometry.interpolate(0.5, normalized=True).to_crs(4326)
            rr, cc = G.rc(mid.x.values, mid.y.values); inb = (rr >= 0) & (rr < G.H) & (cc >= 0) & (cc < G.W)
            kota = np.zeros(len(garis), bool)
            if bt is not None: kota[inb] = bt[rr[inb], cc[inb]]
            lebar = garis.kelas_osm.map(SEMPADAN_SUNGAI).values.astype(float); lebar = np.where(kota, np.minimum(lebar, 15), lebar)
            garis['lebar_m'] = lebar; garis['di_perkotaan'] = kota
            garis['geometry'] = garis.geometry.buffer(lebar)
            s1 = garis.dissolve(['kelas_osm', 'lebar_m']).reset_index()[['kelas_osm', 'lebar_m', 'geometry']].to_crs(4326)
            s1['jenis'] = s1.kelas_osm.map(r.AIR); lay['sempadan_sungai'] = r.potong_v(s1, shapely.make_valid(D.poly))
        pol = au[au.geom_type.isin(['Polygon', 'MultiPolygon']) & au.kelas_osm.isin(['lake', 'reservoir'])]
        if len(pol):
            g = gpd.GeoDataFrame({'jenis': ['sempadan danau/waduk 50 m']}, geometry=[pol.buffer(50).union_all().difference(pol.union_all())], crs=utm).to_crs(4326)
            lay['sempadan_danau_waduk'] = r.potong_v(g, shapely.make_valid(D.poly))
    if D.pesisir:
        utm = gpd.GeoSeries([D.pantai], crs=4326).estimate_utm_crs()
        gp = gpd.GeoSeries([D.pantai], crs=4326).to_crs(utm).buffer(100).to_crs(4326)
        lay['sempadan_pantai'] = r.potong_v(gpd.GeoDataFrame({'jenis': ['sempadan pantai 100 m']}, geometry=gp.values, crs=4326), shapely.make_valid(D.poly))
        jp = D.jarak_pantai; zp = np.zeros(G.shape, 'uint8'); zp[jp <= 5000] = 3; zp[jp <= 3000] = 2; zp[jp <= 1000] = 1
        LZ = [(1, '0-1 km dari pantai', '#08519c'), (2, '1-3 km', '#4292c6'), (3, '3-5 km', '#9ecae1')]
        W.tif('pesisir', 'olahan_zona_pesisir', zp, 'uint8', 0, 'Zona pesisir darat (jarak dari garis pantai)', 'Jarak garis lurus dari garis pantai, tiga pita 0-1, 1-3, 3-5 km.', ['osm'], '', LZ)
        daftar_kelas(D, 'Zona pesisir', 'olahan_zona_pesisir', zp, LZ)
        # kerentanan pesisir indikatif (CVI sederhana)
        z = jp <= 2000
        s_el = skor(D.Zf, [2, 5, 10, 20], [5, 4, 3, 2, 1]); s_sl = skor(D.lereng_pct, [1, 3, 8, 15], [5, 4, 3, 2, 1])
        s_tu = skor_wc(D.wc, {10: 1, 95: 1, 90: 2, 40: 3, 30: 3, 20: 3, 50: 4, 60: 5}) if D.wc is not None else np.full(G.shape, 3, 'float32')
        s_ab = np.full(G.shape, 3, 'float32')
        if D.abrasi is not None:
            s_ab[jarak(D.abrasi == 2, G) <= 500] = 1; s_ab[jarak(D.abrasi == 1, G) <= 500] = 5
        cvi = np.sqrt(s_el * s_sl * s_tu * s_ab / 4)
        kc = np.zeros(G.shape, 'uint8'); kc[z] = (np.digitize(cvi[z], [3.0, 6.0]) + 1)
        LC = [(1, 'Rendah', '#1a9850'), (2, 'Sedang', '#fee08b'), (3, 'Tinggi', '#d73027')]
        W.tif('pesisir', 'olahan_kerentanan_pesisir_indikatif', [kc, np.where(z, cvi, np.nan)], 'float32', -9999, 'Kerentanan pesisir indikatif (CVI sederhana, sampai 2 km dari pantai)',
              'CVI = akar(elevasi x lereng x tutupan lahan x perubahan garis pantai / 4), tiap faktor skor 1-5 (elevasi rendah, lereng landai, lahan terbuka/terbangun, dan abrasi = rentan). Kelas: < 3 rendah, 3-6 sedang, > 6 tinggi. Band 2 nilai CVI.',
              ['cop', 'wc', 'jrc', 'osm'], 'Gornitz, V. 1991. Global coastal hazards from future sea level rise. Palaeogeography, Palaeoclimatology, Palaeoecology 89: 379-398; Thieler, E. R. dan Hammar-Klose, E. S. 1999. USGS Open-File Report 99-593.', LC,
              'Tanpa data gelombang, pasang surut, dan geomorfologi pantai; indikatif saja.', desc=['kelas', 'CVI'], presisi=2)
        daftar_kelas(D, 'Kerentanan pesisir', 'olahan_kerentanan_pesisir_indikatif', kc, LC)
    W.vek('pesisir', 'olahan_sempadan_sungai_danau_pantai', lay, 'Sempadan sungai, danau/waduk, dan pantai (indikatif)',
          'Sempadan sungai di luar perkotaan: sungai besar 100 m, anak sungai/kanal 50 m, drainase/parit 10 m dari garis sungai OSM; di dalam area terbangun dibatasi 15 m. Danau/waduk 50 m dari tepi. Pantai 100 m dari garis pantai (batas wilayah yang berbatasan laut).',
          ['osm'], 'PP No. 38 Tahun 2011 tentang Sungai; Permen PUPR No. 28/PRT/M/2015 tentang Penetapan Garis Sempadan Sungai dan Garis Sempadan Danau; Perpres No. 51 Tahun 2016 tentang Batas Sempadan Pantai.',
          'Garis sungai OSM tidak punya lebar dan status tanggul, jadi lebar sempadan disederhanakan. Bukan penetapan garis sempadan resmi.', shp=D.shp)

# ---------------- statistik ----------------
def produk_statistik(D, W, extra):
    G, M = D.G, D.M
    zona = [('kab/kota', D.slug, D.nama, M)]
    if D.kec is not None and len(D.kec):
        kc = D.kec.reset_index(drop=True)
        lab = features.rasterize(((g, i + 1) for i, g in enumerate(kc.geometry.values)), out_shape=G.shape, transform=G.tr, fill=0, dtype='int32')
        for i, nm in enumerate(kc.nama.fillna('tanpa nama').values):
            mz = (lab == i + 1) & M
            if mz.any(): zona.append(('kecamatan', f'kec_{i + 1}', nm, mz))
    pop = D.pop if D.pop is not None else np.zeros(G.shape); bld = D.bld_n if D.bld_n is not None else np.zeros(G.shape)
    rows = []
    for e in D.kelas:
        a = e['arr']; lab = {k: l for k, l, _ in e['leg']}
        for tk, kode, nama, mz in zona:
            v = a[mz].astype('int64'); ar = np.bincount(v, minlength=256) * G.ha; pp = np.bincount(v, weights=pop[mz], minlength=256); bb = np.bincount(v, weights=bld[mz], minlength=256)
            tot = ar[1:].sum()
            for k in lab:
                if k < len(ar) and ar[k] > 0:
                    rows.append(dict(tingkat=tk, kode_wilayah=kode, nama_wilayah=nama, tema=e['tema'], file=e['file'], kode_kelas=k, kelas=lab[k], luas_ha=round(ar[k], 2),
                                     persen_luas=round(ar[k] / max(tot, 1e-9) * 100, 2), penduduk=round(pp[k]), bangunan=int(round(bb[k]))))
    df = pd.DataFrame(rows)
    src = ['cop', 'wc', 'hansen', 'jrc', 'chirps', 'soil', 'firms', 'osm', D.pop_src or 'hrsl']
    W.csv('statistik', 'statistik_luas_kelas_per_wilayah', df, 'Luas, penduduk, dan bangunan per kelas untuk semua tema, per kab/kota dan per kecamatan',
          'Untuk tiap raster kelas: jumlah sel x luas sel (ha), jumlah penduduk model dan jumlah bangunan di kelas itu. Kecamatan hanya yang poligonnya ada di OpenStreetMap.', src)
    if len(df):
        bh = df[df.file.isin([e['file'] for e in D.kelas if e['bahaya']])]
        W.csv('kebencanaan', 'statistik_keterpaparan_penduduk_bangunan', bh, 'Keterpaparan penduduk dan bangunan per kelas bahaya',
              'Penduduk (model HRSL/WorldPop) dan jumlah bangunan (Overture) yang berada di tiap kelas bahaya, per kab/kota dan per kecamatan.', src,
              catatan='Penduduk adalah model, bukan sensus. Gunakan sebagai gambaran awal.')
    # ringkasan satu baris per wilayah
    R = []
    for tk, kode, nama, mz in zona:
        d = dict(tingkat=tk, kode_wilayah=kode, nama_wilayah=nama, luas_ha=round(mz.sum() * G.ha, 2), resolusi_analisis_m=D.res_m,
                 penduduk=round(float(pop[mz].sum())), bangunan=int(bld[mz].sum()),
                 elevasi_min_m=round(float(np.nanmin(D.Z[mz])), 1), elevasi_rata_m=round(float(np.nanmean(D.Z[mz])), 1), elevasi_maks_m=round(float(np.nanmax(D.Z[mz])), 1),
                 lereng_rata_persen=round(float(D.lereng_pct[mz].mean()), 2))
        d['kepadatan_jiwa_km2'] = round(d['penduduk'] / max(d['luas_ha'] / 100, 1e-9), 1)
        if D.bld_luas is not None: d['luas_bangunan_ha'] = round(float(D.bld_luas[mz].sum()) / 1e4, 2)
        if D.jalan is not None and len(D.jalan) and tk == 'kab/kota': d['panjang_jalan_km'] = round(float(D.jalan.to_crs(D.jalan.estimate_utm_crs()).length.sum()) / 1000, 2)
        if hasattr(D, 'konektivitas') and tk == 'kab/kota': d.update(D.konektivitas)
        ch = extra.get('ch', D.ch)
        if ch is not None: d['curah_hujan_rata_mm_th'] = round(float(np.nanmean(ch[mz])), 0)
        if 'erosi' in extra: d['erosi_rata_t_ha_th'] = round(float(np.nanmean(extra['erosi'][mz])), 2)
        if D.tc is not None:
            h0 = (D.tc >= 30) & mz; d['hutan_2000_ha'] = round(h0.sum() * G.ha, 2)
            if D.loss is not None: d['hutan_hilang_2001_2024_ha'] = round((h0 & (D.loss > 0)).sum() * G.ha, 2); d['hutan_2024_ha'] = round(d['hutan_2000_ha'] - d['hutan_hilang_2001_2024_ha'], 2)
        if D.wc is not None:
            for k, nm_ in WC_NAMA.items(): d[f'tutupan_{nm_.replace(" ", "_")}_ha'] = round(((D.wc == k) & mz).sum() * G.ha, 2)
        if D.poi is not None and tk == 'kab/kota': d['jumlah_poi'] = len(D.poi)
        R.append(d)
    W.csv('statistik', 'statistik_ringkas_wilayah', pd.DataFrame(R), 'Statistik ringkas per kab/kota dan per kecamatan', 'Satu baris per wilayah: luas, penduduk, bangunan, jalan, konektivitas jaringan jalan (indeks alpha, beta, gamma), elevasi, lereng, curah hujan, erosi, hutan, tutupan lahan.', src,
          'Indeks konektivitas: Kansky, K. J. 1963. Structure of Transportation Networks. University of Chicago.')

# ---------------- kemas ----------------
def kemas3(od, dst, wil, pre, prod, grup_daftar=None, kepala='DATA TEROLAH (FASE 3)', label=None, sisip='olahan_'):
    os.makedirs(dst, exist_ok=True); hasil = []; today = datetime.date.today().isoformat(); label = label or LABEL
    for grup, judul_g in (grup_daftar or GRUP).items():
        d = P(od, grup)
        if not os.path.isdir(d) or not any(os.scandir(d)): continue
        items = [p for p in prod.daftar if p['grup'] == grup]
        semua_src = sorted({k for p in items for k in p['src']})
        bag = []
        for p in items:
            s = [f"--- {p['file']} ---", f"Judul    : {p['judul']}", f"Metode   : {p['metode']}"]
            if p['rujukan']: s.append(f"Rujukan  : {p['rujukan']}")
            s.append('Masukan  : ' + '; '.join(SUMBER[k][0] for k in p['src']))
            s.append('Lisensi  : ' + lisensi_hasil(p['src']))
            if p['legenda']: s.append('Kelas    : ' + '; '.join(f'{k} = {l}' for k, l, _ in p['legenda']) + ' (0 atau nodata = di luar wilayah/tidak dinilai). Gaya QGIS: file .qml dengan nama sama.')
            if p['catatan']: s.append(f"Catatan  : {p['catatan']}")
            bag.append('\n'.join(s))
        lew = [f'- {t}: {a}' for t, a in prod.dilewati]
        readme = f"""RUPABUMI - {kepala}
================================
{label.upper()}

Paket    : {judul_g}
Wilayah  : {wil}
Dikemas  : {today} oleh Rupabumi (@rupabumi.map), versi {VERSI}
Sistem koordinat: WGS 84 (EPSG:4326). Resolusi analisis tertulis di metode tiap file.

Semua file di paket ini diambil dan diolah Rupabumi dari data terbuka. Hasil olahan bersifat indikatif,
bisa berbeda dari data resmi pemerintah, dan tidak boleh dipakai sebagai dasar hukum atau keputusan darurat.
Metode, bobot, ambang, dan rujukan tiap file tertulis di bawah supaya bisa diperiksa dan diulang.

{chr(10).join(bag)}
{('Tema yang tidak bisa dibuat untuk wilayah ini:' + chr(10) + chr(10).join(lew)) if lew else ''}

Cara pakai: seret file .tif / .gpkg ke QGIS (gaya .qml otomatis terpakai bila namanya sama). ArcMap 10.8 bisa membuka
GeoPackage lewat Add Data. File _legenda.csv berisi kode, nama kelas, dan warna. CSV bisa dibuka di Excel.
"""
        lis = 'Lisensi per file mengikuti masukan yang paling ketat:\n' + '\n'.join(f"- {p['file']}: {lisensi_hasil(p['src'])}" for p in items) + \
              '\n\nAtribusi WAJIB (sumber masukan):\n' + '\n'.join(f'- {SUMBER[k][0]} ({SUMBER[k][1]}): {SUMBER[k][2]}' for k in semua_src) + \
              f'\n\nDikemas dan diolah: Rupabumi (@rupabumi.map). {label}\n'
        nmz = f'{pre}_{sisip}{grup}.zip'; zl = P(CFG['WORK'], '_zip3', nmz); os.makedirs(os.path.dirname(zl), exist_ok=True)
        with zipfile.ZipFile(zl, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for root, _, fs in os.walk(d):
                for f in sorted(fs): z.write(P(root, f), os.path.relpath(P(root, f), d))
            z.writestr('BACA_SAYA.txt', readme); z.writestr('LISENSI.txt', lis)
        shutil.copy(zl, P(dst, nmz)); os.remove(zl)
        with zipfile.ZipFile(P(dst, nmz)) as z:
            if z.testzip(): raise IOError(f'zip rusak: {nmz}')
        hasil.append(nmz)
    return hasil

# ---------------- alur ----------------
NAS = {}
def siapkan_fase3():
    os.makedirs(F3, exist_ok=True)
    if os.path.exists(P(F2, 'sesar.gpkg')): NAS['sesar'] = gpd.read_file(P(F2, 'sesar.gpkg'))
    if os.path.exists(P(F2, 'mangrove_2020.gpkg')): NAS['mg20'] = gpd.read_file(P(F2, 'mangrove_2020.gpkg'))
    f96 = P(F3, 'mangrove_1996.gpkg')
    if not os.path.exists(f96):
        try:
            import urllib.request
            z = P(F3, 'gmw96.zip'); urllib.request.urlretrieve('https://zenodo.org/records/6894273/files/gmw_v3_1996_vec.zip?download=1', z)
            with zipfile.ZipFile(z) as zz: inner = [n for n in zz.namelist() if n.lower().endswith(('.shp', '.gpkg'))][0]
            g = pyogrio.read_dataframe(f'/vsizip/{z}/{inner}', bbox=(94.5, -11.5, 141.5, 6.5)).to_crs(4326)[['geometry']]
            g.to_file(f96, driver='GPKG'); os.remove(z)
        except Exception as e: log('fase 3: GMW 1996 gagal diunduh (perubahan mangrove dilewati):', repr(e)[:150])
    if os.path.exists(f96): NAS['mg96'] = gpd.read_file(f96)
def _subset_nas(k, poly, m=0.5):
    g = NAS.get(k)
    if g is None: return None
    b = poly.bounds; return g.cx[b[0] - m:b[2] + m, b[1] - m:b[3] + m]
def _selesai3(d): return os.path.exists(P(d, 'SELESAI_FASE3.txt'))
def olah_wilayah(poly, slug_, rel, nama, shp=False):
    dst = P(CFG['OUT'], rel)
    if _selesai3(dst): log('lewati fase 3 (sudah)', nama); return
    t0 = time.time(); log('fase 3 mulai', nama)
    tmp = P(CFG['WORK'], 'f3in', slug_); od = P(CFG['WORK'], 'f3out', slug_); shutil.rmtree(od, ignore_errors=True)
    n = siapkan_masukan(rel, tmp); log('  masukan', n, 'zip')
    poly = shapely.make_valid(poly)
    D = Dasar(tmp, poly, slug_); D.nama = nama; D.shp = shp; D.kelas = []; D.prod = prod = Produk()
    D.sesar = _subset_nas('sesar', poly); D.mg20 = _subset_nas('mg20', poly, 0.01); D.mg96 = _subset_nas('mg96', poly, 0.01)
    if D.sesar is None:
        p = D.f('sesar_aktif_gem.gpkg'); D.sesar = baca_gpkg(p) if p else None
    if D.mg20 is None:
        p = D.f('mangrove_gmw_2020.gpkg'); D.mg20 = baca_gpkg(p) if p else None
    W = Penulis(od, D.G, D.M, prod)
    W.ada = dict(chirps=bool(D.ch_seri_path or D.ch_bulan_path), soil=bool(D.tanah), firms=D.firms is not None and len(D.firms) > 0, gem=D.sesar is not None and len(D.sesar) > 0,
                 gmw=D.mg20 is not None, glofas=D.fl10 is not None, wc=D.wc is not None, hansen=D.tc is not None, jrc=D.occ is not None,
                 hrsl=D.pop_src == 'hrsl', wpop=D.pop_src == 'wpop', poi=D.poi is not None, osm=True)
    log(f'  grid {D.G.H}x{D.G.W} sel, resolusi {D.res_m} m, pesisir={D.pesisir}')
    h = None
    try: h = hidrologi(D)
    except Exception as e: prod.lewati('Hidrologi (DAS, HAND, TWI)', repr(e)[:150]); traceback.print_exc()
    ik, extra = {}, {}
    for nm, fn in [('iklim', lambda: ik.update(produk_iklim(D, W) or {})), ('morfologi', lambda: produk_morfologi(D, W)),
                   ('air_das', lambda: produk_air(D, h, W) if h is not None else None), ('kebencanaan', lambda: produk_bencana(D, h, W, ik)),
                   ('lahan', lambda: extra.update(produk_lahan(D, h, W, ik) or {})), ('hutan', lambda: produk_hutan(D, W)),
                   ('permukiman', lambda: produk_permukiman(D, W)), ('aksesibilitas', lambda: produk_akses(D, W)), ('pesisir', lambda: produk_pesisir(D, W))]:
        t1 = time.time()
        try: fn()
        except Exception as e: prod.lewati(nm, 'galat: ' + repr(e)[:150]); log('  GALAT', nm, repr(e)[:200]); traceback.print_exc()
        log(f'  {nm} {time.time() - t1:.0f} dtk'); gc.collect()
    extra['ch'] = ik.get('ch', D.ch)
    try: produk_statistik(D, W, extra)
    except Exception as e: prod.lewati('statistik', 'galat: ' + repr(e)[:150]); traceback.print_exc()
    z = kemas3(od, dst, nama, f'rupabumi_{slug_}', prod)
    open(P(dst, 'SELESAI_FASE3.txt'), 'w').write(f'{datetime.datetime.now().isoformat()}\n' + '\n'.join(z) + '\n' + '\n'.join(f'dilewati: {t} - {a}' for t, a in prod.dilewati) + '\n')
    shutil.rmtree(tmp, ignore_errors=True); shutil.rmtree(od, ignore_errors=True); del D, h; gc.collect()
    log(f'fase 3 selesai {nama}: {len(z)} zip, {time.time() - t0:.0f} dtk')
def jalankan_fase3(provinsi='semua', kabkota=None):
    siapkan_fase3(); B = P(CFG['CACHE'], 'batas_dasar.gpkg')
    prov = gpd.read_file(B, layer='provinsi').sort_values('kode_prov'); kab = gpd.read_file(B, layer='kabkota')
    if provinsi != 'semua': prov = prov[prov.kode_prov.isin([str(x) for x in provinsi])]
    gagal = []
    for _, p in prov.iterrows():
        ks = kab[kab.kode_prov == p.kode_prov]
        if kabkota: ks = ks[ks.slug.isin(kabkota)]
        for _, k in ks.iterrows():
            rel = P('paket', 'kabkota', p.slug, k.slug); d = P(CFG['OUT'], rel)
            if _selesai3(d): continue
            if not (os.path.exists(P(d, 'SELESAI.txt')) and os.path.exists(P(d, 'SELESAI_FASE2.txt'))): continue
            try: olah_wilayah(k.geometry, k.slug, rel, f'{k.nama}, {p.nama}', shp=p.kode_prov in CFG['SHP_PROV'])
            except Exception as e: log('GAGAL fase 3', k.nama, repr(e)[:300]); gagal.append(k.nama); traceback.print_exc()
    log('FASE 3 SELESAI. Gagal:', gagal if gagal else 'tidak ada'); return gagal
