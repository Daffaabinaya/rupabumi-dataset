# RUPABUMI FASE 6: tema baru per kab/kota (tahap A).
#  - batas kecamatan dan desa/kelurahan resmi BPS (COD-AB, via OCHA HDX) beserta penduduk BPS (COD-PS) dan kepadatannya
#  - fasilitas per jenis (sekolah per jenjang, puskesmas, rumah sakit, pasar, tempat ibadah, kantor desa, dll.)
#  - transportasi (bandara, pelabuhan, terminal, stasiun, halte, jembatan)
#  - kawasan dari OSM (industri, perkebunan/pertanian, permukiman, dll.)
#  - kode pos (GeoNames), gambut (PEATMAP)
#  - laut: suhu permukaan laut (NOAA OISST) dan klorofil-a (NASA MODIS lewat NOAA ERDDAP)
# Hanya sumber yang lisensinya boleh disebar ulang. Lisensi HDX dicek lewat API saat diunduh; bila bukan lisensi terbuka, dilewati.
# Cache nasional disimpan di cache/fase4/f6 supaya ikut terunggah dan terunduh bersama cache fase 4 (workflow tidak perlu diubah).
# Tidak menulis nama atau email siapa pun ke file.
import os, re, gc, io, glob, json, math, time, shutil, zipfile, datetime, traceback, warnings, urllib.request, urllib.parse
import numpy as np, pandas as pd, geopandas as gpd, shapely, pyogrio, rasterio
import rupabumi_dataset as r
import rupabumi_fase3 as f3
import rupabumi_fase4 as f4

warnings.filterwarnings('ignore')
P, log, CFG = r.P, r.log, r.CFG
F6 = P(CFG['CACHE'], 'fase4', 'f6')
VERSI6 = 'A'          # tahap yang sudah ada di kode; wilayah diulang bila penandanya belum memuat semua tahap ini
LABEL6 = 'Data sumber terbuka dan resmi yang dipotong dan dirapikan Rupabumi, untuk referensi, bukan data resmi.'
LISENSI_TERBUKA = {'cc-by-igo', 'cc-by', 'cc-by-sa', 'odc-by', 'odc-odbl', 'cc0', 'other-pd-nr', 'hdx-pddl', 'hdx-other', 'other-at'}
STATUS6 = {}

f3.SUMBER.update({
 'bps_ab': ('Batas administrasi Indonesia COD-AB (BPS, diterbitkan OCHA lewat HDX)', 'CC BY-IGO 3.0',
            'Badan Pusat Statistik (BPS). Indonesia - Subnational Administrative Boundaries (COD-AB), batas tahun 2020. OCHA, Humanitarian Data Exchange (HDX), dataset cod-ab-idn.'),
 'bps_ps': ('Statistik penduduk Indonesia COD-PS (BPS, diterbitkan OCHA lewat HDX)', 'CC BY-IGO 3.0',
            'Badan Pusat Statistik (BPS). Indonesia - Subnational Population Statistics (COD-PS). OCHA, Humanitarian Data Exchange (HDX), dataset cod-ps-idn.'),
 'peat':   ('PEATMAP (Xu dkk., University of Leeds)', 'CC BY 4.0',
            'Xu, J., Morris, P. J., Liu, J. dan Holden, J. 2018. PEATMAP: Refining estimates of global peatland distribution based on a meta-analysis. Catena 160: 134-140. Data doi:10.5518/252.'),
 'geon':   ('GeoNames postal codes (ID)', 'CC BY 4.0', 'GeoNames. Postal code dump untuk Indonesia. https://www.geonames.org'),
 'chl':    ('NASA Aqua MODIS klorofil-a L3 bulanan R2022 (lewat NOAA CoastWatch ERDDAP)', 'Data NASA, bebas dipakai dan disebar ulang dengan sitasi',
            'NASA Ocean Biology Processing Group. MODIS-Aqua Level-3 Mapped Chlorophyll Data, Reprocessing 2022. Diakses lewat NOAA CoastWatch ERDDAP (erdMH1chlamday).'),
 'chirpsm':('CHIRPS v2.0 bulanan 0,05 derajat (lewat NOAA CoastWatch ERDDAP)', 'Domain publik (CC0)',
            'Funk, C. dkk. 2015. The climate hazards infrared precipitation with stations, a new environmental record for monitoring extremes. Scientific Data 2: 150066. Diakses lewat NOAA ERDDAP (chirps20GlobalMonthlyP05).'),
 'sst':    ('NOAA OISST v2.1 rata-rata bulanan jangka panjang 1991-2020', 'Domain publik (Pemerintah AS)',
            'Huang, B. dkk. 2021. Improvements of the Daily Optimum Interpolation Sea Surface Temperature (DOISST) Version 2.1. Journal of Climate 34: 2923-2939. Data NOAA PSL.'),
})
_lis_lama = f3.lisensi_hasil
def _lisensi_hasil(src):
    lis = [f3.SUMBER[k][1] for k in src if k in f3.SUMBER]
    if any('BY-IGO' in l for l in lis) and not any(('BY-SA' in l) or ('ODbL' in l) for l in lis):
        return 'CC BY-IGO 3.0 (wajib atribusi ke BPS dan OCHA/HDX, sebut sumber dan tanggal akses)'
    return _lis_lama(src)
f3.lisensi_hasil = _lisensi_hasil

GRUP6 = {
 'batas_bps': 'Batas kecamatan dan desa/kelurahan resmi BPS (2020) beserta penduduk dan kepadatan per wilayah',
 'fasilitas_per_jenis': 'Fasilitas umum per jenis: sekolah per jenjang, perguruan tinggi, puskesmas, rumah sakit, klinik, apotek, pasar, tempat ibadah, kantor desa dan pemerintahan, polisi, pemadam kebakaran',
 'transportasi': 'Transportasi: bandara, helipad, pelabuhan dan dermaga, terminal bus, stasiun kereta, halte, jembatan',
 'kawasan_osm': 'Kawasan dari OpenStreetMap: industri, perdagangan, permukiman, pertanian dan perkebunan, militer, pemakaman',
 'kode_pos': 'Titik kode pos (GeoNames)',
 'gambut': 'Sebaran lahan gambut (PEATMAP)',
 'laut': 'Suhu permukaan laut dan klorofil-a di perairan sekitar wilayah',
 'hujan_bulanan_lengkap': 'Curah hujan bulanan CHIRPS 30 tahun lengkap, rata-rata bulanan dan tahunan, serta kekeringan per musim (SPI-3)',
}

# ---------------- unduh nasional ----------------
def hdx_paket(nama):
    return f4.ambil_json(f'https://data.humdata.org/api/3/action/package_show?id={nama}')['result']
def hdx_cek_lisensi(pk):
    lid = (pk.get('license_id') or '').lower()
    if lid not in LISENSI_TERBUKA: raise IOError(f'lisensi HDX {lid or "tidak tertulis"} tidak masuk daftar lisensi terbuka')
    return lid
