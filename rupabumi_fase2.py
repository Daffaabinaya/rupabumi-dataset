# RUPABUMI FASE 2: tema tambahan untuk semua provinsi dan kab/kota.
# Dijalankan dari sel Fase 2 notebook (exec) setelah sel utama. Memakai modul r (rupabumi_dataset) yang sudah diimpor.
# Sumber (semua lisensi terbuka, dicek di halaman sumber):
#   CHIRPS v2.0 curah hujan (domain publik/CC0), SoilGrids 2.0 (CC BY 4.0), NASA FIRMS titik panas (data NASA, wajib sitasi),
#   USGS ComCat gempa (domain publik), GEM Global Active Faults (CC BY-SA 4.0), Global Mangrove Watch v3 2020 (CC BY 4.0),
#   WorldPop 2020 100 m (CC BY 4.0), JRC CEMS-GloFAS bahaya banjir sungai v2.1 (ODbL 1.0).
# Sentinel-2: ESA WorldCover S2 median composite 2021 (CC BY 4.0), hanya paket kab/kota, berhenti bila sisa Drive < 80 GB.
# Tidak menulis nama atau email akun ke file mana pun. Wilayah dengan SELESAI_FASE2.txt dilewati (bisa dilanjutkan).
import os, re, io, gc, time, glob, json, shutil, zipfile, datetime, traceback, inspect, urllib.request
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd, geopandas as gpd, shapely, pyogrio, rasterio
from rasterio.vrt import WarpedVRT
from rasterio.enums import Resampling
from rasterio.windows import Window
from rasterio.transform import from_origin
import rupabumi_dataset as r