def siap_bps_ab():
    d = P(F6, 'bps_ab'); os.makedirs(d, exist_ok=True); out = P(d, 'batas_bps.gpkg')
    if os.path.exists(out): return
    pk = hdx_paket('cod-ab-idn'); lid = hdx_cek_lisensi(pk)
    res = [x for x in pk['resources'] if re.search(r'shp|gpkg|geopackage|gdb', (x.get('format', '') + ' ' + x.get('name', '') + ' ' + x.get('url', '')).lower())]
    res.sort(key=lambda x: (0 if 'gpkg' in (x.get('format', '') + x.get('url', '')).lower() else 1 if 'shp' in (x.get('format', '') + x.get('url', '')).lower() else 2))
    if not res: raise IOError('berkas batas BPS di HDX tidak ditemukan')
    err = None
    for x in res:
        try:
            z = f4.unduh(x['url'], P(d, '_' + re.sub(r'[^A-Za-z0-9_.-]', '_', os.path.basename(urllib.parse.urlparse(x['url']).path)) or '_ab.zip'))
            lay = []
            for root in ([f'/vsizip/{z}'] + [f'/vsizip/{z}/{n}' for n in zipfile.ZipFile(z).namelist() if n.lower().endswith(('.shp', '.gpkg', '.gdb/', '.zip'))]) if z.lower().endswith('.zip') else [z]:
                try: lay += [(root, L) for L, _ in pyogrio.list_layers(root)]
                except Exception: pass
            pilih = {}
            for lv in (3, 4):
                c = [(rt, L) for rt, L in lay if re.search(rf'adm(in)?_?{lv}(?!\d)', (rt + ' ' + L).lower()) and not re.search(r'line|point|pt', (rt + ' ' + L).lower())]
                if c: pilih[lv] = c[0]
            if 4 not in pilih: raise IOError('lapisan ADM4 tidak ditemukan; lapisan ada: ' + ', '.join(L for _, L in lay)[:300])
            for lv, (rt, L) in pilih.items():
                g = pyogrio.read_dataframe(rt, layer=L)
                if g.crs is None: g = g.set_crs(4326)
                elif g.crs.to_epsg() != 4326: g = g.to_crs(4326)
                g.columns = [c if c == 'geometry' else c.upper() for c in g.columns]
                g.to_file(out, layer=f'adm{lv}', driver='GPKG')
                log(f'   batas BPS ADM{lv}: {len(g)} poligon')
            os.remove(z); STATUS6['lisensi_bps_ab'] = lid; return
        except Exception as e: err = e; log('   batas BPS coba berkas lain:', repr(e)[:150])
    raise err
def siap_bps_ps():
    d = P(F6, 'bps_ps'); os.makedirs(d, exist_ok=True)
    if glob.glob(P(d, 'adm*.csv')): return
    pk = hdx_paket('cod-ps-idn'); hdx_cek_lisensi(pk); n = 0
    for x in pk['resources']:
        nm = (x.get('name', '') + ' ' + x.get('url', '')).lower()
        if not nm.strip().endswith(('.csv', 'csv')) and 'csv' not in (x.get('format') or '').lower(): continue
        m = re.search(r'adm(in)?_?(\d)', nm)
        if not m or m.group(2) not in '1234': continue
        try:
            b = f4.ambil(x['url']); df = pd.read_csv(io.BytesIO(b), low_memory=False)
            if df.shape[0] and str(df.iloc[0, 0]).startswith('#'): df = df.iloc[1:]      # baris tag HXL
            df.columns = [str(c).upper() for c in df.columns]; df.to_csv(P(d, f'adm{m.group(2)}.csv'), index=False); n += 1
        except Exception as e: log('   COD-PS lewati', x.get('name'), repr(e)[:100])
    if n == 0: raise IOError('tabel penduduk COD-PS tidak ditemukan')
def siap_peat():
    d = P(F6, 'peat'); os.makedirs(d, exist_ok=True); out = P(d, 'gambut_indonesia.gpkg')
    if os.path.exists(out): return
    z = f4.unduh('https://archive.researchdata.leeds.ac.uk/251/5/Asia.zip', P(d, '_Asia.zip'))
    zf = zipfile.ZipFile(z); nama = zf.namelist(); log('   PEATMAP isi zip:', [n for n in nama if not n.endswith('/')][:20])
    sumber = [f'/vsizip/{z}/{n}' for n in nama if n.lower().endswith(('.shp', '.gpkg', '.geojson'))]
    for n in nama:                                   # zip di dalam zip
        if n.lower().endswith('.zip'):
            dz = P(d, '_dalam'); os.makedirs(dz, exist_ok=True); f = zf.extract(n, dz)
            sumber += [f'/vsizip/{f}/{m}' for m in zipfile.ZipFile(f).namelist() if m.lower().endswith(('.shp', '.gpkg', '.geojson'))]
    from pyproj import Transformer
    gs = []
    for s in sumber:
        try:
            info = pyogrio.read_info(s); crs = info.get('crs'); bb = tuple(f4.BOX)
            if crs and 'EPSG:4326' not in str(crs).upper():        # kotak Indonesia diubah ke CRS berkas (banyak berkas PEATMAP berproyeksi)
                tf = Transformer.from_crs(4326, crs, always_xy=True)
                xs, ys = tf.transform([bb[0], bb[2], bb[0], bb[2]], [bb[1], bb[1], bb[3], bb[3]])
                bb = (min(xs), min(ys), max(xs), max(ys))
            g = pyogrio.read_dataframe(s, bbox=bb)
            if len(g):
                g = g.set_crs(4326) if g.crs is None else g.to_crs(4326)
                g = g[['geometry']].copy(); g['sumber_peta'] = os.path.splitext(os.path.basename(s))[0]; gs.append(g)
            log('   PEATMAP', os.path.basename(s), len(g), 'poligon di kotak Indonesia')
        except Exception as e: log('   PEATMAP lewati', s, repr(e)[:120])
    if not gs: raise IOError('PEATMAP Asia tidak memuat wilayah Indonesia')
    g = gpd.GeoDataFrame(pd.concat(gs, ignore_index=True), crs=4326)
    g['geometry'] = shapely.make_valid(g.geometry.values); g.to_file(out, layer='gambut', driver='GPKG'); os.remove(z); shutil.rmtree(P(d, '_dalam'), ignore_errors=True)
    log('   PEATMAP:', len(g), 'poligon')
def siap_kodepos():
    d = P(F6, 'kodepos'); os.makedirs(d, exist_ok=True); out = P(d, 'kodepos_id.csv')
    if os.path.exists(out): return
    z = f4.unduh('https://download.geonames.org/export/zip/ID.zip', P(d, '_ID.zip'))
    with zipfile.ZipFile(z) as zz:
        df = pd.read_csv(zz.open('ID.txt'), sep='\t', header=None, dtype=str,
                         names=['negara', 'kode_pos', 'nama_tempat', 'adm1', 'kode1', 'adm2', 'kode2', 'adm3', 'kode3', 'lat', 'lon', 'akurasi'])
    df.to_csv(out, index=False); os.remove(z); log('   kode pos GeoNames:', len(df), 'baris')
def siap_chl():
    d = P(F6, 'laut'); os.makedirs(P(d, 'chl_tahun'), exist_ok=True); out = P(d, 'klorofil_a_2003_2022.tif')
    if os.path.exists(out): return
    jum = None; nbul = None; tr = None
    for th in range(2003, 2023):
        a = None
        for dsid, var in (('erdMH1chlamday', 'chlorophyll'), ('erdMH1chlamday_R2022SQ', 'chlor_a'), ('erdMH1chlamday_R2022NRT', 'chlor_a')):   # ID lama bisa sudah dipensiunkan
            try: a, lat, lon, bln = ambil_tahunan(dsid, var, th, P(d, 'chl_tahun')); break
            except TimeoutError: raise
            except Exception as e: log('   klorofil tahun', th, dsid, 'gagal', repr(e)[:80])
        if a is None: continue
        if jum is None:
            jum = np.zeros((12,) + a.shape[1:], 'float64'); nbul = np.zeros((12,) + a.shape[1:], 'uint16')
            res = abs(float(lon[1] - lon[0])); tr = rasterio.transform.from_origin(float(lon.min()) - res / 2, float(lat.max()) + res / 2, res, res)
        if a.shape[1:] != jum.shape[1:]: continue
        for i, t in enumerate(bln):
            m = int(t[5:7]) - 1; v = a[i]; ok = np.isfinite(v) & (v > 0)
            jum[m][ok] += v[ok]; nbul[m][ok] += 1
    if jum is None: raise IOError('ERDDAP klorofil tidak bisa diunduh')
    rata = np.where(nbul > 0, jum / np.maximum(nbul, 1), np.nan).astype('float32')
    tahunan = np.nanmean(rata, axis=0).astype('float32')
    arrs = [tahunan] + list(rata)
    prof = dict(driver='GTiff', height=tahunan.shape[0], width=tahunan.shape[1], count=13, dtype='float32', crs='EPSG:4326', transform=tr, nodata=np.nan, compress='deflate', predictor=3, tiled=True)
    with rasterio.open(out, 'w', **prof) as o:
        for i, a in enumerate(arrs): o.write(a, i + 1)
    log('   klorofil-a siap')
def siap_sst():
    d = P(F6, 'laut'); os.makedirs(d, exist_ok=True); out = P(d, 'sst_oisst_1991_2020.tif')
    if os.path.exists(out): return
    import xarray as xr
    nc = f4.unduh('https://downloads.psl.noaa.gov/Datasets/noaa.oisst.v2.highres/sst.mon.ltm.1991-2020.nc', P(d, '_sst.nc'))
    ds = xr.open_dataset(nc, decode_times=False); s = ds['sst']
    lat = s['lat'].values; lon = s['lon'].values
    jy = (lat >= f4.BOX[1] - 1) & (lat <= f4.BOX[3] + 1); jx = (lon >= f4.BOX[0] - 1) & (lon <= f4.BOX[2] + 1)
    a = s.values[:, jy][:, :, jx].astype('float32'); la = lat[jy]; lo = lon[jx]; ds.close()
    if la[0] < la[-1]: a = a[:, ::-1]; la = la[::-1]
    res = abs(float(lo[1] - lo[0])); tr = rasterio.transform.from_origin(float(lo.min()) - res / 2, float(la.max()) + res / 2, res, res)
    a[(a < -5) | (a > 45)] = np.nan
    arrs = [np.nanmean(a, axis=0)] + list(a)
    prof = dict(driver='GTiff', height=a.shape[1], width=a.shape[2], count=13, dtype='float32', crs='EPSG:4326', transform=tr, nodata=np.nan, compress='deflate', predictor=3)
    with rasterio.open(out, 'w', **prof) as o:
        for i, x in enumerate(arrs): o.write(x.astype('float32'), i + 1)
    os.remove(nc); log('   SST OISST siap')

def ambil_tahunan(dsid, var, th, d):
    """Satu tahun data bulanan ERDDAP untuk kotak Indonesia, disimpan per tahun supaya bisa dilanjutkan."""
    import xarray as xr
    f = P(d, f'{th}.npz')
    if os.path.exists(f):
        z = np.load(f); return z['a'], z['lat'], z['lon'], list(z['bulan'])
    b = None; err = None
    for la0, la1 in ((f4.BOX[3], f4.BOX[1]), (f4.BOX[1], f4.BOX[3])):      # urutan lintang mengikuti dataset
        url = (f'https://coastwatch.pfeg.noaa.gov/erddap/griddap/{dsid}.nc?{var}'
               f'[({th}-01-01T00:00:00Z):1:({th}-12-31T00:00:00Z)][({la0}):1:({la1})][({f4.BOX[0]}):1:({f4.BOX[2]})]')
        try: b = ambil6(url); break
        except TimeoutError: raise
        except Exception as e: err = e
    if b is None and dsid.startswith('chirps'):        # cadangan: IRI Data Library (Columbia), data CHIRPS yang sama, tanpa akun
        url = ('https://iridl.ldeo.columbia.edu/SOURCES/.UCSB/.CHIRPS/.v2p0/.monthly/.global/.precipitation/'
               f'X/{f4.BOX[0]}/{f4.BOX[2]}/RANGEEDGES/Y/{f4.BOX[1]}/{f4.BOX[3]}/RANGEEDGES/T/(Jan%20{th})/(Dec%20{th})/RANGEEDGES/data.nc')
        try:
            b = ambil6(url); ds = xr.open_dataset(io.BytesIO(b), decode_times=False)
            a = ds['precipitation'].values.astype('float32'); lat = ds['Y'].values; lon = ds['X'].values
            bulan = [f'{1960 + int(math.floor(t)) // 12}-{int(math.floor(t)) % 12 + 1:02d}' for t in ds['T'].values]; ds.close()
            if a.ndim == 3 and a.shape[0] != len(bulan): a = np.moveaxis(a, -1, 0)
            return simpan_tahun(f, th, dsid, a, lat, lon, bulan)
        except TimeoutError: raise
        except Exception as e: err = f'{err!r} / IRI {e!r}'
    if b is None: raise IOError(f'{dsid} {th}: {err}'[:200])
    ds = xr.open_dataset(io.BytesIO(b)); a = ds[var].values.astype('float32'); lat = ds['latitude'].values; lon = ds['longitude'].values
    bulan = [f'{t.year}-{t.month:02d}' for t in pd.to_datetime(ds['time'].values)]; ds.close()
    return simpan_tahun(f, th, dsid, a, lat, lon, bulan)

def simpan_tahun(f, th, dsid, a, lat, lon, bulan):
    if lat[0] < lat[-1]: a = a[:, ::-1]; lat = lat[::-1]
    pilih = [i for i, t in enumerate(bulan) if t.startswith(f'{th}-') and t not in bulan[:i]]
    a = a[pilih]; bulan = [bulan[i] for i in pilih]
    if len(bulan) < 12 and th < datetime.date.today().year: raise IOError(f'{dsid} {th}: hanya {len(bulan)} bulan')
    np.savez_compressed(f, a=a, lat=lat, lon=lon, bulan=np.array(bulan)); return a, lat, lon, bulan