P, log, CFG = r.P, r.log, r.CFG
os.environ.update(CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif,.vrt,.ovr,.gz', GDAL_HTTP_MAX_RETRY='5', GDAL_HTTP_RETRY_DELAY='3',
                  GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR', VSI_CACHE='TRUE', GDAL_HTTP_TIMEOUT='120')
F2 = P(CFG['CACHE'], 'fase2'); os.makedirs(F2, exist_ok=True)
BOX = [94.5, -11.5, 141.5, 6.5]
UA = {'User-Agent': 'rupabumi-dataset/1.0 (python-urllib)'}
TAHUN_INI = datetime.date.today().year
STATUS = {}  # status tiap sumber, ditulis ke log dan ke katalog

def ambil(url, tries=3, timeout=300):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as s: return s.read()
        except urllib.error.HTTPError as e:
            if e.code == 404: raise
            err = e
        except Exception as e: err = e
        time.sleep(4 * (i + 1))
    raise err
def unduh(url, out, tries=3, timeout=600):
    if os.path.exists(out) and os.path.getsize(out) > 0: return out
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as s, open(out + '.part', 'wb') as d:
                shutil.copyfileobj(s, d, 1 << 20)
            os.replace(out + '.part', out); return out
        except urllib.error.HTTPError as e:
            if e.code == 404: raise
            err = e
        except Exception as e: err = e
        time.sleep(5 * (i + 1))
    raise err

def tulis_tif(out, arrs, t, nodata, dtype, desc=None):
    a0 = arrs[0]
    prof = dict(r.PROF, height=a0.shape[0], width=a0.shape[1], count=len(arrs), dtype=dtype, crs='EPSG:4326', transform=t, nodata=nodata,
                predictor=3 if dtype.startswith('float') else 2)
    with rasterio.open(out, 'w', **prof) as d:
        for i, a in enumerate(arrs, 1):
            d.write(a.astype(dtype), i)
            if desc: d.set_band_description(i, desc[i - 1])
def salin_desc(src, out):
    try:
        with rasterio.open(src) as s: dsc = s.descriptions
        if any(dsc):
            with rasterio.open(out, 'r+') as d:
                for i, x in enumerate(dsc, 1):
                    if x: d.set_band_description(i, x)
    except Exception: pass
def potong_kasar(src, geom, out, nodata):
    """Untuk grid kasar (CHIRPS ~5 km): ambil semua piksel yang tersentuh wilayah, supaya kab/kota kecil tetap punya nilai."""
    from rasterio.mask import mask as _mask
    with rasterio.open(src) as s:
        try: a, t = _mask(s, [geom], crop=True, all_touched=True, nodata=nodata)
        except ValueError: return False
        p = s.profile.copy(); dsc = s.descriptions
    p.update(height=a.shape[1], width=a.shape[2], transform=t, **{k: v for k, v in r.PROF.items() if k != 'driver'})
    with rasterio.open(out, 'w', **p) as d:
        d.write(a)
        for i, x in enumerate(dsc, 1):
            if x: d.set_band_description(i, x)
    return True
def potong(src, geom, out, nodata, dtype, pred):
    ok = r.potong_r([src] if isinstance(src, str) else src, geom, out, nodata, dtype, pred)
    if ok and isinstance(src, str): salin_desc(src, out)
    return ok

# ---------------- CHIRPS (curah hujan) ----------------
CH_BASE = ['https://data.chc.ucsb.edu/products/CHIRPS-2.0', 'https://data.chc.ucsb.edu/products/CHIRPS/v2.0']
def _chirps_file(sub_tif, tmpdir):
    for b in CH_BASE:
        for ext in ('', '.gz'):
            f = P(tmpdir, os.path.basename(sub_tif) + ext)
            try: return unduh(f'{b}/{sub_tif}{ext}', f, tries=2, timeout=120)
            except Exception: pass
    return None
def _jendela(path):
    p = '/vsigzip/' + path if path.endswith('.gz') else path
    with rasterio.open(p) as s:
        r0, c0 = s.index(BOX[0], BOX[3]); r1, c1 = s.index(BOX[2], BOX[1])
        w = Window(c0, r0, c1 - c0, r1 - r0)
        a = s.read(1, window=w, boundless=True, fill_value=-9999).astype('float32'); t = s.window_transform(w); nd = s.nodata
    if nd is not None: a[a == nd] = -9999
    a[a < -1000] = -9999
    return a, t
def chirps():
    tA = P(F2, 'chirps_tahunan.tif'); tM = P(F2, 'chirps_bulanan.tif')
    if os.path.exists(tA) and os.path.exists(tM): return True
    tmp = P(CFG['WORK'], 'chirps'); os.makedirs(tmp, exist_ok=True)
    batas = time.time() + float(os.environ.get('CHIRPS_MENIT', '90')) * 60  # jatah waktu unduh CHIRPS
    hit = {'n': 0}
    def satu(sub):
        if time.time() > batas: return None
        f = _chirps_file(sub, tmp)
        hit['n'] += 1
        if hit['n'] % 25 == 0: log(f'  CHIRPS {hit["n"]} file diproses')
        if not f: return None
        try: return _jendela(f)
        finally: os.remove(f)
    yrs = list(range(1981, TAHUN_INI))
    with ThreadPoolExecutor(6) as ex: res = list(ex.map(lambda y: satu(f'global_annual/tifs/chirps-v2.0.{y}.tif'), yrs))
    A = [(y, x) for y, x in zip(yrs, res) if x is not None]
    if not A: raise IOError('CHIRPS tahunan tidak bisa diunduh')
    t = A[0][1][1]; yend = A[-1][0]
    tulis_tif(tA, [x[0] for _, x in A], t, -9999, 'float32', [str(y) for y, _ in A])
    ym = [(y, m) for y in range(yend - 29, yend + 1) for m in range(1, 13)]
    with ThreadPoolExecutor(8) as ex: res = list(ex.map(lambda q: satu(f'global_monthly/tifs/chirps-v2.0.{q[0]}.{q[1]:02d}.tif'), ym))
    M = [(q, x) for q, x in zip(ym, res) if x is not None]
    tulis_tif(tM, [x[0] for _, x in M], t, -9999, 'float32', [f'{y}-{m:02d}' for (y, m), _ in M])
    shutil.rmtree(tmp, ignore_errors=True)
    log('CHIRPS siap:', len(A), 'tahun,', len(M), 'bulan'); return True
def chirps_turunan(od, geom):
    """Dari potongan tahunan/bulanan wilayah, buat rata-rata tahunan dan rata-rata bulanan (normal 30 tahun)."""
    fa = P(od, '_ch_tahunan.tif'); fm = P(od, '_ch_bulanan.tif')
    if not potong_kasar(P(F2, 'chirps_tahunan.tif'), geom, fa, -9999): return
    potong_kasar(P(F2, 'chirps_bulanan.tif'), geom, fm, -9999)
    with rasterio.open(fa) as s:
        A = s.read().astype('float32'); A[A == -9999] = np.nan; t = s.transform; dA = s.descriptions
    y0, y1 = int(dA[0]), int(dA[-1])
    os.rename(fa, P(od, f'curah_hujan_chirps_tahunan_{y0}_{y1}.tif'))
    if os.path.exists(fm):
        with rasterio.open(fm) as s:
            M = s.read().astype('float32'); M[M == -9999] = np.nan; dM = s.descriptions
        a, b = dM[0][:4], dM[-1][:4]
        mon = np.array([int(x[5:7]) for x in dM])
        clim = [np.nanmean(M[mon == m], axis=0) for m in range(1, 13)]
        clim = [np.where(np.isnan(c), -9999, c) for c in clim]
        tulis_tif(P(od, f'curah_hujan_chirps_rata_bulanan_{a}_{b}.tif'), clim, t, -9999, 'float32',
                  ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni', 'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember'])
        yrs = np.array([int(x[:4]) for x in dA]); sel = (yrs >= int(a)) & (yrs <= int(b))
        mean = np.nanmean(A[sel], axis=0)
        tulis_tif(P(od, f'curah_hujan_chirps_rata_tahunan_{a}_{b}.tif'), [np.where(np.isnan(mean), -9999, mean)], t, -9999, 'float32', [f'rata-rata {a}-{b} (mm/tahun)'])
        os.rename(fm, P(od, f'curah_hujan_chirps_bulanan_{a}_{b}.tif'))
        del M
    del A; gc.collect()

# ---------------- SoilGrids (tanah) ----------------
SOIL = [('clay', 'liat'), ('sand', 'pasir'), ('silt', 'debu'), ('soc', 'karbon_organik'), ('phh2o', 'ph_h2o'), ('bdod', 'berat_isi'), ('nitrogen', 'nitrogen'), ('cec', 'ktk')]
DEPTH = ['0-5cm', '5-15cm', '15-30cm', '30-60cm', '60-100cm', '100-200cm']
SG = 'https://files.isric.org/soilgrids/latest/data/{p}/{p}_{d}_mean.vrt'
def _soil_baca(url, b, res=0.0025):
    W = int(np.ceil((b[2] - b[0]) / res)); H = int(np.ceil((b[3] - b[1]) / res)); tr = from_origin(b[0], b[3], res, res)
    for i in range(3):
        try:
            with rasterio.open('/vsicurl/' + url) as s:
                with WarpedVRT(s, crs='EPSG:4326', transform=tr, width=W, height=H, resampling=Resampling.nearest, src_nodata=-32768, nodata=-32768) as v:
                    return v.read(1), tr
        except Exception as e:
            err = e; time.sleep(5 * (i + 1))
    raise err
def soil_wilayah(od, geom):
    b = geom.bounds; b = [b[0] - 0.01, b[1] - 0.01, b[2] + 0.01, b[3] + 0.01]
    from rasterio.features import geometry_mask
    for p, nm in SOIL:
        out = P(od, f'tanah_soilgrids_{nm}.tif')
        with ThreadPoolExecutor(6) as ex: res = list(ex.map(lambda d: _soil_baca(SG.format(p=p, d=d), b), DEPTH))
        tr = res[0][1]; m = geometry_mask([geom], out_shape=res[0][0].shape, transform=tr, invert=True)
        arrs = [np.where(m, a, -32768).astype('int16') for a, _ in res]
        tulis_tif(out, arrs, tr, -32768, 'int16', [f'{d} (rata-rata)' for d in DEPTH])
        del res, arrs; gc.collect()

# ---------------- WorldPop ----------------
def worldpop():
    f = P(F2, 'worldpop_idn_2020_100m.tif')
    unduh('https://data.worldpop.org/GIS/Population/Global_2000_2020_Constrained/2020/BSGM/IDN/idn_ppp_2020_UNadj_constrained.tif', f)
    return True

# ---------------- JRC bahaya banjir ----------------
FL = 'https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/CEMS-GLOFAS/flood_hazard'
RPS = [10, 50, 100]
def banjir():
    for rp in RPS:
        d = P(F2, f'banjir_rp{rp}'); os.makedirs(d, exist_ok=True)
        if os.path.exists(P(d, 'SIAP')): continue
        html = ambil(f'{FL}/RP{rp}/').decode('utf-8', 'ignore')
        names = sorted(set(re.findall(rf'(ID\d+_([NS])(\d+)_([EW])(\d+)_RP{rp}_depth\.tif)', html)))
        n = 0
        for fn, ns, la, ew, lo in names:
            la = int(la) * (1 if ns == 'N' else -1); lo = int(lo) * (1 if ew == 'E' else -1)
            if not (-30 <= la <= 20 and 80 <= lo <= 150): continue
            url = f'{FL}/RP{rp}/{fn}'
            try:
                with rasterio.open('/vsicurl/' + url) as s: bb = s.bounds
            except Exception: continue
            if bb.left > BOX[2] or bb.right < BOX[0] or bb.bottom > BOX[3] or bb.top < BOX[1]: continue
            unduh(url, P(d, fn)); n += 1
        if n == 0: raise IOError(f'tidak ada ubin banjir RP{rp}')
        open(P(d, 'SIAP'), 'w').write(str(n))
    return True

# ---------------- vektor nasional ----------------
def firms():
    out = P(F2, 'firms.parquet')
    if os.path.exists(out): return True
    parts = []
    for sensor, y0, lab in [('modis', 2000, 'MODIS'), ('viirs-snpp', 2012, 'VIIRS S-NPP')]:
        for y in range(y0, TAHUN_INI + 1):
            df = None
            try: df = pd.read_csv(io.BytesIO(ambil(f'https://firms.modaps.eosdis.nasa.gov/data/country/{sensor}/{y}/{sensor}_{y}_Indonesia.csv')))
            except Exception:
                try:
                    zb = ambil(f'https://firms.modaps.eosdis.nasa.gov/data/country/zips/{sensor}_{y}_all_countries.zip', timeout=900)
                    with zipfile.ZipFile(io.BytesIO(zb)) as z:
                        nm = [n for n in z.namelist() if n.endswith('_Indonesia.csv')]
                        if nm: df = pd.read_csv(z.open(nm[0]))
                except Exception: pass
            if df is None or df.empty: continue
            b = 'brightness' if 'brightness' in df else 'bright_ti4'
            keep = {'latitude': 'lintang', 'longitude': 'bujur', 'acq_date': 'tanggal', 'acq_time': 'jam_utc', 'satellite': 'satelit', 'confidence': 'keyakinan',
                    'frp': 'frp_mw', 'daynight': 'siang_malam', 'type': 'tipe', b: 'suhu_kecerahan_k'}
            df = df[[c for c in keep if c in df]].rename(columns=keep); df['sensor'] = lab
            df['keyakinan'] = df['keyakinan'].astype(str)
            parts.append(df); log('FIRMS', lab, y, len(df), 'titik')
    if not parts: raise IOError('FIRMS tidak bisa diunduh')
    D = pd.concat(parts, ignore_index=True)
    for c in ['lintang', 'bujur', 'frp_mw', 'suhu_kecerahan_k']: D[c] = D[c].astype('float32')
    D.to_parquet(out, index=False); return True
def gempa():
    out = P(F2, 'gempa.parquet')
    if os.path.exists(out): return True
    rentang = [('1900-01-01', '1973-01-01')] + [(f'{y}-01-01', f'{y+1}-01-01') for y in range(1973, TAHUN_INI + 1)]
    parts = []
    for a, b in rentang:
        u = (f'https://earthquake.usgs.gov/fdsnws/event/1/query?format=csv&starttime={a}&endtime={b}&minlatitude={BOX[1]}&maxlatitude={BOX[3]}'
             f'&minlongitude={BOX[0]}&maxlongitude={BOX[2]}&minmagnitude=2.5&orderby=time-asc&limit=20000')
        try: parts.append(pd.read_csv(io.BytesIO(ambil(u))))
        except Exception as e: log('gempa lewati', a, repr(e)[:80])
    D = pd.concat(parts, ignore_index=True)
    D = D.rename(columns={'time': 'waktu_utc', 'latitude': 'lintang', 'longitude': 'bujur', 'depth': 'kedalaman_km', 'mag': 'magnitudo', 'magType': 'jenis_magnitudo',
                          'place': 'lokasi_usgs', 'type': 'jenis_kejadian', 'id': 'id_usgs'})
    D = D[['id_usgs', 'waktu_utc', 'lintang', 'bujur', 'kedalaman_km', 'magnitudo', 'jenis_magnitudo', 'lokasi_usgs', 'jenis_kejadian']].drop_duplicates('id_usgs')
    D.to_parquet(out, index=False); log('gempa siap', len(D)); return True
def sesar():
    out = P(F2, 'sesar.gpkg')
    if os.path.exists(out): return True
    for br in ['master', 'main']:
        try:
            f = unduh(f'https://raw.githubusercontent.com/GEMScienceTools/gem-global-active-faults/{br}/geojson/gem_active_faults_harmonized.geojson', P(F2, 'gem.geojson'))
            break
        except Exception: f = None
    if not f: raise IOError('GEM faults tidak bisa diunduh')
    g = gpd.read_file(f, bbox=tuple(BOX)); g = g.set_crs(4326, allow_override=True)
    g.to_file(out, driver='GPKG'); os.remove(f); log('sesar siap', len(g)); return True
def mangrove():
    out = P(F2, 'mangrove_2020.gpkg')
    if os.path.exists(out): return True
    z = unduh('https://zenodo.org/records/6894273/files/gmw_v3_2020_vec.zip?download=1', P(F2, 'gmw_v3_2020_vec.zip'))
    with zipfile.ZipFile(z) as zz: inner = [n for n in zz.namelist() if n.lower().endswith(('.shp', '.gpkg'))][0]
    g = pyogrio.read_dataframe(f'/vsizip/{z}/{inner}', bbox=tuple(BOX)).to_crs(4326)
    g = g[['geometry']].copy(); g['luas_ha'] = (g.to_crs(6933).area / 1e4).round(3)
    g.to_file(out, driver='GPKG'); os.remove(z); log('mangrove siap', len(g)); return True

def siapkan_fase2():
    st = P(F2, 'status_sumber.json')
    if os.environ.get('F2_HANYA_CACHE') == '1':
        # job provinsi: jangan mengunduh ulang data nasional, pakai cache dari job persiapan
        if os.path.exists(st): STATUS.update(json.load(open(st)))
        return STATUS
    for nm, fn in [('CHIRPS', chirps), ('WorldPop', worldpop), ('Banjir JRC', banjir), ('FIRMS', firms), ('Gempa USGS', gempa), ('Sesar GEM', sesar), ('Mangrove GMW', mangrove)]:
        log('mulai sumber:', nm)
        try: fn(); STATUS[nm] = 'siap'; log('sumber siap:', nm)
        except Exception as e: STATUS[nm] = 'gagal: ' + repr(e)[:150]; log('SUMBER GAGAL (dilewati):', nm, repr(e)[:200])
        json.dump(STATUS, open(st, 'w'), indent=1)
    try:
        _soil_baca(SG.format(p='phh2o', d='0-5cm'), [114.5, -3.5, 114.6, -3.4]); STATUS['SoilGrids'] = 'siap'
    except Exception as e: STATUS['SoilGrids'] = 'gagal: ' + repr(e)[:150]; log('SUMBER GAGAL (dilewati): SoilGrids', repr(e)[:200])
    json.dump(STATUS, open(P(F2, 'status_sumber.json'), 'w'), indent=1)
    return STATUS

# ---------------- data vektor dalam memori ----------------
VEK = {}
def muat_vektor():
    if os.path.exists(P(F2, 'firms.parquet')): VEK['firms'] = pd.read_parquet(P(F2, 'firms.parquet'))
    if os.path.exists(P(F2, 'gempa.parquet')): VEK['gempa'] = pd.read_parquet(P(F2, 'gempa.parquet'))
    if os.path.exists(P(F2, 'sesar.gpkg')): VEK['sesar'] = gpd.read_file(P(F2, 'sesar.gpkg'))
    if os.path.exists(P(F2, 'mangrove_2020.gpkg')): VEK['mangrove'] = gpd.read_file(P(F2, 'mangrove_2020.gpkg'))
def titik_dalam(df, poly):
    b = poly.bounds
    s = df[(df.bujur >= b[0]) & (df.bujur <= b[2]) & (df.lintang >= b[1]) & (df.lintang <= b[3])]
    if s.empty: return s
    return s[shapely.contains_xy(poly, s.bujur.values, s.lintang.values)]
def ke_gdf(df):
    return gpd.GeoDataFrame(df.reset_index(drop=True), geometry=gpd.points_from_xy(df.bujur, df.lintang), crs=4326)
def subset(V, poly):
    """Potong semua data vektor ke satu wilayah (dipakai untuk provinsi lalu kab/kota)."""
    shapely.prepare(poly); out = {}
    for k in ['firms', 'gempa']:
        if k in V: out[k] = titik_dalam(V[k], poly)
    for k in ['sesar', 'mangrove']:
        if k in V:
            b = poly.bounds; g = V[k].cx[b[0]:b[2], b[1]:b[3]]
            out[k] = r.potong_v(g, poly) if not g.empty else g
    return out
def vektor_f2(Vs, od, shp=False):
    if 'firms' in Vs and len(Vs['firms']):
        f = Vs['firms']; g = P(od, 'titik_panas_firms.gpkg')
        r.tulis(ke_gdf(f[f.sensor == 'MODIS']), g, 'titik_panas_modis', shp); r.tulis(ke_gdf(f[f.sensor != 'MODIS']), g, 'titik_panas_viirs', shp)
    if 'gempa' in Vs and len(Vs['gempa']): r.tulis(ke_gdf(Vs['gempa']), P(od, 'gempa_usgs.gpkg'), 'gempa_usgs', shp)
    if 'sesar' in Vs and len(Vs['sesar']): r.tulis(Vs['sesar'], P(od, 'sesar_aktif_gem.gpkg'), 'sesar_aktif_gem', shp)
    if 'mangrove' in Vs and len(Vs['mangrove']): r.tulis(Vs['mangrove'], P(od, 'mangrove_gmw_2020.gpkg'), 'mangrove_gmw_2020', shp)

def raster_f2(geom, od, soil_src=None):
    if os.path.exists(P(F2, 'chirps_tahunan.tif')): chirps_turunan(od, geom)
    if os.path.exists(P(F2, 'worldpop_idn_2020_100m.tif')): potong(P(F2, 'worldpop_idn_2020_100m.tif'), geom, P(od, 'penduduk_worldpop_100m_2020.tif'), -99999, 'float32', 3)
    for rp in RPS:
        t = sorted(glob.glob(P(F2, f'banjir_rp{rp}', '*.tif')))
        if t:
            b = geom.bounds
            tt = []
            for f in t:
                with rasterio.open(f) as s: bb = s.bounds
                if not (bb.left > b[2] or bb.right < b[0] or bb.bottom > b[3] or bb.top < b[1]): tt.append(f)
            if tt: potong(tt, geom, P(od, f'bahaya_banjir_jrc_rp{rp}_kedalaman_m.tif'), -9999, 'float32', 3)
    if STATUS.get('SoilGrids') == 'siap':
        if soil_src:
            for _, nm in SOIL:
                f = P(soil_src, f'tanah_soilgrids_{nm}.tif')
                if os.path.exists(f): potong(f, geom, P(od, f'tanah_soilgrids_{nm}.tif'), -32768, 'int16', 2)
        else: soil_wilayah(od, geom)

# ---------------- info paket ----------------
NASA = ('Data NASA, bebas dipakai dan disebar ulang dengan sitasi', "We acknowledge the use of data and/or imagery from NASA's Fire Information for Resource Management System (FIRMS) (https://www.earthdata.nasa.gov/firms), part of NASA's Earth Science Data and Information System (ESDIS).")
r.INFO.update({
 'curah_hujan_chirps': ('Curah hujan CHIRPS v2.0 (mm), grid 0,05 derajat (~5,5 km)', 'Climate Hazards Center UC Santa Barbara, CHIRPS v2.0, unduhan resmi data.chc.ucsb.edu.',
    ('Domain publik (CC0)', 'Funk, C. et al. 2015. The climate hazards infrared precipitation with stations, a new environmental record for monitoring extremes. Scientific Data 2: 150066. Data: Climate Hazards Center, UC Santa Barbara.'),
    'rata_tahunan = rata-rata curah hujan setahun (mm/tahun) selama 30 tahun terakhir. rata_bulanan = 12 band Januari sampai Desember (mm/bulan), cocok untuk bulan basah/kering, Schmidt-Ferguson, Oldeman. tahunan = satu band per tahun sejak 1981. bulanan = satu band per bulan, nama band tahun-bulan. Nilai dari model satelit + stasiun, bukan pengukuran BMKG. -9999 = kosong.'),
 'tanah_soilgrids': ('Sifat tanah SoilGrids 250 m, 6 kedalaman (0-5, 5-15, 15-30, 30-60, 60-100, 100-200 cm)', 'ISRIC SoilGrids 2.0 (nilai rata-rata prediksi), files.isric.org, diproyeksikan ulang ke WGS 84 sel 0,0025 derajat.',
    ('CC BY 4.0', 'Poggio, L. et al. 2021. SoilGrids 2.0: producing soil information for the globe with quantified spatial uncertainty. SOIL 7: 217-240. Data ISRIC - World Soil Information, CC BY 4.0.'),
    'Band 1-6 = kedalaman 0-5, 5-15, 15-30, 30-60, 60-100, 100-200 cm. Satuan tersimpan (bagi untuk satuan biasa): liat, pasir, debu g/kg (bagi 10 = persen); karbon_organik dg/kg (bagi 10 = g/kg); ph_h2o pH x10 (bagi 10); berat_isi cg/cm3 (bagi 100 = g/cm3); nitrogen cg/kg (bagi 100 = g/kg); ktk mmol(c)/kg (bagi 10 = cmol(c)/kg). -32768 = kosong. Hasil model global, bukan survei tanah lapangan.'),
 'titik_panas_firms': ('Titik panas (hotspot) NASA FIRMS: MODIS 2000-sekarang dan VIIRS S-NPP 2012-sekarang', 'NASA FIRMS, arsip tahunan per negara (firms.modaps.eosdis.nasa.gov).', NASA,
    'Layer titik_panas_modis (piksel 1 km) dan titik_panas_viirs (375 m). Kolom tanggal, jam_utc (HHMM, UTC), keyakinan, frp_mw (daya api), siang_malam (D/N), tipe (0 vegetasi, 1 gunung api, 2 sumber panas tetap, 3 lepas pantai). Titik panas belum tentu kebakaran; tahun berjalan bisa berupa data cepat (NRT).'),
 'gempa_usgs': ('Kejadian gempa bumi M 2,5 ke atas, 1900-sekarang (katalog USGS ComCat)', 'USGS Earthquake Hazards Program, ANSS ComCat lewat FDSN event API (earthquake.usgs.gov).',
    ('Domain publik (Pemerintah AS)', 'U.S. Geological Survey, Earthquake Hazards Program, Advanced National Seismic System (ANSS) Comprehensive Catalog (ComCat).'),
    'Kolom waktu_utc, magnitudo, jenis_magnitudo, kedalaman_km, lokasi_usgs (bahasa Inggris). Untuk Indonesia katalog USGS kira-kira lengkap mulai M 4,5; gempa kecil banyak yang tidak tercatat. Untuk data resmi Indonesia pakai BMKG.'),
 'sesar_aktif_gem': ('Sesar aktif (GEM Global Active Faults Database)', 'GEM Foundation, gem-global-active-faults (harmonized), github.com/GEMScienceTools.',
    ('CC BY-SA 4.0', 'Styron, R. and Pagani, M. 2020. The GEM Global Active Faults Database. Earthquake Spectra 36(1_suppl): 160-180. Lisensi CC BY-SA 4.0: karya turunan wajib dibagi dengan lisensi yang sama.'),
    'Garis sesar skala regional, bukan Peta Sumber dan Bahaya Gempa PuSGeN 2017. Jangan dipakai untuk menentukan lokasi bangunan tanpa kajian lapangan.'),
 'mangrove_gmw': ('Sebaran mangrove tahun 2020 (Global Mangrove Watch v3.0)', 'Global Mangrove Watch v3.0, Zenodo record 6894273 (gmw_v3_2020_vec).',
    ('CC BY 4.0', 'Bunting, P. et al. 2022. Global Mangrove Extent Change 1996-2020: Global Mangrove Watch Version 3.0. Remote Sensing 14(15): 3657. Data CC BY 4.0.'),
    'Poligon mangrove dari citra radar ALOS PALSAR dan Landsat (~25 m). luas_ha dihitung ulang. Bukan Peta Mangrove Nasional KLHK.'),
 'penduduk_worldpop': ('Sebaran penduduk 100 m tahun 2020 (WorldPop, disesuaikan ke angka PBB)', 'WorldPop, University of Southampton, Global 2000-2020 Constrained, idn_ppp_2020_UNadj_constrained (data.worldpop.org).',
    ('CC BY 4.0', 'WorldPop (www.worldpop.org), School of Geography and Environmental Science, University of Southampton. Global High Resolution Population Denominators, 2020, constrained, UN adjusted. Lisensi CC BY 4.0.'),
    'Perkiraan jumlah orang per piksel ~100 m, hanya di area terbangun. Model, bukan sensus BPS. -99999 = kosong.'),
 'bahaya_banjir_jrc': ('Bahaya banjir sungai: kedalaman genangan periode ulang 10, 50, 100 tahun (m), 90 m', 'EC Joint Research Centre, Copernicus Emergency Management Service, GloFAS global river flood hazard maps v2.1 (jeodpp.jrc.ec.europa.eu).',
    ('ODbL 1.0 (Open Database License)', 'European Commission, Joint Research Centre (JRC). Global river flood hazard maps, CEMS-GloFAS, versi 2.1. Open Database License v1.0: sebar ulang database turunan dengan lisensi yang sama.'),
    'Nilai = perkiraan kedalaman air (m) saat banjir sungai dengan periode ulang 10, 50 atau 100 tahun. Hanya banjir luapan sungai besar; tidak mencakup banjir rob, genangan lokal, atau drainase kota. Bukan peta resmi BNPB/InaRISK.'),
})

# ---------------- alur ----------------
def _selesai2(d): return os.path.exists(P(d, 'SELESAI_FASE2.txt'))
def f2_wilayah(geom, slug_, dst, nama, Vs, soil_src=None, simpan_tanah=None, shp=False):
    if _selesai2(dst): log('lewati fase 2 (sudah)', nama); return
    od = P(CFG['WORK'], 'f2raw', slug_); shutil.rmtree(od, ignore_errors=True); os.makedirs(od, exist_ok=True)
    log('fase 2 mulai', nama)
    geom = shapely.make_valid(geom)
    vektor_f2(Vs, od, shp); raster_f2(geom, od, soil_src)
    for f in glob.glob(P(od, '_ch_*')): os.remove(f)
    if simpan_tanah:
        os.makedirs(simpan_tanah, exist_ok=True)
        for f in glob.glob(P(od, 'tanah_soilgrids_*.tif')): shutil.copy(f, simpan_tanah)
    z = r.kemas(od, dst, nama, f'rupabumi_{slug_}')
    open(P(dst, 'SELESAI_FASE2.txt'), 'w').write(f'{datetime.datetime.now().isoformat()}\n' + '\n'.join(z) + '\n')
    shutil.rmtree(od, ignore_errors=True); gc.collect(); log('fase 2 selesai', nama, len(z), 'zip')

def nasional_f2():
    dst = P(CFG['OUT'], 'paket', 'nasional')
    if _selesai2(dst): return
    od = P(CFG['WORK'], 'f2raw', 'indonesia'); shutil.rmtree(od, ignore_errors=True); os.makedirs(od, exist_ok=True)
    Vn = {k: v for k, v in VEK.items()}
    vektor_f2(Vn, od)
    box = shapely.box(*BOX)
    if os.path.exists(P(F2, 'chirps_tahunan.tif')): chirps_turunan(od, box)
    if os.path.exists(P(F2, 'worldpop_idn_2020_100m.tif')): shutil.copy(P(F2, 'worldpop_idn_2020_100m.tif'), P(od, 'penduduk_worldpop_100m_2020.tif'))
    for f in glob.glob(P(od, '_ch_*')): os.remove(f)
    z = r.kemas(od, dst, 'Indonesia (seluruh wilayah)', 'rupabumi_indonesia')
    open(P(dst, 'SELESAI_FASE2.txt'), 'w').write('\n'.join(z)); shutil.rmtree(od, ignore_errors=True)
    log('fase 2 nasional selesai', len(z), 'zip')

def jalankan_fase2(provinsi='semua', tingkat=('provinsi', 'kabkota')):
    siapkan_fase2(); muat_vektor(); nasional_f2()
    B = P(CFG['CACHE'], 'batas_dasar.gpkg')
    prov = gpd.read_file(B, layer='provinsi').sort_values('kode_prov'); kab = gpd.read_file(B, layer='kabkota')
    if provinsi != 'semua': prov = prov[prov.kode_prov.isin([str(x) for x in provinsi])]
    gagal = []
    for _, p in prov.iterrows():
        try:
            pg = shapely.make_valid(p.geometry); Vp = subset(VEK, pg)
            tanah = P(CFG['WORK'], 'f2tanah', p.slug)
            ks = kab[kab.kode_prov == p.kode_prov]
            perlu_kab = 'kabkota' in tingkat and any(not _selesai2(P(CFG['OUT'], 'paket', 'kabkota', p.slug, k.slug)) for _, k in ks.iterrows())
            dprov = P(CFG['OUT'], 'paket', 'provinsi', p.slug)
            if 'provinsi' in tingkat and not _selesai2(dprov):
                f2_wilayah(pg, p.slug, dprov, 'Provinsi ' + p.nama, Vp, simpan_tanah=tanah if perlu_kab else None)
            elif perlu_kab and STATUS.get('SoilGrids') == 'siap' and not glob.glob(P(tanah, '*.tif')):
                os.makedirs(tanah, exist_ok=True); soil_wilayah(tanah, pg)
            if perlu_kab:
                src = tanah if glob.glob(P(tanah, '*.tif')) else None
                for _, k in ks.iterrows():
                    try:
                        kg = shapely.make_valid(k.geometry)
                        f2_wilayah(kg, k.slug, P(CFG['OUT'], 'paket', 'kabkota', p.slug, k.slug), f'{k.nama}, {p.nama}', subset(Vp, kg),
                                   soil_src=src, shp=p.kode_prov in CFG['SHP_PROV'])
                    except Exception as e:
                        log('GAGAL fase 2', k.nama, repr(e)[:300]); gagal.append(k.nama); traceback.print_exc()
            shutil.rmtree(tanah, ignore_errors=True)
        except Exception as e:
            log('GAGAL fase 2 provinsi', p.nama, repr(e)[:300]); gagal.append(p.nama); traceback.print_exc()
    log('FASE 2 SELESAI. Sumber:', STATUS, 'Gagal:', gagal if gagal else 'tidak ada')
    return gagal


# ---------------- Sentinel-2 (citra 10 m, kab/kota saja) ----------------
# ESA WorldCover Sentinel-2 median L2A composite 2021 (CC BY 4.0, bucket resmi esa-worldcover-s2 di AWS Open Data).
S2 = '/vsis3/esa-worldcover-s2/{p}/2021/{ns}/ESA_WorldCover_10m_2021_v200_{ns}{ew}_{suf}.tif'
def tiles_s2(b, p, suf):
    import math
    return [S2.format(p=p, ns=r._ns(la), ew=r._ew(lo), suf=suf) for la in range(math.floor(b[1]), math.floor(b[3]) + 1) for lo in range(math.floor(b[0]), math.floor(b[2]) + 1)]
def sisa_drive_gb():
    try:
        from googleapiclient.discovery import build
        q = build('drive', 'v3', cache_discovery=False).about().get(fields='storageQuota').execute()['storageQuota']
        return (int(q['limit']) - int(q['usage'])) / 1e9 if q.get('limit') else 1e9
    except Exception: return None
def warna_asli(src, out):
    with rasterio.open(src) as s:
        p = s.profile.copy()
        p.update(count=3, dtype='uint8', nodata=0, compress='jpeg', photometric='ycbcr', jpeg_quality=85, predictor=None)
        p.pop('predictor', None)
        with rasterio.open(out, 'w', **p) as d:
            for _, w in s.block_windows(1):
                a = s.read([1, 2, 3], window=w).astype('float32')
                v = np.clip((a / 3000.0) ** (1 / 1.6) * 255, 1, 255).astype('uint8'); v[:, a.sum(0) == 0] = 0
                d.write(v, window=w)
r.INFO.update({
 'citra_sentinel2_rgbnir': ('Citra Sentinel-2 10 m tahun 2021, komposit median bebas awan: band Merah, Hijau, Biru, Inframerah dekat', 'ESA WorldCover Sentinel-2 median L2A (RGBNIR) composite 2021 v200, bucket resmi esa-worldcover-s2 (AWS Open Data).',
    ('CC BY 4.0', '© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium.'),
    'Band 1 B04 merah, 2 B03 hijau, 3 B02 biru, 4 B08 inframerah dekat. Nilai reflektansi x10000 (uint16). Cocok untuk NDVI = (B4-B1)/(B4+B1) dan klasifikasi. Komposit median setahun, jadi tidak ada tanggal tunggal. 0 = kosong.'),
 'citra_sentinel2_swir': ('Citra Sentinel-2 20 m tahun 2021, band inframerah gelombang pendek (SWIR B11, B12)', 'ESA WorldCover Sentinel-2 SWIR composite 2021 v200, bucket resmi esa-worldcover-s2 (AWS Open Data).',
    ('CC BY 4.0', '© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium.'),
    'Band 1 B11, band 2 B12 (median, skala 8 bit dari ESA). Berguna untuk lahan terbakar, kelembapan, lahan terbuka. 0 = kosong.'),
 'citra_sentinel2_warna_asli': ('Citra Sentinel-2 10 m tahun 2021, warna asli siap tampil (RGB 8 bit)', 'Dibuat Rupabumi dari ESA WorldCover Sentinel-2 RGBNIR composite 2021.',
    ('CC BY 4.0', '© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium.'),
    'Untuk latar peta (basemap), bukan analisis. Kontras sudah diatur; kompresi JPEG. Untuk analisis pakai file rgbnir.'),
})
def jalankan_sentinel(provinsi='semua', batas_gb=80):
    B = P(CFG['CACHE'], 'batas_dasar.gpkg')
    prov = gpd.read_file(B, layer='provinsi').sort_values('kode_prov'); kab = gpd.read_file(B, layer='kabkota')
    if provinsi != 'semua': prov = prov[prov.kode_prov.isin([str(x) for x in provinsi])]
    gagal = []; os.environ['AWS_NO_SIGN_REQUEST'] = 'YES'
    for _, p in prov.iterrows():
        for _, k in kab[kab.kode_prov == p.kode_prov].iterrows():
            dst = P(CFG['OUT'], 'paket', 'kabkota', p.slug, k.slug)
            if os.path.exists(P(dst, 'SELESAI_S2.txt')): continue
            sisa = sisa_drive_gb()
            if sisa is not None and sisa < batas_gb:
                log(f'BERHENTI Sentinel-2: sisa Drive {sisa:.0f} GB di bawah {batas_gb} GB. Wilayah yang belum: mulai dari {k.nama}.'); return gagal
            od = P(CFG['WORK'], 's2raw', k.slug); shutil.rmtree(od, ignore_errors=True); os.makedirs(od, exist_ok=True)
            try:
                g = shapely.make_valid(k.geometry); b = g.bounds; log('Sentinel-2 mulai', k.nama, p.nama)
                f = P(od, 'citra_sentinel2_rgbnir_10m_2021.tif')
                if potong(tiles_s2(b, 'rgbnir', 'S2RGBNIR'), g, f, 0, 'uint16', 2):
                    warna_asli(f, P(od, 'citra_sentinel2_warna_asli_10m_2021.tif'))
                potong(tiles_s2(b, 'swir', 'SWIR'), g, P(od, 'citra_sentinel2_swir_20m_2021.tif'), 0, 'uint8', 2)
                z = r.kemas(od, dst, f'{k.nama}, {p.nama}', f'rupabumi_{k.slug}')
                open(P(dst, 'SELESAI_S2.txt'), 'w').write(f'{datetime.datetime.now().isoformat()}\n' + '\n'.join(z) + '\n')
                log('Sentinel-2 selesai', k.nama, len(z), 'zip')
            except Exception as e:
                log('GAGAL Sentinel-2', k.nama, repr(e)[:300]); gagal.append(k.nama); traceback.print_exc()
            finally:
                shutil.rmtree(od, ignore_errors=True); gc.collect()
    log('SENTINEL-2 SELESAI. Gagal:', gagal if gagal else 'tidak ada'); return gagal

# ---------------- katalog diperbarui ----------------
def _perbarui_katalog():
    import katalog_data
    katalog_data.R = katalog_data.R.replace('Bahaya banjir sungai JRC (return period)|EC JRC|https://data.jrc.ec.europa.eu/collection/id-0054|CC BY 4.0|Ya|Dunia|90 m|GeoTIFF|2024',
                                            'Bahaya banjir sungai JRC (return period)|EC JRC|https://data.jrc.ec.europa.eu/collection/id-0054|ODbL 1.0 (README resmi CEMS-GloFAS v2.1)|Ya|Dunia|90 m|GeoTIFF|v2.1')
    if 'Komposit Sentinel-2 median' not in katalog_data.R:
        katalog_data.R = katalog_data.R.rstrip('\n') + '\nCitra|Komposit Sentinel-2 median 2021 (ESA WorldCover S2 RGBNIR dan SWIR)|ESA WorldCover consortium|https://esa-worldcover.org/|CC BY 4.0|Ya|Dunia|10-20 m|COG GeoTIFF|2020-2021|S3 tanpa akun|Dipakai Rupabumi per kab/kota.\n'
    src = inspect.getsource(r.katalog)
    src = src.replace("'penduduk': 'Penduduk'}", "'penduduk': 'Penduduk', 'curah_hujan': 'Iklim', 'tanah_': 'Tanah', 'titik_panas': 'Bencana', 'gempa': 'Bencana', 'sesar': 'Geologi', 'mangrove': 'Laut', 'bahaya_banjir': 'Bencana', 'citra_sentinel2': 'Citra satelit'}")
    src = src.replace("('dem_', 'kemiringan', 'hillshade', 'tutupan_lahan_esa', 'hutan_', 'air_', 'penduduk')", "('dem_', 'kemiringan', 'hillshade', 'tutupan_lahan_esa', 'hutan_', 'air_', 'penduduk', 'curah_hujan', 'tanah_', 'bahaya_banjir', 'citra_')")
    src = src.replace("'Natural Earth (fisik']", "'Natural Earth (fisik', 'CHIRPS', 'SoilGrids', 'FIRMS', 'Global Mangrove Watch v3', 'Katalog gempa USGS', 'Sesar aktif', 'Bahaya banjir sungai JRC', 'WorldPop', 'Komposit Sentinel-2 median']")
    src = src.replace("stem = re.sub(r'^rupabumi_' + re.escape(wil) + '_', ''", "stem = re.sub(r'^rupabumi_(' + re.escape(wil) + '|indonesia)_', ''")
    src = src.replace("    ring = pd.DataFrame([", "    nkec = len(gpd.read_file(B, layer='kecamatan_sebagian', ignore_geometry=True)); ndesa = len(gpd.read_file(B, layer='desa_kelurahan_poligon_sebagian', ignore_geometry=True))\n    ring = pd.DataFrame([")
    src = src.replace("dict(bagian='Ukuran paket (GB)'", "dict(bagian='Kecamatan sudah ada poligon (acuan 7.285)', jumlah=nkec), dict(bagian='Kecamatan belum ada poligon terbuka', jumlah=max(0, 7285 - nkec)), "
                                                       "dict(bagian='Desa/kelurahan sudah ada poligon (acuan 83.762)', jumlah=ndesa), dict(bagian='Desa/kelurahan belum ada poligon terbuka', jumlah=max(0, 83762 - ndesa)), dict(bagian='Ukuran paket (GB)'")
    exec(src, r.__dict__)
_perbarui_katalog()

# ---------------- jalan ----------------
if __name__ != 'rupabumi_fase2_uji':
    _prov = globals().get('PROVINSI', 'semua'); _ting = globals().get('TINGKAT', ('provinsi', 'kabkota'))
    gagal_fase2 = jalankan_fase2(_prov, _ting)
    gagal_s2 = jalankan_sentinel(_prov) if ('kabkota' in _ting and os.path.exists(P(CFG['OUT'], 'JALANKAN_SENTINEL.txt'))) else log('Sentinel-2 ditunda. Taruh JALANKAN_SENTINEL.txt di folder dataset untuk menjalankannya.')