def siap_chirps():
    d = P(F6, 'chirps'); os.makedirs(P(d, 'tahun'), exist_ok=True); out = P(d, 'chirps_bulanan_v2.tif')
    if os.path.exists(out): return
    th1 = datetime.date.today().year - 1; lapis = []; desc = []; tr = None; shp = None
    for th in range(th1 - 34, th1 + 1):           # 35 tahun: 30 tahun normal + cadangan untuk SPI
        try: a, lat, lon, bln = ambil_tahunan('chirps20GlobalMonthlyP05', 'precip', th, P(d, 'tahun'))
        except TimeoutError: raise
        except Exception as e: log('   CHIRPS bulanan tahun', th, 'lewati', repr(e)[:80]); continue
        if tr is None:
            res = abs(float(lon[1] - lon[0])); tr = rasterio.transform.from_origin(float(lon.min()) - res / 2, float(lat.max()) + res / 2, res, res); shp = a.shape[1:]
        if a.shape[1:] != shp: continue
        a = a.copy(); a[~np.isfinite(a) | (a < 0)] = -9999
        for i, t in enumerate(bln): lapis.append(a[i]); desc.append(t)
    if len(lapis) < 120: raise IOError(f'CHIRPS bulanan ERDDAP hanya {len(lapis)} bulan')
    prof = dict(driver='GTiff', height=shp[0], width=shp[1], count=len(lapis), dtype='float32', crs='EPSG:4326', transform=tr, nodata=-9999,
                compress='deflate', predictor=3, tiled=True, BIGTIFF='IF_SAFER')
    with rasterio.open(out, 'w', **prof) as o:
        for i, (a, dsc) in enumerate(zip(lapis, desc)): o.write(a, i + 1); o.set_band_description(i + 1, dsc)
    log('   CHIRPS bulanan siap:', len(lapis), 'bulan', desc[0], 'sampai', desc[-1])

SUMBER6 = [('Batas BPS', siap_bps_ab), ('Penduduk BPS', siap_bps_ps), ('PEATMAP', siap_peat), ('Kode pos', siap_kodepos), ('Klorofil-a', siap_chl), ('SST', siap_sst), ('CHIRPS bulanan', siap_chirps)]
TENGGAT6 = [None]
def sisa6():
    return 1e9 if TENGGAT6[0] is None else TENGGAT6[0] - time.time()
def ambil6(url):
    """Unduhan ERDDAP dengan batas waktu pendek supaya satu server lambat tidak menghabiskan jatah persiapan."""
    if sisa6() < 240: raise TimeoutError('jatah waktu sumber fase 6 habis; dilanjutkan di run berikut')
    return f4.ambil(url, tries=2, timeout=int(min(420, max(60, sisa6() - 60))))
def siapkan_fase6():
    os.makedirs(F6, exist_ok=True)
    TENGGAT6[0] = time.time() + 60 * float(os.environ.get('FASE6_MENIT', '150'))
    for nm, fn in SUMBER6:
        t0 = time.time()
        try: fn(); STATUS6[nm] = 'siap'
        except Exception as e: STATUS6[nm] = 'gagal: ' + repr(e)[:200]; log('  fase 6 sumber gagal', nm, repr(e)[:200]); traceback.print_exc()
        log(f'  fase 6 sumber {nm}: {STATUS6[nm][:60]} ({time.time() - t0:.0f} dtk)')
    json.dump(STATUS6, open(P(F6, 'status_sumber.json'), 'w'), indent=1)
    log('FASE 6 SUMBER:', STATUS6)
def muat_status6():
    f = P(F6, 'status_sumber.json')
    if os.path.exists(f): STATUS6.update(json.load(open(f)))
def siap6(nm): return STATUS6.get(nm) == 'siap'

# ---------------- penulis ----------------
def tulis_vek(W, grup, nama, layers, judul, metode, src, rujukan='', catatan=''):
    d = P(W.od, grup); os.makedirs(d, exist_ok=True); f = P(d, nama + '.gpkg'); n = 0
    for L, g in layers.items():
        if g is None or len(g) == 0: continue
        n += r.tulis(g.copy(), f, L, False)
    if n: W.prod.tambah(grup, nama + '.gpkg', judul, metode, [k for k in src if k in f3.SUMBER], rujukan, None, catatan)
    return n
def baca_bbox(src, b, cols):
    try: return r.baca(src, b, cols)
    except Exception as e: log('   baca gagal', os.path.basename(src), repr(e)[:80]); return gpd.GeoDataFrame(geometry=[], crs=4326)

# ---------------- produk per wilayah ----------------
def p6_batas(D, W):
    if not siap6('Batas BPS'): D.prod.lewati('Batas BPS', 'sumber nasional belum siap: ' + str(STATUS6.get('Batas BPS', '-'))[:120]); return
    f = P(F6, 'bps_ab', 'batas_bps.gpkg'); b = D.poly.bounds; ly = [L for L, _ in pyogrio.list_layers(f)]
    luas_wil = gpd.GeoSeries([D.poly], crs=4326).to_crs(6933).area.iloc[0]
    out = {}
    for lv in (3, 4):
        if f'adm{lv}' not in ly: continue
        g = pyogrio.read_dataframe(f, layer=f'adm{lv}', bbox=b)
        if not len(g): continue
        g['geometry'] = shapely.make_valid(g.geometry.values)
        # wilayah BPS dipilih bila titik dalamnya jatuh di kab/kota ini (batas Overture dan BPS tidak selalu berimpit)
        tp = shapely.point_on_surface(g.geometry.values); g = g[shapely.contains(D.poly, tp)].copy()
        if not len(g): continue
        a = g.to_crs(6933).area; g['luas_km2'] = (a / 1e6).round(3)
        kol = {f'ADM{lv}_EN': 'desa_kel' if lv == 4 else 'kecamatan', f'ADM{lv}_PCODE': 'kode_bps', f'ADM{lv - 1}_EN': 'kecamatan' if lv == 4 else 'kabkota',
               f'ADM{lv - 1}_PCODE': 'kode_induk', 'ADM2_EN': 'kabkota', 'ADM1_EN': 'provinsi'}
        keep = {c: n for c, n in kol.items() if c in g.columns}
        g = g[list(keep) + ['luas_km2', 'geometry']].rename(columns=keep)
        g = g.loc[:, ~g.columns.duplicated()]
        # penduduk COD-PS
        if siap6('Penduduk BPS') and 'kode_bps' in g.columns:
            fc = P(F6, 'bps_ps', f'adm{lv}.csv')
            if os.path.exists(fc):
                ps = pd.read_csv(fc, low_memory=False)
                pc_ = [c for c in ps.columns if c.endswith('_PCODE') and c.startswith(f'ADM{lv}')]
                if pc_:
                    tot = [c for c in ps.columns if re.fullmatch(r'(T_TL|TOTAL|POP|POPULATION|T)(_\d{4})?', c)]
                    lk = [c for c in ps.columns if re.fullmatch(r'M_TL(_\d{4})?', c)]; pr = [c for c in ps.columns if re.fullmatch(r'F_TL(_\d{4})?', c)]
                    m = ps[[pc_[0]] + tot[:1] + lk[:1] + pr[:1]].rename(columns={pc_[0]: 'kode_bps'})
                    m.columns = ['kode_bps'] + (['penduduk'] if tot else []) + (['laki_laki'] if lk else []) + (['perempuan'] if pr else [])
                    for c in m.columns[1:]: m[c] = pd.to_numeric(m[c], errors='coerce')
                    g = g.merge(m, on='kode_bps', how='left')
                    if 'penduduk' in g.columns: g['kepadatan_per_km2'] = (g.penduduk / g.luas_km2.clip(lower=0.001)).round(1)
                    D.src_ps = True
        out[lv] = g
    if not out: D.prod.lewati('Batas BPS', 'tidak ada poligon BPS di wilayah ini'); return
    if 4 in out:
        cak = out[4].luas_km2.sum() * 1e6 / max(luas_wil, 1)
        cat = f'Cakupan: luas desa/kelurahan BPS = {cak * 100:.0f}% luas kab/kota versi Rupabumi. Batas BPS tahun 2020; desa/kelurahan hasil pemekaran sesudahnya belum ada.'
    else: cat = 'Batas BPS tahun 2020.'
    src = ['bps_ab'] + (['bps_ps'] if getattr(D, 'src_ps', False) else [])
    tulis_vek(W, 'batas_bps', 'batas_kecamatan_desa_bps', {'kecamatan_bps': out.get(3), 'desa_kelurahan_bps': out.get(4)},
              'Batas kecamatan dan desa/kelurahan BPS 2020' + (', dengan jumlah penduduk dan kepadatan' if len(src) > 1 else ''),
              'Poligon COD-AB BPS dipilih bila titik dalamnya berada di kab/kota ini, lalu dihitung luasnya (km2, proyeksi luas sama). Penduduk dari tabel COD-PS BPS digabung lewat kode wilayah BPS (P-code).',
              src, catatan=cat)
    if 4 in out:
        s = out[4].drop(columns='geometry')
        W.csv('batas_bps', 'daftar_desa_kelurahan_bps', s, 'Daftar desa/kelurahan BPS dengan kode, luas, dan penduduk', 'Atribut lapisan desa/kelurahan BPS tanpa geometri.', src)

JENIS_FAS = [  # (lapisan, judul, kategori Overture, pola nama)
 ('sekolah_tk_paud', 'TK dan PAUD', {'preschool', 'kindergarten', 'child_care_and_day_care'}, r'^(tk|paud|ra|kb)\b|taman kanak'),
 ('sekolah_sd_mi', 'SD dan MI', {'elementary_school'}, r'^(sd|sdn|sdit|sdi|mi|min|mis)\b|sekolah dasar|madrasah ibtidaiyah'),
 ('sekolah_smp_mts', 'SMP dan MTs', {'middle_school'}, r'^(smp|smpn|smpit|mts|mtsn|mtss)\b|sekolah menengah pertama|madrasah tsanawiyah'),
 ('sekolah_sma_smk_ma', 'SMA, SMK, dan MA', {'high_school'}, r'^(sma|sman|smk|smkn|ma|man|mas|smait)\b|sekolah menengah (atas|kejuruan)|madrasah aliyah'),
 ('perguruan_tinggi', 'Perguruan tinggi', {'college_university'}, r'universitas|institut|sekolah tinggi|politeknik|akademi|stikes|stie|stai'),
 ('pesantren', 'Pondok pesantren', set(), r'pondok pesantren|^ponpes\b|^pp\b'),
 ('puskesmas', 'Puskesmas dan pustu', set(), r'puskesmas|pustu|puskesdes|polindes|poskesdes'),
 ('rumah_sakit', 'Rumah sakit', {'hospital'}, r'^(rs|rsu|rsud|rsia|rsup)\b|rumah sakit'),
 ('klinik', 'Klinik dan praktik dokter', {'clinic', 'primary_care_or_general_clinic', 'dental_clinic', 'pediatric_clinic', 'health_care', 'specialized_health_care', 'medical_center'}, r'^klinik\b'),
 ('apotek', 'Apotek', {'pharmacy_and_drug_store', 'pharmacy'}, r'^apotek|^apotik'),
 ('pasar', 'Pasar', {'market', 'farmers_market', 'public_market'}, r'^pasar\b'),
 ('masjid_musala', 'Masjid dan musala', {'muslim_place_of_worship', 'mosque'}, r'^(masjid|mesjid|musala|mushola|musholla|langgar|surau)\b'),
 ('gereja', 'Gereja', {'christian_place_of_worship', 'church'}, r'^gereja\b'),
 ('pura', 'Pura', {'hindu_place_of_worship', 'hindu_temple'}, r'^pura\b'),
 ('vihara_klenteng', 'Vihara dan klenteng', {'buddhist_place_of_worship', 'buddhist_temple', 'chinese_temple'}, r'^(vihara|wihara|klenteng|kelenteng|litang)\b'),
 ('kantor_desa_kelurahan', 'Kantor desa dan kelurahan', set(), r'kantor (desa|kelurahan|lurah|kepala desa)|balai desa'),
 ('kantor_pemerintahan', 'Kantor pemerintahan lain', {'government_office', 'government_department', 'town_hall', 'community_and_government'}, r'^kantor (camat|bupati|walikota|dinas|badan)|^dinas\b|^bappeda'),
 ('kantor_polisi', 'Kantor polisi', {'police_station'}, r'^(polsek|polres|polda|pos polisi)\b'),
 ('pemadam_kebakaran', 'Pemadam kebakaran', {'fire_station'}, r'pemadam kebakaran|damkar'),
 ('kantor_pos', 'Kantor pos', {'post_office'}, r'^kantor pos\b'),
 ('bank', 'Bank', {'bank', 'banks', 'bank_credit_union'}, r'^bank\b'),
 ('spbu', 'SPBU', {'gas_station', 'fueling_station'}, r'^spbu\b|pertamina'),
]
def p6_fasilitas(D, W):
    g = baca_bbox(P(CFG['CACHE'], 'ov_places.parquet'), D.poly.bounds, ['id', 'names', 'basic_category', 'taxonomy', 'confidence', 'operating_status', 'addresses', 'geometry', 'bbox'])
    if len(g): g = r.potong_v(g, D.poly)
    if not len(g): D.prod.lewati('Fasilitas per jenis', 'tidak ada titik fasilitas'); return
    g = g[g.operating_status.isna() | (g.operating_status != 'permanently_closed')].copy()
    g['nama'] = g.names.map(r.nama); nm = g.nama.fillna('').str.lower().str.strip()
    alt = g.taxonomy.map(lambda t: set(t['alternates']) if t is not None and t.get('alternates') is not None else set())
    kat = g.basic_category.fillna('')
    g['alamat'] = g.addresses.map(lambda a: a[0]['freeform'] if a is not None and len(a) else None)
    lay = {}; sudah = np.zeros(len(g), bool); rows = []
    for L, judul, kats, pola in JENIS_FAS:
        m_nama = nm.str.contains(pola, regex=True) if pola else False
        m_kat = kat.isin(kats) | alt.map(lambda s: bool(s & kats)) if kats else False
        m = (m_nama | m_kat) & ~sudah if L != 'pesantren' else m_nama
        s = g[np.asarray(m)]
        if len(s):
            lay[L] = s[['id', 'nama', 'basic_category', 'alamat', 'confidence', 'geometry']].rename(columns={'id': 'id_overture', 'basic_category': 'kategori', 'confidence': 'keyakinan'})
            rows.append(dict(jenis=judul, jumlah=len(s)))
        sudah |= np.asarray(m)
    if not lay: D.prod.lewati('Fasilitas per jenis', 'tidak ada fasilitas yang cocok'); return
    tulis_vek(W, 'fasilitas_per_jenis', 'fasilitas_per_jenis', lay, 'Fasilitas umum per jenis (satu lapisan per jenis)',
              'Titik Overture Places dipilah per jenis dari kategori dan pola nama (misalnya SD/MI, SMP/MTs, SMA/SMK/MA dari awalan nama). Titik yang sudah tutup permanen dibuang.',
              ['poi', 'osm'], catatan='Kelengkapan mengikuti data Overture/OSM dan bisa kurang di daerah terpencil; jenjang sekolah ditebak dari nama bila kategorinya umum.')
    st = pd.DataFrame(rows)
    W.csv('fasilitas_per_jenis', 'jumlah_fasilitas_per_jenis', st, 'Jumlah fasilitas per jenis di wilayah ini', 'Hitungan titik per lapisan.', ['poi', 'osm'])

def p6_transportasi(D, W):
    b = D.poly.bounds; lay = {}
    pl = baca_bbox(P(CFG['CACHE'], 'ov_places.parquet'), b, ['id', 'names', 'basic_category', 'geometry', 'bbox'])
    if len(pl): pl = r.potong_v(pl, D.poly); pl['nama'] = pl.names.map(r.nama)
    inf = baca_bbox(P(CFG['CACHE'], 'ov_infra.parquet'), b, ['id', 'names', 'subtype', 'class', 'geometry', 'bbox'])
    if len(inf): inf = r.potong_v(inf, D.poly); inf['nama'] = inf.names.map(r.nama)
    def ambil_pl(kats, pola=None):
        if not len(pl): return None
        m = pl.basic_category.isin(kats)
        if pola: m |= pl.nama.fillna('').str.lower().str.contains(pola, regex=True)
        s = pl[m]; return s[['id', 'nama', 'basic_category', 'geometry']].rename(columns={'id': 'id_overture', 'basic_category': 'kategori'}) if len(s) else None
    def ambil_inf(sub, kelas=None):
        if not len(inf): return None
        m = inf.subtype.isin(sub) if kelas is None else inf.subtype.isin(sub) & inf['class'].isin(kelas)
        s = inf[m]; return s[['id', 'nama', 'subtype', 'class', 'geometry']].rename(columns={'id': 'id_overture', 'subtype': 'tipe', 'class': 'kelas'}) if len(s) else None
    a = [x for x in [ambil_pl({'airport', 'air_transport_facility_or_service'}, r'^bandara|bandar udara|airport'),
                     ambil_inf({'airport'}, {'aerodrome', 'runway', 'airport', 'terminal'})] if x is not None]
    if a: lay['bandara_landasan'] = gpd.GeoDataFrame(pd.concat(a, ignore_index=True), crs=4326)
    s = ambil_inf({'airport'}, {'helipad'})
    if s is not None: lay['helipad'] = s
    p = [x for x in [ambil_pl({'ferry_service', 'ferry_terminal', 'port', 'marina', 'harbor'}, r'^pelabuhan|dermaga|^tpi\b|pelabuhan perikanan'), ambil_inf({'pier'})] if x is not None]
    if p: lay['pelabuhan_dermaga'] = gpd.GeoDataFrame(pd.concat(p, ignore_index=True), crs=4326)
    for L, kats, pola in [('terminal_bus', {'bus_station', 'bus_terminal'}, r'^terminal\b'), ('stasiun_kereta', {'train_station', 'railway_station'}, r'^stasiun\b')]:
        s = ambil_pl(kats, pola)
        if s is not None: lay[L] = s
    s = ambil_inf({'transit'}, {'railway_station'})
    if s is not None: lay['stasiun_kereta'] = gpd.GeoDataFrame(pd.concat([lay.get('stasiun_kereta', s.iloc[0:0]), s], ignore_index=True), crs=4326)
    s = ambil_inf({'transit'}, {'bus_stop', 'stop_position', 'platform'})
    if s is not None: lay['halte_tempat_henti'] = s
    s = ambil_inf({'bridge'})
    if s is not None: lay['jembatan'] = s
    if not lay: D.prod.lewati('Transportasi', 'tidak ada objek transportasi'); return
    tulis_vek(W, 'transportasi', 'transportasi', lay, 'Simpul transportasi: bandara, pelabuhan/dermaga, terminal, stasiun, halte, jembatan',
              'Titik Overture Places dan objek infrastruktur Overture (dari OSM) dipilah per jenis.', ['poi', 'osm'],
              catatan='Kelengkapan mengikuti data OSM/Overture.')
    W.csv('transportasi', 'jumlah_objek_transportasi', pd.DataFrame([dict(jenis=k, jumlah=len(v)) for k, v in lay.items()]), 'Jumlah objek transportasi per jenis', 'Hitungan objek per lapisan.', ['poi', 'osm'])

KAWASAN = [('kawasan_industri', {'developed': {'industrial'}}), ('kawasan_perdagangan', {'developed': {'commercial', 'retail'}}),
           ('kawasan_permukiman', {'residential': None}), ('kawasan_pertanian_perkebunan', {'agriculture': None, 'horticulture': None}),
           ('kawasan_militer', {'military': None}), ('pemakaman', {'cemetery': None}), ('kawasan_pendidikan', {'education': None}),
           ('kawasan_kesehatan', {'medical': None}), ('taman_rekreasi', {'park': None, 'recreation': None}), ('kawasan_konservasi_osm', {'protected': None})]
def p6_kawasan(D, W):
    g = baca_bbox(P(CFG['CACHE'], 'ov_landuse.parquet'), D.poly.bounds, ['id', 'names', 'subtype', 'class', 'geometry', 'bbox'])
    if len(g): g = r.potong_v(g, D.poly)
    g = g[g.geom_type.isin(['Polygon', 'MultiPolygon'])] if len(g) else g
    if not len(g): D.prod.lewati('Kawasan OSM', 'tidak ada poligon penggunaan lahan OSM'); return
    g['nama'] = g.names.map(r.nama); g['luas_ha'] = (g.to_crs(6933).area / 1e4).round(3)
    lay, rows = {}, []
    for L, aturan in KAWASAN:
        m = np.zeros(len(g), bool)
        for sub, kel in aturan.items(): m |= ((g.subtype == sub) & (g['class'].isin(kel) if kel else True)).values
        s = g[m]
        if len(s):
            lay[L] = s[['id', 'nama', 'subtype', 'class', 'luas_ha', 'geometry']].rename(columns={'id': 'id_overture', 'subtype': 'tipe', 'class': 'kelas'})
            rows.append(dict(kawasan=L, jumlah_poligon=len(s), luas_ha=round(float(s.luas_ha.sum()), 2)))
    if not lay: D.prod.lewati('Kawasan OSM', 'tidak ada kawasan yang cocok'); return
    tulis_vek(W, 'kawasan_osm', 'kawasan_osm', lay, 'Kawasan per jenis dari OpenStreetMap (industri, perdagangan, permukiman, pertanian/perkebunan, dll.)',
              'Poligon penggunaan lahan Overture (dari OSM) dipilah per jenis dan dihitung luasnya.', ['osm'],
              catatan='Bukan peta pola ruang/RTRW resmi. Kelengkapan mengikuti pemetaan OSM.')
    W.csv('kawasan_osm', 'luas_kawasan_osm', pd.DataFrame(rows), 'Jumlah dan luas kawasan per jenis (ha)', 'Jumlah luas poligon per lapisan.', ['osm'])

def p6_kodepos(D, W):
    if not siap6('Kode pos'): D.prod.lewati('Kode pos', 'sumber nasional belum siap'); return
    df = pd.read_csv(P(F6, 'kodepos', 'kodepos_id.csv'), dtype=str)
    df['lat'] = pd.to_numeric(df.lat, errors='coerce'); df['lon'] = pd.to_numeric(df.lon, errors='coerce'); df = df.dropna(subset=['lat', 'lon'])
    b = D.poly.bounds; df = df[(df.lon >= b[0]) & (df.lon <= b[2]) & (df.lat >= b[1]) & (df.lat <= b[3])]
    if not len(df): D.prod.lewati('Kode pos', 'tidak ada titik kode pos'); return
    g = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df.lon, df.lat), crs=4326); g = g[g.within(D.poly)]
    if not len(g): D.prod.lewati('Kode pos', 'tidak ada titik kode pos di dalam wilayah'); return
    g = g[['kode_pos', 'nama_tempat', 'adm1', 'adm2', 'adm3', 'akurasi', 'geometry']].rename(columns={'nama_tempat': 'nama_tempat', 'adm1': 'provinsi_gn', 'adm2': 'kabkota_gn', 'adm3': 'kecamatan_gn'})
    tulis_vek(W, 'kode_pos', 'kode_pos', {'kode_pos': g}, 'Titik kode pos', 'Titik kode pos GeoNames (perkiraan lokasi tempat), dipotong batas wilayah.', ['geon'],
              catatan='Titik mewakili lokasi tempat, bukan batas wilayah kode pos.')

def p6_gambut(D, W):
    if not siap6('PEATMAP'): D.prod.lewati('Gambut', 'sumber nasional belum siap'); return
    g = pyogrio.read_dataframe(P(F6, 'peat', 'gambut_indonesia.gpkg'), layer='gambut', bbox=D.poly.bounds)
    if len(g): g = r.potong_v(g, D.poly)
    g = g[g.geom_type.isin(['Polygon', 'MultiPolygon'])] if len(g) else g
    if not len(g): D.prod.lewati('Gambut', 'tidak ada gambut di wilayah ini menurut PEATMAP'); return
    g['luas_ha'] = (g.to_crs(6933).area / 1e4).round(2)
    tulis_vek(W, 'gambut', 'sebaran_gambut_peatmap', {'gambut': g[['sumber_peta', 'luas_ha', 'geometry']]}, 'Sebaran lahan gambut',
              'Poligon PEATMAP (gabungan peta gambut terbaik yang tersedia per kawasan) dipotong batas wilayah.', ['peat'],
              catatan='Skala tinjau. Bukan peta Kesatuan Hidrologis Gambut resmi.')

def p6_laut(D, W):
    if not getattr(D, 'pesisir', True): return
    buf = shapely.buffer(D.poly, 0.45)              # perairan sekitar wilayah (~50 km)
    for nm, fn, kode, judul, sat in [('SST', 'sst_oisst_1991_2020.tif', 'sst', 'Suhu permukaan laut rata-rata 1991-2020', 'derajat C'),
                                     ('Klorofil-a', 'klorofil_a_2003_2022.tif', 'chl', 'Klorofil-a permukaan laut rata-rata 2003-2022', 'mg/m3')]:
        if not siap6(nm): D.prod.lewati(judul, 'sumber nasional belum siap'); continue
        src = P(F6, 'laut', fn)
        with rasterio.open(src) as s:
            res = abs(s.transform.a)
            G = f4.grid_wilayah(buf, res, 0.0); M = f4.M_untuk(buf, G)
            arrs = []
            for i in range(1, 14):
                a, n = f4.mosaik([src], G, 'near', band=i)
                arrs.append(np.where(M, a, np.nan).astype('float32'))
        if not np.isfinite(arrs[0]).any(): D.prod.lewati(judul, 'tidak ada nilai di perairan sekitar wilayah'); continue
        W.tif('laut', f'{kode}_rata_tahunan_dan_bulanan', arrs, 'float32', -9999, f'{judul} ({sat}): band 1 rata-rata setahun, band 2-13 Januari-Desember',
              f'Dipotong untuk perairan dalam radius sekitar 50 km dari batas wilayah. Resolusi asli {res:.3f} derajat.', [kode], G=G, M=M, presisi=3)

MUSIM = [('DJF', 'Desember-Februari', 2), ('MAM', 'Maret-Mei', 5), ('JJA', 'Juni-Agustus', 8), ('SON', 'September-November', 11)]
def p6_hujan(D, W):
    if not siap6('CHIRPS bulanan'): D.prod.lewati('Hujan bulanan lengkap', 'sumber nasional belum siap'); return
    src = P(F6, 'chirps', 'chirps_bulanan_v2.tif')
    with rasterio.open(src) as s: desc = list(s.descriptions); res = abs(s.transform.a)
    G = f4.grid_wilayah(D.poly, res, res); M = f4.M_untuk(D.poly, G)
    if not M.any(): M = np.ones(G.shape, bool)      # kab/kota sangat kecil: pakai semua sel yang tersentuh
    A = np.stack([f4.mosaik([src], G, 'near', band=i + 1)[0] for i in range(len(desc))]).astype('float32'); A[A < 0] = np.nan
    th = np.array([int(x[:4]) for x in desc]); bl = np.array([int(x[5:7]) for x in desc])
    lengkap = sorted(t for t in set(th) if (th == t).sum() == 12)
    if len(lengkap) < 10: D.prod.lewati('Hujan bulanan lengkap', 'tahun lengkap kurang dari 10'); return
    t1 = lengkap[-1]; t0 = max(lengkap[0], t1 - 29); sel = (th >= t0) & (th <= t1)
    W.tif('hujan_bulanan_lengkap', f'curah_hujan_bulanan_{t0}_{t1}', list(A[sel]), 'float32', -9999, f'Curah hujan bulanan {t0}-{t1} (mm per bulan, satu band per bulan)',
          'CHIRPS v2.0 bulanan 0,05 derajat dipotong batas wilayah (semua sel yang tersentuh).', ['chirpsm'], desc=[d for d, k in zip(desc, sel) if k], G=G, M=M, presisi=1)
    clim = [np.nanmean(A[sel & (bl == m)], axis=0) for m in range(1, 13)]
    W.tif('hujan_bulanan_lengkap', f'curah_hujan_rata_bulanan_{t0}_{t1}', clim, 'float32', -9999, f'Rata-rata curah hujan tiap bulan {t0}-{t1} (mm, band 1-12 Januari-Desember)',
          'Rata-rata 30 tahun per bulan kalender.', ['chirpsm'], desc=f3.NAMA_BULAN, G=G, M=M, presisi=1)
    W.tif('hujan_bulanan_lengkap', f'curah_hujan_rata_tahunan_{t0}_{t1}', [np.nansum(clim, axis=0)], 'float32', -9999, f'Rata-rata curah hujan tahunan {t0}-{t1} (mm/tahun)',
          'Jumlah 12 rata-rata bulanan.', ['chirpsm'], G=G, M=M, presisi=1)
    # SPI-3 sederhana (sebaran gamma) per musim: frekuensi musim kering (SPI-3 <= -1)
    from scipy import stats
    S3 = np.full_like(A, np.nan)
    for i in range(2, len(A)): S3[i] = A[i - 2:i + 1].sum(axis=0)
    frek = []; rows = []
    for kode, nmm, bakhir in MUSIM:
        idx = [i for i in range(len(A)) if bl[i] == bakhir and sel[i] and np.isfinite(S3[i]).any()]
        X = S3[idx]; spi = np.full_like(X, np.nan)
        for (r_, c_) in zip(*np.where(M)):
            x = X[:, r_, c_]; ok = np.isfinite(x)
            if ok.sum() < 10: continue
            xp = x[ok & (x > 0)]; q = (x[ok] <= 0).mean()
            if len(xp) < 8: continue
            try:
                a_, _, sc = stats.gamma.fit(xp, floc=0)
                cdf = q + (1 - q) * stats.gamma.cdf(np.maximum(x[ok], 0), a_, scale=sc)
                spi[ok, r_, c_] = stats.norm.ppf(np.clip(cdf, 1e-6, 1 - 1e-6))
            except Exception: pass
        fk = (np.nansum(spi <= -1, axis=0) / np.maximum(np.isfinite(spi).sum(axis=0), 1) * 100).astype('float32'); fk[~M] = np.nan
        frek.append(fk)
        ak = spi[-1] if len(spi) else np.full(G.shape, np.nan)
        rows.append(dict(musim=f'{kode} ({nmm})', tahun_terakhir=int(th[idx[-1]]) if idx else None,
                         frekuensi_musim_kering_persen=round(float(np.nanmean(fk[M])), 1) if np.isfinite(fk[M]).any() else None,
                         spi3_terakhir_rata=round(float(np.nanmean(ak[M])), 2) if np.isfinite(ak[M]).any() else None))
    W.tif('hujan_bulanan_lengkap', 'frekuensi_kekeringan_per_musim_spi3', frek, 'float32', -9999,
          f'Frekuensi musim kering per musim {t0}-{t1} (% tahun dengan SPI-3 <= -1), band 1-4: DJF, MAM, JJA, SON',
          'SPI-3 dihitung per sel dari jumlah hujan 3 bulan yang dicocokkan ke sebaran gamma (McKee dkk. 1993), lalu dihitung persentase tahun dengan SPI-3 <= -1 (kering sedang atau lebih).',
          ['chirpsm'], 'McKee, T. B., Doesken, N. J. dan Kleist, J. 1993. The relationship of drought frequency and duration to time scales. 8th Conference on Applied Climatology.',
          desc=[k for k, _, _ in MUSIM], G=G, M=M, presisi=1)
    W.csv('hujan_bulanan_lengkap', 'ringkasan_kekeringan_per_musim', pd.DataFrame(rows), 'Ringkasan kekeringan per musim (SPI-3)', 'Rata-rata wilayah.', ['chirpsm'])
    D.hapus_lama = [f'curah_hujan_chirps_{k}_' for k in ('bulanan', 'rata_bulanan', 'rata_tahunan')]

def hapus_chirps_lama(rel, slug_):
    """Zip CHIRPS bulanan lama (periode terpotong) di Drive diganti paket fase 6; hapus supaya tidak membingungkan."""
    rem = os.environ.get('REMOTE')
    if not rem or not shutil.which('rclone'): return
    import subprocess
    try:
        ls = subprocess.run(['rclone', 'lsf', f'{rem}/{rel}', '--files-only', '--include', f'rupabumi_{slug_}_curah_hujan_chirps_*.zip'], capture_output=True, text=True, timeout=300).stdout.split()
        for f in ls:
            if re.search(r'_(bulanan|rata_bulanan|rata_tahunan)_(\d{4})_(\d{4})\.zip$', f):
                a, b = map(int, re.search(r'_(\d{4})_(\d{4})\.zip$', f).groups())
                if b - a < 20:
                    subprocess.run(['rclone', 'deletefile', f'{rem}/{rel}/{f}'], timeout=300); log('   hapus zip CHIRPS lama yang terpotong:', f)
    except Exception as e: log('   hapus CHIRPS lama gagal:', repr(e)[:100])

def selesai6(dst):
    f = P(dst, 'SELESAI_FASE6.txt')
    if not os.path.exists(f): return False
    for l in open(f, encoding='utf-8'):
        if l.startswith('tahap: ') and not set(VERSI6) <= set(l[7:].strip()): return False
        if l.startswith('sumber: '):
            ada = set(x for x in l[8:].strip().split('|') if x)
            return {k for k, v in STATUS6.items() if v == 'siap'} <= ada
    return False
def olah6_wilayah(poly, slug_, rel, nama):
    dst = P(CFG['OUT'], rel)
    if selesai6(dst): log('lewati fase 6 (sudah)', nama); return
    t0 = time.time(); log('fase 6 mulai', nama)
    od = P(CFG['WORK'], 'f6out', slug_); shutil.rmtree(od, ignore_errors=True)
    D = type('D6', (), {})(); D.poly = shapely.make_valid(poly); D.slug = slug_; D.prod = prod = f3.Produk()
    W = f3.Penulis(od, None, None, prod)
    for nm, fn in [('batas BPS', p6_batas), ('fasilitas', p6_fasilitas), ('transportasi', p6_transportasi), ('kawasan', p6_kawasan),
                   ('kode pos', p6_kodepos), ('gambut', p6_gambut), ('laut', p6_laut), ('hujan', p6_hujan)]:
        t1 = time.time()
        try: fn(D, W)
        except Exception as e: prod.lewati(nm, 'galat: ' + repr(e)[:150]); log('  GALAT', nm, repr(e)[:200]); traceback.print_exc()
        log(f'  {nm} {time.time() - t1:.0f} dtk'); gc.collect()
    for k, v in STATUS6.items():
        if str(v).startswith('gagal'): prod.lewati(k, 'sumber nasional gagal diunduh pada putaran ini')
    z = f3.kemas3(od, dst, nama, f'rupabumi_{slug_}', prod, grup_daftar=GRUP6, kepala='DATA TAMBAHAN (FASE 6)', label=LABEL6, sisip='f6_')
    open(P(dst, 'SELESAI_FASE6.txt'), 'w').write(f'{datetime.datetime.now().isoformat()}\n' + '\n'.join(z) + '\n' +
                                                 '\n'.join(f'dilewati: {t} - {a}' for t, a in prod.dilewati) + f'\ntahap: {VERSI6}\nsumber: ' + '|'.join(sorted(k for k, v in STATUS6.items() if v == 'siap')) + '\n')
    if any('hujan_bulanan_lengkap' in x for x in z): hapus_chirps_lama(rel, slug_)
    shutil.rmtree(od, ignore_errors=True); gc.collect()
    log(f'fase 6 selesai {nama}: {len(z)} zip, {len(prod.daftar)} produk, {time.time() - t0:.0f} dtk')
def jalankan_fase6(provinsi='semua', kabkota=None):
    muat_status6(); B = P(CFG['CACHE'], 'batas_dasar.gpkg')
    prov = gpd.read_file(B, layer='provinsi').sort_values('kode_prov'); kab = gpd.read_file(B, layer='kabkota')
    if provinsi != 'semua': prov = prov[prov.kode_prov.isin([str(x) for x in provinsi])]
    gagal = []
    for _, p in prov.iterrows():
        ks = kab[kab.kode_prov == p.kode_prov]
        if kabkota: ks = ks[ks.slug.isin(kabkota)]
        for _, k in ks.iterrows():
            rel = P('paket', 'kabkota', p.slug, k.slug); d = P(CFG['OUT'], rel)
            if selesai6(d) or not os.path.exists(P(d, 'SELESAI_FASE3.txt')): continue
            try: olah6_wilayah(k.geometry, k.slug, rel, f'{k.nama}, {p.nama}')
            except Exception as e: log('GAGAL fase 6', k.nama, repr(e)[:300]); gagal.append(k.nama); traceback.print_exc()
    log('FASE 6 SELESAI. Gagal:', gagal if gagal else 'tidak ada'); return gagal
