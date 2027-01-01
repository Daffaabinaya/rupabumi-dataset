# RUPABUMI FASE 4: tema tambahan dari sumber terbuka lain, per kab/kota.
# Jalan setelah fase 3. Tanpa Google Earth Engine. Hanya sumber yang lisensinya boleh disebar ulang (dicek di halaman sumber).
# Sumber yang butuh akun (lampu malam VIIRS, OpenCelliD, healthsites, ERA5-Land, Sentinel-5P) dan yang lisensinya
# tidak membolehkan sebar ulang (Allen Coral Atlas, peta irigasi FAO, WDPA, Meta RWI, Ookla, WorldClim) TIDAK dimasukkan.
# Tiap sumber berdiri sendiri: kalau satu gagal, yang lain tetap jalan dan alasannya ditulis di BACA_SAYA.
import os, re, gc, io, glob, json, math, time, shutil, zipfile, datetime, traceback, warnings, urllib.request, urllib.parse
import numpy as np, pandas as pd, geopandas as gpd, shapely, pyogrio, rasterio
from rasterio.warp import reproject
import rasterio.warp, rasterio.coords
from rasterio.enums import Resampling
from rasterio.transform import from_origin
import rupabumi_dataset as r
import rupabumi_fase3 as f3

warnings.filterwarnings('ignore')
P, log, CFG = r.P, r.log, r.CFG
F4 = P(CFG['CACHE'], 'fase4')
UA = {'User-Agent': 'rupabumi-dataset/1.0 (python-urllib)'}
BOX = [94.5, -11.5, 141.5, 6.5]
LABEL4 = 'Data sumber terbuka yang dipotong dan dirangkum Rupabumi, untuk referensi, bukan data resmi.'
STATUS = {}
os.environ.update(CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif,.tiff,.vrt,.ovr,.TIF,.nc,.geojson,.json', GDAL_HTTP_MAX_RETRY='5', GDAL_HTTP_RETRY_DELAY='3',
                  GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR', VSI_CACHE='TRUE', GDAL_HTTP_TIMEOUT='180', AWS_NO_SIGN_REQUEST='YES')

f3.SUMBER.update({
 'io':     ('Impact Observatory / Esri 10 m Annual Land Use Land Cover v02', 'CC BY 4.0', 'Karra, K. dkk. 2021. Global land use/land cover with Sentinel-2 and deep learning. IGARSS 2021. Data Impact Observatory, Microsoft, Esri; diakses lewat Microsoft Planetary Computer.'),
 'ghsl':   ('GHSL R2023A (JRC)', 'CC BY 4.0', 'Pesaresi, M. dkk. 2023. GHS-BUILT-S R2023A; Schiavina, M. dkk. 2023. GHS-POP R2023A. European Commission, Joint Research Centre.'),
 'chm':    ('Meta dan WRI High Resolution Canopy Height Maps', 'CC BY 4.0', 'Tolan, J. dkk. 2024. Very high resolution canopy height maps from RGB imagery using self-supervised vision transformer and convolutional decoder trained on aerial lidar. Remote Sensing of Environment 300: 113888.'),
 'cci':    ('ESA CCI Biomass v5.0', 'ESA CCI (boleh dipakai untuk tujuan apa pun dengan atribusi)', 'Santoro, M. dan Cartus, O. 2024. ESA Biomass Climate Change Initiative (Biomass_cci): Global datasets of forest above-ground biomass, v5.0. NERC EDS CEDA.'),
 'modis':  ('NASA MODIS (MOD13A3, MOD11A2) Collection 6.1', 'Data NASA, bebas dipakai dan disebar ulang dengan sitasi', 'Didan, K. 2021. MOD13A3 v061; Wan, Z., Hook, S., Hulley, G. 2021. MOD11A2 v061. NASA EOSDIS Land Processes DAAC; diakses lewat Microsoft Planetary Computer.'),
 'terra':  ('TerraClimate normal 1991-2020', 'CC0 (domain publik)', 'Abatzoglou, J. T. dkk. 2018. TerraClimate, a high-resolution global dataset of monthly climate and climatic water balance from 1958-2015. Scientific Data 5: 170191.'),
 'chelsa': ('CHELSA v2.1 (masa kini dan proyeksi CMIP6 2041-2070)', 'CC BY 4.0', 'Karger, D. N. dkk. 2017. Climatologies at high resolution for the earth\'s land surface areas. Scientific Data 4: 170122; Brun, P. dkk. 2022. Global climate-related predictors at kilometer resolution for the past and future. ESSD 14: 5573-5603.'),
 'glofas': f3.SUMBER['glofas'],
 'noaa':   ('NOAA NCEI Global Historical Tsunami Database', 'Domain publik (Pemerintah AS)', 'National Geophysical Data Center / World Data Service: NCEI/WDS Global Historical Tsunami Database. NOAA National Centers for Environmental Information. doi:10.7289/V5PN93H7.'),
 'spam':   ('MapSPAM 2020 (IFPRI)', 'CC BY 4.0', 'International Food Policy Research Institute (IFPRI). 2024. Global Spatially-Disaggregated Crop Production Statistics Data for 2020 (SPAM 2020). Harvard Dataverse.'),
 'glw':    ('FAO Gridded Livestock of the World 4 (2015)', 'CC BY 4.0', 'Gilbert, M. dkk. 2018. Global distribution data for cattle, buffaloes, horses, sheep, goats, pigs, chickens and ducks in 2010. Scientific Data 5: 180227; FAO GLW4 2015, Harvard Dataverse.'),
 'sawit':  ('Global oil palm extent 2019 (Descals dkk.)', 'CC BY 4.0', 'Descals, A. dkk. 2021. High-resolution global map of smallholder and industrial closed-canopy oil palm plantations. Earth System Science Data 13: 1211-1231.'),
 'tambang':('Global mining polygons v2 (Maus dkk.)', 'CC BY-SA 4.0', 'Maus, V. dkk. 2022. An update on global mining land use. Scientific Data 9: 433.'),
 'gebco':  ('GEBCO 2024 Grid', 'Domain publik dengan atribusi (GEBCO)', 'GEBCO Compilation Group (2024) GEBCO 2024 Grid (doi:10.5285/1c44ce99-0a0d-5f4f-e063-7086abc0ea0f).'),
 'gsa':    ('Global Solar Atlas 2.0', 'CC BY 4.0', 'Global Solar Atlas 2.0, a free, web-based application developed and operated by Solargis s.r.o. on behalf of the World Bank Group, funded by ESMAP. https://globalsolaratlas.info'),
 'gwa':    ('Global Wind Atlas 3', 'CC BY 4.0', 'Global Wind Atlas 3.0, a free, web-based application developed, owned and operated by the Technical University of Denmark (DTU), with World Bank Group and ESMAP. https://globalwindatlas.info'),
 'tt':     ('Travel time to cities and ports 2015 (Nelson dkk.)', 'CC BY 4.0', 'Nelson, A. dkk. 2019. A suite of global accessibility indicators. Scientific Data 6: 266.'),
})

GRUP4 = {
 'tutupan_lahan_tahunan': 'Tutupan lahan tahunan 10 m (Esri/Impact Observatory) 2017-2023',
 'permukiman_ghsl': 'Area terbangun, tinggi dan volume bangunan, serta penduduk GHSL 1975-2030',
 'vegetasi_karbon': 'Tinggi kanopi pohon, biomassa dan karbon hutan, NDVI tahunan MODIS',
 'iklim_lanjutan': 'Suhu, defisit uap air, evapotranspirasi, kelembaban tanah (TerraClimate), suhu permukaan MODIS, proyeksi iklim CHELSA 2041-2070',
 'bencana_lanjutan': 'Bahaya banjir sungai periode ulang 20, 200, 500 tahun dan riwayat tsunami NOAA',
 'pertanian_ternak': 'Produksi dan luas panen per komoditas (SPAM 2020) dan kepadatan ternak (GLW4)',
 'perkebunan_tambang': 'Sebaran kebun sawit 2019 dan poligon area tambang',
 'pesisir_laut': 'Batimetri GEBCO di sekitar wilayah',
 'energi': 'Potensi energi surya (Global Solar Atlas) dan angin (Global Wind Atlas)',
 'akses_lanjutan': 'Waktu tempuh ke kota dan pelabuhan (Nelson dkk. 2019)',
 'statistik_fase4': 'Statistik ringkas fase 4 per kab/kota dan per kecamatan',
}

# ---------------- unduh ----------------
def ambil(url, data=None, tries=4, timeout=300, hdr=None):
    h = dict(UA); h.update(hdr or {}); err = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as s: return s.read()
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403, 404): raise
            err = e
        except Exception as e: err = e
        time.sleep(5 * (i + 1))
    raise err
def ambil_json(url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    return json.loads(ambil(url, data, hdr={'Content-Type': 'application/json'} if body is not None else None))
def unduh(url, out, tries=4, timeout=900):
    if os.path.exists(out) and os.path.getsize(out) > 0: return out
    os.makedirs(os.path.dirname(out), exist_ok=True); err = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as s, open(out + '.part', 'wb') as d:
                shutil.copyfileobj(s, d, 1 << 20)
            os.replace(out + '.part', out); return out
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404): raise
            err = e
        except Exception as e: err = e
        time.sleep(10 * (i + 1))
    raise err
def daftar_tautan(url, pola):
    html = ambil(url).decode('utf-8', 'ignore')
    return sorted(set(re.findall(pola, html)))

# ---------------- Planetary Computer (tanpa akun) ----------------
PC = 'https://planetarycomputer.microsoft.com/api'
_TOK = {}
def pc_token(col):
    t = _TOK.get(col)
    if t and t[1] > time.time() + 300: return t[0]
    j = ambil_json(f'{PC}/sas/v1/token/{col}'); _TOK[col] = (j['token'], time.time() + 2400); return j['token']
def pc_cari(col, bbox, dt=None, limit=500):
    body = {'collections': [col], 'bbox': list(bbox), 'limit': limit}
    if dt: body['datetime'] = dt
    out, url = [], f'{PC}/stac/v1/search'
    while url:
        j = ambil_json(url, body); out += j.get('features', [])
        nx = [l for l in j.get('links', []) if l.get('rel') == 'next']
        if not nx: break
        url = nx[0]['href']; body = nx[0].get('body', body)
    return out
def pc_href(feat, key):
    h = feat['assets'][key]['href']
    try: return '/vsicurl/' + ambil_json(f'{PC}/sas/v1/sign?href=' + urllib.parse.quote(h, safe=''))['href']
    except Exception:
        col = feat['collection']; return '/vsicurl/' + h + ('&' if '?' in h else '?') + pc_token(col)

# ---------------- mosaik ke grid WGS84 ----------------
def grid_wilayah(poly, res, pad=0.0):
    b = poly.bounds; b = (b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad)
    W = int(math.ceil((b[2] - b[0]) / res)); H = int(math.ceil((b[3] - b[1]) / res))
    return f3.Grid(from_origin(b[0], b[3], res, res), (H, W))
def mosaik(paths, G, rs='near', band=1, nodata=None, dtype='float32', skala=True):
    """Proyeksikan dan gabungkan banyak raster (lokal atau /vsicurl) ke grid G.
    Float: sel tanpa data = NaN. Bilangan bulat (misal uint8 kelas): sel tanpa data = 0 (hemat memori)."""
    fl = dtype.startswith('float'); isi = np.nan if fl else 0
    out = np.full(G.shape, isi, dtype); n = 0
    rsm = {'near': Resampling.nearest, 'bil': Resampling.bilinear, 'avg': Resampling.average, 'mode': Resampling.mode, 'max': Resampling.max}[rs]
    for p in paths:
        try:
            with rasterio.open(p) as s:
                nd = s.nodata if nodata is None else nodata; tmp = np.full(G.shape, isi, dtype)
                sc = (s.scales[band - 1] if s.scales else 1) or 1; of = (s.offsets[band - 1] if s.offsets else 0) or 0
                reproject(rasterio.band(s, band), tmp, src_transform=s.transform, src_crs=s.crs or 'EPSG:4326', src_nodata=nd, dst_transform=G.tr, dst_crs='EPSG:4326',
                          dst_nodata=isi, resampling=rsm)
                if fl and skala and (sc != 1 or of != 0): tmp = tmp * sc + of
                ok = np.isfinite(tmp) if fl else (tmp != 0); out[ok] = tmp[ok]; n += 1
                del tmp
        except Exception as e: log('   lewati ubin', os.path.basename(p.split('?')[0])[:60], repr(e)[:80])
    return out, n
def tiles_10deg(b, step=10):
    """Sudut kiri atas ubin 10 derajat (lat atas, lon kiri) yang menyentuh bbox."""
    out = []
    for la in range(int(math.floor(b[1] / step) * step), int(math.ceil(b[3] / step) * step), step):
        for lo in range(int(math.floor(b[0] / step) * step), int(math.ceil(b[2] / step) * step), step):
            out.append((la + step, lo))
    return out

# ================= PERSIAPAN NASIONAL (sekali, dicache di Drive) =================
def siap(nm, fn):
    t0 = time.time(); log('fase 4 sumber mulai:', nm)
    try: fn(); STATUS[nm] = 'siap'; log('fase 4 sumber siap:', nm, f'({time.time() - t0:.0f} dtk)')
    except Exception as e: STATUS[nm] = 'gagal: ' + repr(e)[:160]; log('fase 4 SUMBER GAGAL (dilewati):', nm, repr(e)[:200]); traceback.print_exc()

GH = 'https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL'
GH_SET = [('built_s', 'GHS_BUILT_S_GLOBE_R2023A', 'GHS_BUILT_S_E{y}_GLOBE_R2023A_4326_30ss', list(range(1975, 2031, 5))),
          ('pop', 'GHS_POP_GLOBE_R2023A', 'GHS_POP_E{y}_GLOBE_R2023A_4326_30ss', list(range(1975, 2031, 5))),
          ('built_v', 'GHS_BUILT_V_GLOBE_R2023A', 'GHS_BUILT_V_E{y}_GLOBE_R2023A_4326_30ss', [2020]),
          ('built_h', 'GHS_BUILT_H_GLOBE_R2023A', 'GHS_BUILT_H_ANBH_E{y}_GLOBE_R2023A_4326_30ss', [2018])]
def ghsl():
    d = P(F4, 'ghsl'); os.makedirs(d, exist_ok=True)
    for key, setn, pat, yrs in GH_SET:
        out = P(d, f'{key}.tif')
        if os.path.exists(out): continue
        arrs, desc, tr = [], [], None
        for y in yrs:
            nm = pat.format(y=y); base = f'{GH}/{setn}/{nm}/V1-0/'
            zs = daftar_tautan(base, r'href="([^"]+\.zip)"')
            if not zs: raise IOError('zip GHSL tidak ditemukan: ' + nm)
            z = unduh(base + zs[0], P(d, '_tmp.zip'))
            with zipfile.ZipFile(z) as zz: tif = [n for n in zz.namelist() if n.lower().endswith('.tif')][0]
            with rasterio.open(f'/vsizip/{z}/{tif}') as s:
                w = rasterio.windows.from_bounds(*BOX, transform=s.transform).round_offsets().round_lengths()
                a = s.read(1, window=w).astype('float32'); a[a == s.nodata] = np.nan if s.nodata is not None else a[a == s.nodata]
                tr = s.window_transform(w)
            arrs.append(a); desc.append(str(y)); os.remove(z)
        prof = dict(driver='GTiff', height=arrs[0].shape[0], width=arrs[0].shape[1], count=len(arrs), dtype='float32', crs='EPSG:4326', transform=tr, nodata=-9999, compress='deflate', predictor=3, tiled=True)
        with rasterio.open(out, 'w', **prof) as o:
            for i, a in enumerate(arrs): o.write(np.where(np.isfinite(a), a, -9999).astype('float32'), i + 1); o.set_band_description(i + 1, desc[i])
        log('   GHSL', key, len(arrs), 'epoch')

TC_VAR = [('tmax', 'suhu_maksimum_C'), ('tmin', 'suhu_minimum_C'), ('vpd', 'defisit_tekanan_uap_kPa'), ('aet', 'evapotranspirasi_aktual_mm'),
          ('pet', 'evapotranspirasi_potensial_mm'), ('def', 'defisit_air_iklim_mm'), ('soil', 'kelembaban_tanah_mm'), ('srad', 'radiasi_matahari_Wm2')]
def terraclimate():
    d = P(F4, 'terraclimate'); os.makedirs(d, exist_ok=True)
    hosts = ['https://www.reacchpna.org/thredds', 'http://thredds.northwestknowledge.net:8080/thredds', 'https://thredds.northwestknowledge.net/thredds']
    for v, _ in TC_VAR:
        out = P(d, f'{v}.nc')
        if os.path.exists(out): continue
        sub = f'?var={v}&north={BOX[3]}&west={BOX[0]}&east={BOX[2]}&south={BOX[1]}&horizStride=1&accept=netcdf'
        calon = []
        for nm in (f'TERRACLIMATE_ALL/climatology/TerraClimate_19912020_{v}.nc', f'TERRACLIMATE_ALL/summaries/TerraClimate19912020_{v}.nc'):   # folder climatology = alamat yang aktif Des 2026
            calon += [f'{h}/fileServer/{nm}' for h in hosts] + [f'{h}/ncss/{nm}{sub}' for h in hosts] + [f'{h}/ncss/grid/{nm}{sub}' for h in hosts]
        err = None
        for u in calon:
            try: unduh(u, out, tries=2, timeout=180); err = None; break
            except Exception as e: err = e
        if err: raise IOError(f'TerraClimate {v} gagal dari semua alamat: {err!r}'[:200])

def modis_tahunan(col, aset, tahun, out, skala, ofs=0, valid=(-2000, 10000), res=0.0083333333, cuplik=1):
    """Rata-rata tahunan satu aset MODIS se-Indonesia dari Planetary Computer (diproyeksikan ke WGS84 ~1 km)."""
    if os.path.exists(out):
        with rasterio.open(out) as s0: kosong = not np.any(s0.read(1, out_shape=(1, 200, 400)) > -9999)
        if not kosong: return
        os.remove(out); log('   berkas lama kosong, diulang:', os.path.basename(out))
    G = f3.Grid(from_origin(BOX[0], BOX[3], res, res), (int((BOX[3] - BOX[1]) / res), int((BOX[2] - BOX[0]) / res)))
    feats = pc_cari(col, BOX, f'{tahun}-01-01/{tahun}-12-31')
    if not feats: raise IOError(f'tidak ada item {col} {tahun}')
    if cuplik > 1:  # ambil sebagian tanggal saja agar hemat waktu
        tgl = sorted({f['properties'].get('start_datetime') or f['properties'].get('datetime') for f in feats})[::cuplik]
        feats = [f for f in feats if (f['properties'].get('start_datetime') or f['properties'].get('datetime')) in set(tgl)]
    jum = np.zeros(G.shape, 'float64'); n = np.zeros(G.shape, 'uint16')
    for ft in feats:
        try:
            with rasterio.open(pc_href(ft, aset)) as s:
                tmp = np.full(G.shape, np.nan, 'float32')
                reproject(rasterio.band(s, 1), tmp, src_transform=s.transform, src_crs=s.crs, src_nodata=s.nodata, dst_transform=G.tr, dst_crs='EPSG:4326', dst_nodata=np.nan, resampling=Resampling.nearest)
            ok = np.isfinite(tmp) & (tmp >= valid[0]) & (tmp <= valid[1]); jum[ok] += tmp[ok]; n[ok] += 1
        except Exception as e: log('   lewati', ft.get('id'), repr(e)[:80])
    if n.max() == 0: raise IOError(f'{col} {tahun}: tidak ada piksel valid (semua ubin gagal dibaca)')
    a = np.where(n > 0, jum / np.maximum(n, 1) * skala + ofs, -9999).astype('float32')
    prof = dict(driver='GTiff', height=G.H, width=G.W, count=1, dtype='float32', crs='EPSG:4326', transform=G.tr, nodata=-9999, compress='deflate', predictor=3, tiled=True)
    with rasterio.open(out, 'w', **prof) as o: o.write(a, 1); o.set_band_description(1, str(tahun))
def ndvi_modis():
    d = P(F4, 'ndvi'); os.makedirs(d, exist_ok=True)
    akhir = datetime.date.today().year - 1
    for y in sorted(set(list(range(2001, akhir, 5)) + [akhir])):
        modis_tahunan('modis-13A1-061', '500m_16_days_NDVI', y, P(d, f'ndvi_{y}.tif'), 0.0001, cuplik=4)
def lst_modis():
    d = P(F4, 'lst'); os.makedirs(d, exist_ok=True); y = datetime.date.today().year - 1
    modis_tahunan('modis-11A2-061', 'LST_Day_1km', y, P(d, f'lst_siang_{y}.tif'), 0.02, -273.15, valid=(7500, 65535))
    modis_tahunan('modis-11A2-061', 'LST_Night_1km', y, P(d, f'lst_malam_{y}.tif'), 0.02, -273.15, valid=(7500, 65535))

FL = 'https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/CEMS-GLOFAS/flood_hazard'
RP4 = [10, 20, 50, 100, 200, 500]
def banjir_rp():
    for rp in RP4:
        d = P(F4, f'banjir_rp{rp}'); os.makedirs(d, exist_ok=True)
        if os.path.exists(P(d, 'SIAP')): continue
        names = daftar_tautan(f'{FL}/RP{rp}/', rf'(ID\d+_[NS]\d+_[EW]\d+_RP{rp}_depth\.tif)'); n = 0
        for fn in names:
            m = re.match(rf'ID\d+_([NS])(\d+)_([EW])(\d+)_RP{rp}', fn); la = int(m.group(2)) * (1 if m.group(1) == 'N' else -1); lo = int(m.group(4)) * (1 if m.group(3) == 'E' else -1)
            if not (-30 <= la <= 20 and 80 <= lo <= 150): continue
            try:
                with rasterio.open('/vsicurl/' + f'{FL}/RP{rp}/{fn}') as s: bb = s.bounds
            except Exception: continue
            if bb.left > BOX[2] or bb.right < BOX[0] or bb.bottom > BOX[3] or bb.top < BOX[1]: continue
            unduh(f'{FL}/RP{rp}/{fn}', P(d, fn)); n += 1
        if n == 0: raise IOError(f'tidak ada ubin banjir RP{rp}')
        open(P(d, 'SIAP'), 'w').write(str(n))

NOAA = 'https://www.ngdc.noaa.gov/hazel/hazard-service/api/v1/tsunamis'
def tsunami_noaa():
    out = P(F4, 'tsunami.json')
    if os.path.exists(out): return
    res = {}
    for jenis in ['events', 'runups']:
        items, page = [], 1
        while True:
            j = ambil_json(f'{NOAA}/{jenis}?country=INDONESIA&page={page}')
            items += j.get('items', [])
            if page >= j.get('totalPages', 1): break
            page += 1
        res[jenis] = items
    json.dump(res, open(out, 'w'))

DV = 'https://dataverse.harvard.edu/api'
def dataverse_files(doi):
    j = ambil_json(f'{DV}/datasets/:persistentId/?persistentId={doi}')
    return [(f['dataFile']['id'], f['dataFile']['filename']) for f in j['data']['latestVersion']['files']]
def spam():
    d = P(F4, 'spam'); os.makedirs(d, exist_ok=True)
    if os.path.exists(P(d, 'SIAP')): return
    fs = dataverse_files('doi:10.7910/DVN/SWPENT')
    for fid, fn in fs:
        low = fn.lower()
        if not low.endswith('.zip') or 'geotiff' not in low or not any(k in low for k in ['production', 'harvested_area', 'physical_area', 'yield']): continue
        z = unduh(f'{DV}/access/datafile/{fid}', P(d, fn))
        with zipfile.ZipFile(z) as zz:
            for n in zz.namelist():
                if n.lower().endswith('.tif') and re.search(r'_A\.tif$', n, re.I):
                    with rasterio.open(f'/vsizip/{z}/{n}') as s:
                        w = rasterio.windows.from_bounds(*BOX, transform=s.transform).round_offsets().round_lengths()
                        a = s.read(1, window=w); prof = s.profile.copy(); prof.update(height=a.shape[0], width=a.shape[1], transform=s.window_transform(w), compress='deflate', driver='GTiff')
                    with rasterio.open(P(d, os.path.basename(n)), 'w', **prof) as o: o.write(a, 1)
        os.remove(z)
    if not glob.glob(P(d, '*.tif')): raise IOError('tidak ada tif SPAM')
    open(P(d, 'SIAP'), 'w').write('ok')
GLW_TERNAK = ['Cattle', 'Buffaloes', 'Chickens', 'Ducks', 'Goats', 'Sheep', 'Pigs', 'Horses']
def glw():
    d = P(F4, 'glw'); os.makedirs(d, exist_ok=True)
    if os.path.exists(P(d, 'SIAP')): return
    j = ambil_json(f'{DV}/search?q=%22Gridded+Livestock+of+the+World%22+2015&type=dataset&per_page=50')
    for it in j['data']['items']:
        nm = it.get('name', '')
        sp = [s for s in GLW_TERNAK if s.lower() in nm.lower()]
        if not sp or '2015' not in nm: continue
        for fid, fn in dataverse_files(it['global_id']):
            if fn.lower().endswith('.tif') and '_da' in fn.lower().replace('-', '_').replace('.', '_'):
                f = unduh(f'{DV}/access/datafile/{fid}', P(d, f'_{sp[0]}.tif'))
                with rasterio.open(f) as s:
                    w = rasterio.windows.from_bounds(*BOX, transform=s.transform).round_offsets().round_lengths()
                    a = s.read(1, window=w); prof = s.profile.copy(); prof.update(height=a.shape[0], width=a.shape[1], transform=s.window_transform(w), compress='deflate', driver='GTiff')
                with rasterio.open(P(d, f'{sp[0].lower()}.tif'), 'w', **prof) as o: o.write(a, 1)
                os.remove(f); break
    if not glob.glob(P(d, '[a-z]*.tif')): raise IOError('tidak ada data GLW4')
    open(P(d, 'SIAP'), 'w').write('ok')

ZEN = 'https://zenodo.org/api/records'
def sawit():
    d = P(F4, 'sawit'); os.makedirs(d, exist_ok=True)
    if os.path.exists(P(d, 'SIAP')): return
    j = ambil_json(f'{ZEN}/4473715')
    for f in j.get('files', []):
        key = f.get('key', ''); url = f.get('links', {}).get('self') or f.get('links', {}).get('download')
        if not key.lower().endswith('.zip') or 'oil' not in key.lower(): continue
        z = unduh(url, P(d, key))
        with zipfile.ZipFile(z) as zz: zz.extractall(P(d, '_x'))
        os.remove(z)
        for z2 in glob.glob(P(d, '_x', '**', '*.zip'), recursive=True):
            with zipfile.ZipFile(z2) as zz: zz.extractall(os.path.dirname(z2))
            os.remove(z2)
    ts = []
    for f in glob.glob(P(d, '**', '*.tif'), recursive=True):
        try:
            with rasterio.open(f) as s: bb = rasterio.coords.BoundingBox(*rasterio.warp.transform_bounds(s.crs or 'EPSG:4326', 'EPSG:4326', *s.bounds))
            if bb.left > BOX[2] or bb.right < BOX[0] or bb.bottom > BOX[3] or bb.top < BOX[1]: os.remove(f)
            else: ts.append(f)
        except Exception: pass
    if not ts: raise IOError('tidak ada ubin sawit')
    open(P(d, 'SIAP'), 'w').write(str(len(ts)))
def tambang():
    out = P(F4, 'tambang.gpkg')
    if os.path.exists(out): return
    f = unduh('https://download.pangaea.de/dataset/942325/files/global_mining_polygons_v2.gpkg', P(F4, '_tambang.gpkg'))
    g = pyogrio.read_dataframe(f, bbox=tuple(BOX)).to_crs(4326); g.to_file(out, driver='GPKG'); os.remove(f)
def gebco():
    out = P(F4, 'gebco_indonesia.tif')
    if os.path.exists(out): return
    z = unduh('https://www.bodc.ac.uk/data/open_download/gebco/gebco_2024/geotiff/', P(F4, '_gebco.zip'))
    with zipfile.ZipFile(z) as zz: tifs = [n for n in zz.namelist() if n.lower().endswith('.tif')]
    G = f3.Grid(from_origin(BOX[0], BOX[3], 1 / 240, 1 / 240), (int((BOX[3] - BOX[1]) * 240), int((BOX[2] - BOX[0]) * 240)))
    a, n = mosaik([f'/vsizip/{z}/{t}' for t in tifs], G, 'near')
    if n == 0: raise IOError('GEBCO kosong')
    prof = dict(driver='GTiff', height=G.H, width=G.W, count=1, dtype='int16', crs='EPSG:4326', transform=G.tr, nodata=-32768, compress='deflate', predictor=2, tiled=True)
    with rasterio.open(out, 'w', **prof) as o: o.write(np.where(np.isfinite(a), a, -32768).astype('int16'), 1)
    os.remove(z)
def surya():
    d = P(F4, 'surya'); os.makedirs(d, exist_ok=True)
    if os.path.exists(P(d, 'SIAP')): return
    n = 0
    for var in ['PVOUT', 'GHI']:
        nm = f'World_{var}_GISdata_LTAy_AvgDailyTotals_GlobalSolarAtlas-v2_GEOTIFF.zip'
        try: z = unduh(f'https://api.globalsolaratlas.info/download/World/{nm}', P(d, '_' + nm))
        except Exception as e: log('   GSA lewati', var, repr(e)[:80]); continue
        with zipfile.ZipFile(z) as zz: tifs = [t for t in zz.namelist() if t.lower().endswith('.tif')]
        for t in tifs[:1]:
            with rasterio.open(f'/vsizip/{z}/{t}') as s2:
                w = rasterio.windows.from_bounds(*BOX, transform=s2.transform).round_offsets().round_lengths()
                a = s2.read(1, window=w, boundless=True, fill_value=s2.nodata if s2.nodata is not None else -9999).astype('float32'); tr = s2.window_transform(w); nd = s2.nodata
            if nd is not None: a[a == nd] = -9999
            prof = dict(driver='GTiff', height=a.shape[0], width=a.shape[1], count=1, dtype='float32', crs='EPSG:4326', transform=tr, nodata=-9999, compress='deflate', predictor=3, tiled=True)
            with rasterio.open(P(d, f'{var.lower()}_kwh_per_hari.tif'), 'w', **prof) as o: o.write(a, 1)
            n += 1
        os.remove(z)
    if n == 0: raise IOError('unduhan Global Solar Atlas tidak tersedia')
    open(P(d, 'SIAP'), 'w').write(str(n))
GWA_LAYER = [('wind-speed', 10), ('wind-speed', 50), ('wind-speed', 100), ('wind-speed', 150), ('wind-speed', 200), ('power-density', 100), ('capacity-factor_IEC2', None)]
def angin():
    d = P(F4, 'angin'); os.makedirs(d, exist_ok=True); n = 0
    for lay, h in GWA_LAYER:
        url = f'https://globalwindatlas.info/api/gis/country/IDN/{lay}' + (f'/{h}' if h else '')
        try: unduh(url, P(d, f'{lay}{"_" + str(h) + "m" if h else ""}.tif')); n += 1
        except Exception as e: log('   GWA lewati', lay, h, repr(e)[:80])
    if n == 0: raise IOError('Global Wind Atlas tidak bisa diunduh')
def waktu_tempuh():
    d = P(F4, 'waktu_tempuh')
    if os.path.exists(P(d, 'SIAP')): return
    shutil.rmtree(d, ignore_errors=True); os.makedirs(d, exist_ok=True)
    j = ambil_json('https://api.figshare.com/v2/articles/7638134/files?page_size=100')
    pilih = {'travel_time_to_cities_9.tif': 'kota_50rb_100rb', 'travel_time_to_cities_8.tif': 'kota_100rb_200rb', 'travel_time_to_cities_6.tif': 'kota_500rb_1jt',
             'travel_time_to_cities_4.tif': 'kota_1jt_5jt', 'travel_time_to_ports_5.tif': 'pelabuhan_kecil', 'travel_time_to_ports_3.tif': 'pelabuhan_sedang', 'travel_time_to_ports_1.tif': 'pelabuhan_besar'}
    n = 0
    for f in j:
        if f['name'] in pilih:
            src = '/vsicurl/' + f['download_url']
            try:
                with rasterio.open(src) as s:
                    w = rasterio.windows.from_bounds(*BOX, transform=s.transform).round_offsets().round_lengths()
                    a = s.read(1, window=w); prof = s.profile.copy(); prof.update(height=a.shape[0], width=a.shape[1], transform=s.window_transform(w), compress='deflate', driver='GTiff', tiled=True, blockxsize=256, blockysize=256)
            except Exception:
                tf = unduh(f['download_url'], P(d, '_' + f['name']))
                with rasterio.open(tf) as s:
                    w = rasterio.windows.from_bounds(*BOX, transform=s.transform).round_offsets().round_lengths()
                    a = s.read(1, window=w); prof = s.profile.copy(); prof.update(height=a.shape[0], width=a.shape[1], transform=s.window_transform(w), compress='deflate', driver='GTiff', tiled=True, blockxsize=256, blockysize=256)
                os.remove(tf)
            with rasterio.open(P(d, '_tmp.tif'), 'w', **prof) as o: o.write(a, 1)
            os.replace(P(d, '_tmp.tif'), P(d, pilih[f['name']] + '.tif'))
            n += 1
    if n == 0: raise IOError('file waktu tempuh tidak ditemukan')
    open(P(d, 'SIAP'), 'w').write(str(n))
def siapkan_fase4():
    os.makedirs(F4, exist_ok=True)
    for nm, fn in [('GHSL', ghsl), ('TerraClimate', terraclimate), ('Banjir JRC RP20-500', banjir_rp), ('Tsunami NOAA', tsunami_noaa), ('SPAM 2020', spam), ('GLW4', glw),
                   ('Sawit', sawit), ('Tambang', tambang), ('GEBCO', gebco), ('Surya', surya), ('Angin', angin), ('Waktu tempuh', waktu_tempuh),
                   ('LST MODIS', lst_modis), ('NDVI MODIS', ndvi_modis)]:
        siap(nm, fn)
    for nm, fn in [('Esri LULC', lambda: pc_cari('io-lulc-annual-v02', [110, -8, 110.1, -7.9], '2023-01-01/2023-12-31')),
                   ('Kanopi Meta', lambda: rasterio.open('/vsicurl/https://dataforgood-fb-data.s3.amazonaws.com/forests/v1/alsgedi_global_v6_float/tiles.geojson').close() if False else gpd.read_file('/vsicurl/https://dataforgood-fb-data.s3.amazonaws.com/forests/v1/alsgedi_global_v6_float/tiles.geojson', rows=1)),
                   ('Biomassa CCI', lambda: daftar_tautan(CCI, r'href="([^"]+\.tif)"')[:1] or (_ for _ in ()).throw(IOError('daftar CCI kosong')))]:
        siap(nm, fn)
    json.dump(STATUS, open(P(F4, 'status_sumber.json'), 'w'), indent=1)
    return STATUS
CCI = 'https://dap.ceda.ac.uk/neodc/esacci/biomass/data/agb/maps/v5.0/geotiff/2020/'
def muat_status():
    f = P(F4, 'status_sumber.json')
    if os.path.exists(f): STATUS.update(json.load(open(f)))

# ================= PER KAB/KOTA =================
RES10 = 0.0000898315   # ~10 m
IO_LEG = [(1, 'Air', '#419bdf'), (2, 'Pohon', '#397d49'), (4, 'Vegetasi tergenang', '#7a87c6'), (5, 'Tanaman pertanian', '#e49635'), (7, 'Terbangun', '#c4281b'),
          (8, 'Lahan terbuka', '#a59b8f'), (9, 'Salju/es', '#a8ebff'), (10, 'Awan', '#616161'), (11, 'Padang rumput/semak', '#e3e2c3')]
def grid_hemat(poly, res, maks=1.0e8):
    G = grid_wilayah(poly, res)
    while G.H * G.W > maks: res *= 2; G = grid_wilayah(poly, res)
    return G, res
def M_untuk(poly, G):
    m = f3.rasterkan([poly], G, all_touched=False).astype(bool)
    return m if m.sum() > 4 else f3.rasterkan([poly], G, all_touched=True).astype(bool)
def ringkas(stat, tema, arr, M, G, satuan, desc=None, cara='rata'):
    for i, a in enumerate(arr if isinstance(arr, list) else [arr]):
        v = a[M & np.isfinite(a)] if a.dtype.kind == 'f' else a[M]
        if not v.size: continue
        stat.append(dict(tema=tema, band=(desc[i] if desc else ''), satuan=satuan, rata=round(float(v.mean()), 3), minimum=round(float(v.min()), 3),
                         maksimum=round(float(v.max()), 3), jumlah=round(float(v.sum()), 2) if cara == 'jumlah' else None))

def p4_lulc(D, W, stat):
    G, res = grid_hemat(D.poly, RES10); M = M_untuk(D.poly, G); arrs, desc, rows = [], [], []
    for y in range(2017, 2024):
        feats = pc_cari('io-lulc-annual-v02', D.poly.bounds, f'{y}-01-01/{y}-12-31')
        a, n = mosaik([pc_href(f, 'data') for f in feats], G, 'near', dtype='uint8')
        if n == 0: continue
        arrs.append(a); desc.append(str(y))
        cnt = np.bincount(a[M].ravel(), minlength=12) * G.ha
        for k, l, _ in IO_LEG:
            if cnt[k] > 0: rows.append(dict(tahun=y, kode=k, kelas=l, luas_ha=round(cnt[k], 2)))
    if not arrs: D.prod.lewati('Tutupan lahan Esri', 'tidak ada ubin untuk wilayah ini'); return
    W.tif('tutupan_lahan_tahunan', 'tutupan_lahan_esri_io_10m_2017_2023', arrs, 'uint8', 0, f'Tutupan lahan tahunan Esri/Impact Observatory {desc[0]}-{desc[-1]} (satu band per tahun)',
          f'Mosaik ubin COG resmi (Microsoft Planetary Computer, koleksi io-lulc-annual-v02) diproyeksikan ke WGS 84 resolusi {round(res * 111320)} m, tetangga terdekat, dipotong batas wilayah.',
          ['io'], 'Karra dkk. (2021).', IO_LEG, 'Hasil klasifikasi otomatis Sentinel-2 (akurasi global sekitar 75-85%). Kelas berbeda dari WorldCover di fase 1.', desc=desc, G=G, M=M)
    df = pd.DataFrame(rows); W.csv('tutupan_lahan_tahunan', 'statistik_tutupan_lahan_per_tahun', df, 'Luas tiap kelas tutupan lahan per tahun (ha)', 'Jumlah piksel x luas piksel di dalam wilayah.', ['io'])
    if len(arrs) >= 2:
        a0, a1 = arrs[0][M], arrs[-1][M]; mat = pd.crosstab(pd.Series(a0).map({k: l for k, l, _ in IO_LEG}), pd.Series(a1).map({k: l for k, l, _ in IO_LEG})) * G.ha
        mat = mat.round(2).reset_index().rename(columns={'row_0': f'kelas_{desc[0]}'})
        W.csv('tutupan_lahan_tahunan', f'matriks_perubahan_{desc[0]}_{desc[-1]}', mat, f'Matriks perubahan tutupan lahan {desc[0]} ke {desc[-1]} (ha)', 'Baris = kelas tahun awal, kolom = kelas tahun akhir.', ['io'])
    del arrs; gc.collect()

def p4_ghsl(D, W, stat):
    d = P(F4, 'ghsl'); G = grid_wilayah(D.poly, 1 / 120); M = M_untuk(D.poly, G); ada = False
    for key, judul, sat in [('built_s', 'Luas area terbangun GHSL per sel 1 km (m2), 1975-2030', 'm2 per sel'), ('pop', 'Jumlah penduduk GHSL per sel 1 km, 1975-2030', 'jiwa per sel'),
                            ('built_v', 'Volume bangunan GHSL 2020 (m3 per sel 1 km)', 'm3 per sel'), ('built_h', 'Tinggi rata-rata bangunan GHSL 2018 (m)', 'm')]:
        f = P(d, f'{key}.tif')
        if not os.path.exists(f): continue
        with rasterio.open(f) as s: nb = s.count; desc = list(s.descriptions)
        arrs = [mosaik([f], G, 'near', band=b)[0] for b in range(1, nb + 1)]
        W.tif('permukiman_ghsl', f'ghsl_{key}_1km', arrs, 'float32', -9999, judul, 'Ubin global WGS 84 30 detik busur (~1 km) R2023A, dipotong batas wilayah. 2025 dan 2030 adalah proyeksi GHSL.',
              ['ghsl'], 'Pesaresi dkk. (2023); Schiavina dkk. (2023).', desc=desc, G=G, M=M, presisi=1)
        ringkas(stat, judul, arrs, M, G, sat, desc, 'jumlah' if key in ('built_s', 'pop', 'built_v') else 'rata'); ada = True
    if not ada: D.prod.lewati('GHSL', 'data nasional belum siap')

def p4_vegetasi(D, W, stat):
    # tinggi kanopi Meta (diringkas ke ~30 m)
    try:
        idx = gpd.read_file('/vsicurl/https://dataforgood-fb-data.s3.amazonaws.com/forests/v1/alsgedi_global_v6_float/tiles.geojson', bbox=D.poly.bounds)
        col = [c for c in idx.columns if c != 'geometry' and idx[c].astype(str).str.fullmatch(r'[0-3]+').all()]
        if not len(idx) or not col: raise IOError('indeks ubin kanopi tidak cocok')
        G = grid_wilayah(D.poly, RES10 * 3); M = M_untuk(D.poly, G)
        a, n = mosaik([f'/vsicurl/https://dataforgood-fb-data.s3.amazonaws.com/forests/v1/alsgedi_global_v6_float/chm/{q}.tif' for q in idx[col[0]].astype(str)], G, 'avg')
        if n:
            W.tif('vegetasi_karbon', 'tinggi_kanopi_meta_30m', a, 'float32', -9999, 'Tinggi kanopi pohon (m), dirata-rata ke ~30 m', 'Peta tinggi kanopi Meta/WRI 1 m diringkas (rata-rata) ke sel ~30 m dengan GDAL warp.',
                  ['chm'], 'Tolan dkk. (2024).', G=G, M=M, presisi=1); ringkas(stat, 'Tinggi kanopi (m)', a, M, G, 'm')
    except Exception as e: D.prod.lewati('Tinggi kanopi', repr(e)[:120])
    # biomassa ESA CCI 2020
    try:
        fs = [f for f in daftar_tautan(CCI, r'href="([^"]*AGB-MERGED-100m-2020[^"]*\.tif)"') if '_SD' not in f.upper()]
        pakai = []
        b = D.poly.bounds
        for f in fs:
            m = re.search(r'([NS])(\d+)([EW])(\d+)', os.path.basename(f))
            if not m: continue
            la = int(m.group(2)) * (1 if m.group(1) == 'N' else -1); lo = int(m.group(4)) * (1 if m.group(3) == 'E' else -1)
            if lo <= b[2] and lo + 10 >= b[0] and la - 10 <= b[3] and la >= b[1]: pakai.append('/vsicurl/' + urllib.parse.urljoin(CCI, f))
        G = grid_wilayah(D.poly, 1 / 1125); M = M_untuk(D.poly, G)
        a, n = mosaik(pakai, G, 'near')
        if not n: raise IOError('ubin biomassa tidak ada')
        W.tif('vegetasi_karbon', 'biomassa_dan_karbon_cci_2020_100m', [a, a * 0.47], 'float32', -9999, 'Biomassa di atas tanah (Mg/ha) dan karbon (Mg C/ha) tahun 2020',
              'ESA CCI Biomass v5.0 (100 m). Band 2 karbon = biomassa x 0,47 (fraksi karbon IPCC 2006).', ['cci'], 'Santoro dan Cartus (2024); IPCC 2006 Guidelines Vol. 4.', desc=['biomassa_Mg_ha', 'karbon_MgC_ha'], G=G, M=M, presisi=1)
        ringkas(stat, 'Biomassa di atas tanah 2020 (Mg/ha)', a, M, G, 'Mg/ha')
    except Exception as e: D.prod.lewati('Biomassa CCI', repr(e)[:120])
    # NDVI tahunan
    fs = sorted(glob.glob(P(F4, 'ndvi', 'ndvi_*.tif')))
    if fs:
        G = grid_wilayah(D.poly, 1 / 120); M = M_untuk(D.poly, G)
        arrs = [mosaik([f], G, 'near')[0] for f in fs]; desc = [os.path.basename(f)[5:9] for f in fs]
        W.tif('vegetasi_karbon', f'ndvi_tahunan_modis_{desc[0]}_{desc[-1]}', arrs, 'float32', -9999, f'NDVI rata-rata tahunan MODIS {desc[0]}-{desc[-1]} (~1 km)',
              'Rata-rata NDVI bulanan MOD13A3 v061 per tahun (piksel berawan sudah ditandai oleh produk), diproyeksikan ke WGS 84 ~1 km.', ['modis'], 'Didan (2021).', desc=desc, G=G, M=M, presisi=3)
        ringkas(stat, 'NDVI tahunan', arrs, M, G, 'indeks', desc)
    else: D.prod.lewati('NDVI MODIS', 'data nasional belum siap')

def p4_iklim(D, W, stat):
    G = grid_wilayah(D.poly, 1 / 24, 0.05); M = M_untuk(D.poly, G)
    for v, nm in TC_VAR:
        f = P(F4, 'terraclimate', f'{v}.nc')
        if not os.path.exists(f): continue
        try:
            src = f'netcdf:{f}:{v}'
            with rasterio.open(src) as s: nb = s.count
            arrs = [f3.isi_nan(mosaik([src], G, 'near', band=b)[0]) for b in range(1, nb + 1)]
            ag = np.nansum(arrs, axis=0) if v in ('aet', 'pet', 'def') else np.nanmean(arrs, axis=0)
            W.tif('iklim_lanjutan', f'terraclimate_{nm}_1991_2020', arrs + [ag], 'float32', -9999, f'TerraClimate {nm.replace("_", " ")}: normal bulanan 1991-2020',
                  f'Band 1-12 Januari-Desember, band 13 {"jumlah setahun" if v in ("aet", "pet", "def") else "rata-rata setahun"}. Resolusi ~4 km.', ['terra'], 'Abatzoglou dkk. (2018).',
                  desc=f3.NAMA_BULAN + ['tahunan'], G=G, M=M, presisi=2)
            ringkas(stat, f'TerraClimate {nm}', ag, M, G, nm.split('_')[-1])
        except Exception as e: D.prod.lewati(f'TerraClimate {v}', repr(e)[:100])
    fs = sorted(glob.glob(P(F4, 'lst', 'lst_*.tif')))
    if fs:
        G2 = grid_wilayah(D.poly, 1 / 120); M2 = M_untuk(D.poly, G2)
        arrs = [mosaik([f], G2, 'near')[0] for f in fs]; desc = [os.path.basename(f)[4:-4] for f in fs]
        W.tif('iklim_lanjutan', 'suhu_permukaan_lahan_modis', arrs, 'float32', -9999, 'Suhu permukaan lahan (LST) MODIS rata-rata tahunan, siang dan malam (derajat C)',
              'Rata-rata komposit 8 harian MOD11A2 v061 setahun, dikonversi dari Kelvin ke Celsius, ~1 km.', ['modis'], 'Wan, Hook dan Hulley (2021).', desc=desc, G=G2, M=M2, presisi=2)
        ringkas(stat, 'LST MODIS (C)', arrs, M2, G2, 'C', desc)
    # CHELSA
    try:
        base = 'https://os.zhdk.cloud.switch.ch/chelsav2/GLOBAL/climatologies'
        G3 = grid_wilayah(D.poly, 1 / 120, 0.02); M3 = M_untuk(D.poly, G3)
        for bio, nm, fx in [('bio1', 'suhu_rata_tahunan_C', lambda x: x * 0.1 - 273.15), ('bio12', 'curah_hujan_tahunan_mm', lambda x: x * 0.1)]:
            urls = [(f'{base}/1981-2010/bio/CHELSA_{bio}_1981-2010_V.2.1.tif', '1981-2010')] + \
                   [(f'{base}/2041-2070/MPI-ESM1-2-HR/{ss}/bio/CHELSA_{bio}_2041-2070_mpi-esm1-2-hr_{ss}_V.2.1.tif', f'2041-2070 {ss}') for ss in ['ssp126', 'ssp370', 'ssp585']]
            arrs, desc = [], []
            for u, dsc in urls:
                a, n = mosaik(['/vsicurl/' + u], G3, 'near', skala=False)
                if n:
                    if np.nanmedian(a) > 1000 or bio == 'bio12': a = fx(a)
                    arrs.append(a); desc.append(dsc)
            if arrs:
                W.tif('iklim_lanjutan', f'chelsa_{nm}_kini_dan_2050', arrs, 'float32', -9999, f'CHELSA {nm.replace("_", " ")}: 1981-2010 dan proyeksi 2041-2070',
                      'CHELSA v2.1 ~1 km. Proyeksi dari model iklim MPI-ESM1-2-HR (CMIP6) untuk skenario SSP1-2.6, SSP3-7.0, SSP5-8.5.', ['chelsa'], 'Karger dkk. (2017); Brun dkk. (2022).',
                      catatan='Proyeksi satu model iklim; ketidakpastian besar. Bandingkan dengan beberapa model untuk kajian serius.', desc=desc, G=G3, M=M3, presisi=2)
                ringkas(stat, f'CHELSA {nm}', arrs, M3, G3, nm.split('_')[-1], desc)
    except Exception as e: D.prod.lewati('CHELSA', repr(e)[:120])

def p4_bencana(D, W, stat):
    G = grid_wilayah(D.poly, 1 / 1200); M = M_untuk(D.poly, G); arrs, desc = [], []
    b = D.poly.bounds
    for rp in RP4:
        ts = []
        for f in glob.glob(P(F4, f'banjir_rp{rp}', '*.tif')):
            with rasterio.open(f) as s: bb = s.bounds
            if not (bb.left > b[2] or bb.right < b[0] or bb.bottom > b[3] or bb.top < b[1]): ts.append(f)
        if ts:
            a, n = mosaik(ts, G, 'near'); a[~np.isfinite(a)] = 0; arrs.append(a); desc.append(f'RP{rp}')
    if arrs:
        W.tif('bencana_lanjutan', 'bahaya_banjir_jrc_rp20_rp200_rp500_kedalaman_m', arrs, 'float32', -9999, 'Kedalaman genangan banjir sungai periode ulang 20, 200, dan 500 tahun (m)',
              'Ubin CEMS-GloFAS flood hazard v2.1 (~90 m) dipotong batas wilayah. Melengkapi RP10, 50, 100 di fase 2. 0 = tidak tergenang.', ['glofas'], 'EC JRC CEMS-GloFAS flood hazard maps v2.1.',
              catatan='Hanya banjir luapan sungai besar. Bukan peta resmi BNPB/InaRISK.', desc=desc, G=G, M=M, presisi=2)
        for a, dsc in zip(arrs, desc):
            stat.append(dict(tema='Luas tergenang banjir ' + dsc, band='', satuan='ha', jumlah=round(float(((a > 0) & M).sum() * G.ha), 2)))
    f = P(F4, 'tsunami.json')
    if os.path.exists(f):
        j = json.load(open(f)); lay = {}
        for jenis, nm, buf in [('runups', 'tsunami_lokasi_runup', 0.05), ('events', 'tsunami_kejadian_sumber', 2.7)]:
            df = pd.DataFrame(j.get(jenis, []))
            if df.empty or 'latitude' not in df: continue
            df = df.dropna(subset=['latitude', 'longitude'])
            g = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df.longitude, df.latitude), crs=4326)
            g = g[g.intersects(D.poly.buffer(buf))]
            if not len(g): continue
            keep = [c for c in ['year', 'month', 'day', 'locationName', 'eqMagnitude', 'maxWaterHeight', 'runupHt', 'distFromSource', 'deathsTotal', 'deaths', 'housesDestroyed', 'causeCode', 'eventValidity'] if c in g]
            g = g[keep + ['geometry']].rename(columns={'year': 'tahun', 'month': 'bulan', 'day': 'tanggal', 'locationName': 'lokasi', 'eqMagnitude': 'magnitudo_gempa', 'maxWaterHeight': 'tinggi_air_maks_m',
                                                       'runupHt': 'tinggi_runup_m', 'distFromSource': 'jarak_dari_sumber_km', 'deathsTotal': 'korban_jiwa_total', 'deaths': 'korban_jiwa',
                                                       'housesDestroyed': 'rumah_hancur', 'causeCode': 'kode_penyebab', 'eventValidity': 'validitas'})
            lay[nm] = g
        if lay:
            W.vek('bencana_lanjutan', 'riwayat_tsunami_noaa', lay, 'Riwayat tsunami (NOAA NCEI): lokasi runup di wilayah dan sumber kejadian dalam ~300 km',
                  'Data Global Historical Tsunami Database lewat API resmi NCEI.', ['noaa'], 'NOAA NCEI Global Historical Tsunami Database.', 'Catatan lama bisa kurang lengkap atau kurang tepat lokasinya.', shp=D.shp)

def p4_pertanian(D, W, stat):
    G = grid_wilayah(D.poly, 1 / 12, 0.0); M = M_untuk(D.poly, G)
    fs = glob.glob(P(F4, 'spam', '*.tif'))
    VAR = {'P': ('produksi_ton', 'Produksi (ton)'), 'H': ('luas_panen_ha', 'Luas panen (ha)'), 'A': ('luas_fisik_ha', 'Luas fisik (ha)'), 'Y': ('hasil_kg_ha', 'Hasil (kg/ha)')}
    rows = []
    for kv, (nm, judul) in VAR.items():
        sel = sorted(f for f in fs if re.search(rf'_{kv}_([A-Z]+)_A\.tif$', os.path.basename(f), re.I))
        arrs, desc = [], []
        for f in sel:
            crop = re.search(rf'_{kv}_([A-Z]+)_A\.tif$', os.path.basename(f), re.I).group(1).lower()
            a, n = mosaik([f], G, 'near')
            if n and np.nansum(a[M]) > 0:
                arrs.append(a); desc.append(crop)
                if kv in 'PHA': rows.append(dict(variabel=judul, komoditas=crop, total=round(float(np.nansum(a[M])), 1)))
        if arrs:
            W.tif('pertanian_ternak', f'spam2020_{nm}', arrs, 'float32', -9999, f'MapSPAM 2020: {judul} per komoditas (sel ~10 km)',
                  'Data SPAM 2020 semua teknologi (irigasi + tadah hujan), satu band per komoditas yang ada di wilayah ini (nama band = kode SPAM). Sel 5 menit busur.', ['spam'], 'IFPRI (2024) SPAM 2020.',
                  catatan='Hasil model alokasi statistik, bukan sensus; sel kasar sehingga tepi wilayah kurang tepat.', desc=desc, G=G, M=M, presisi=1)
    if rows: W.csv('pertanian_ternak', 'statistik_spam2020_per_komoditas', pd.DataFrame(rows), 'Total produksi, luas panen, dan luas fisik per komoditas di wilayah (SPAM 2020)', 'Jumlah nilai sel yang pusatnya di dalam wilayah.', ['spam'])
    fs = sorted(glob.glob(P(F4, 'glw', '[a-z]*.tif')))
    if fs:
        arrs, desc, rows = [], [], []
        for f in fs:
            a, n = mosaik([f], G, 'near')
            if n: arrs.append(a); desc.append(os.path.basename(f)[:-4]); rows.append(dict(ternak=desc[-1], perkiraan_ekor=round(float(np.nansum(a[M])))))
        if arrs:
            W.tif('pertanian_ternak', 'ternak_glw4_2015_ekor_per_sel', arrs, 'float32', -9999, 'Kepadatan ternak 2015 (perkiraan ekor per sel ~10 km)', 'FAO GLW4 2015 metode dasimetrik (DA), satu band per jenis ternak.',
                  ['glw'], 'Gilbert dkk. (2018); FAO GLW4.', catatan='Hasil model, bukan sensus ternak BPS.', desc=desc, G=G, M=M, presisi=1)
            W.csv('pertanian_ternak', 'statistik_ternak_glw4', pd.DataFrame(rows), 'Perkiraan jumlah ternak per jenis (GLW4 2015)', 'Jumlah nilai sel yang pusatnya di dalam wilayah.', ['glw'])
    else: D.prod.lewati('Ternak GLW4', 'data nasional belum siap')

def p4_kebun_tambang(D, W, stat):
    ts = []
    b = D.poly.bounds
    for f in glob.glob(P(F4, 'sawit', '**', '*.tif'), recursive=True):
        try:
            with rasterio.open(f) as s: bb = s.bounds
            if not (bb.left > b[2] or bb.right < b[0] or bb.bottom > b[3] or bb.top < b[1]): ts.append(f)
        except Exception: pass
    if ts:
        G, res = grid_hemat(D.poly, RES10); M = M_untuk(D.poly, G)
        a, n = mosaik(ts, G, 'near', dtype='uint8')
        LSW = [(1, 'Sawit industri (perusahaan)', '#7b3294'), (2, 'Sawit rakyat (smallholder)', '#c2a5cf'), (3, 'Bukan sawit', '#f7f7f7')]
        if n and np.isin(a[M], [1, 2]).any():
            a[a == 0] = 0
            W.tif('perkebunan_tambang', 'sawit_2019_10m', a, 'uint8', 0, 'Sebaran kebun sawit kanopi tertutup tahun 2019',
                  f'Peta global sawit dari Sentinel-1 dan Sentinel-2 (Descals dkk. 2021), resolusi {round(res * 111320)} m, dipotong batas wilayah.', ['sawit'], 'Descals dkk. (2021).', LSW,
                  'Kebun muda (kanopi belum tertutup) belum terpetakan.', G=G, M=M)
            for k, l, _ in LSW[:2]: stat.append(dict(tema='Luas ' + l, band='2019', satuan='ha', jumlah=round(float(((a == k) & M).sum() * G.ha), 2)))
    f = P(F4, 'tambang.gpkg')
    if os.path.exists(f):
        g = gpd.read_file(f, bbox=D.poly.bounds)
        g = r.potong_v(g, D.poly) if len(g) else g
        if len(g):
            g['luas_ha'] = (g.to_crs(6933).area / 1e4).round(2)
            W.vek('perkebunan_tambang', 'area_tambang_global_v2', {'area_tambang': g}, 'Poligon area tambang (Maus dkk. 2022, v2)', 'Poligon digitasi dari citra satelit, dipotong batas wilayah.',
                  ['tambang'], 'Maus dkk. (2022).', 'Mencakup lubang, timbunan, kolam, dan fasilitas tambang yang terlihat di citra sampai sekitar 2019.', shp=D.shp)
            stat.append(dict(tema='Luas area tambang', band='', satuan='ha', jumlah=round(float(g.luas_ha.sum()), 2)))

def p4_pesisir_energi_akses(D, W, stat):
    f = P(F4, 'gebco_indonesia.tif')
    pantai = f3.garis_pantai(D.poly, D.slug)
    if os.path.exists(f) and pantai is not None:
        G = grid_wilayah(D.poly, 1 / 240, 0.25); a, n = mosaik([f], G, 'near')
        Mb = np.isfinite(a)
        W.tif('pesisir_laut', 'batimetri_topografi_gebco_2024', a, 'float32', -9999, 'Batimetri dan topografi GEBCO 2024 di sekitar wilayah (m, negatif = di bawah laut)',
              'Grid GEBCO 2024 15 detik busur (~450 m), kotak wilayah ditambah 0,25 derajat ke segala arah.', ['gebco'], 'GEBCO Compilation Group (2024).',
              catatan='Bukan untuk navigasi. Untuk peta laut resmi pakai Pushidrosal.', G=G, M=Mb, presisi=0)
    for sub, grup, judul, src in [('surya', 'energi', 'Potensi energi surya Global Solar Atlas', ['gsa']), ('angin', 'energi', 'Potensi energi angin Global Wind Atlas', ['gwa']),
                                  ('waktu_tempuh', 'akses_lanjutan', 'Waktu tempuh ke kota dan pelabuhan (menit)', ['tt'])]:
        fs = sorted(glob.glob(P(F4, sub, '[!_]*.tif')))
        if not fs: D.prod.lewati(judul, 'data nasional belum siap'); continue
        with rasterio.open(fs[0]) as s: rs_ = max(abs(s.transform.a), 1 / 400)
        G = grid_wilayah(D.poly, rs_, 0.0); M = M_untuk(D.poly, G)
        for f in fs:
            a, n = mosaik([f], G, 'bil' if sub != 'waktu_tempuh' else 'near')
            if not n: continue
            nm = re.sub(r'[^a-z0-9]+', '_', os.path.basename(f)[:-4].lower()).strip('_')
            W.tif(grup, f'{sub}_{nm}', a, 'float32', -9999, f'{judul}: {nm.replace("_", " ")}', 'Raster resmi tingkat negara/global, dipotong batas wilayah.', src,
                  {'gsa': 'Global Solar Atlas 2.0 (Solargis, World Bank, ESMAP).', 'gwa': 'Global Wind Atlas 3 (DTU, World Bank, ESMAP).', 'tt': 'Nelson dkk. (2019).'}[src[0]], G=G, M=M, presisi=2)
            ringkas(stat, f'{judul} {nm}', a, M, G, '')

def sumber_siap():
    return sorted(k for k, v in STATUS.items() if v == 'siap')
def perlu_ulang4(dst):
    """True bila wilayah belum diproses fase 4, atau ada sumber nasional yang baru siap sejak terakhir diproses."""
    f = P(dst, 'SELESAI_FASE4.txt')
    if not os.path.exists(f): return True
    lama = set()
    for l in open(f, encoding='utf-8'):
        if l.startswith('sumber_siap: '): lama = set(json.loads(l[len('sumber_siap: '):]))
    return not set(sumber_siap()) <= lama
def olah4_wilayah(poly, slug_, rel, nama, shp=False):
    dst = P(CFG['OUT'], rel)
    if not perlu_ulang4(dst): log('lewati fase 4 (sudah)', nama); return
    t0 = time.time(); log('fase 4 mulai', nama)
    od = P(CFG['WORK'], 'f4out', slug_); shutil.rmtree(od, ignore_errors=True)
    D = type('D4', (), {})(); D.poly = shapely.make_valid(poly); D.slug = slug_; D.shp = shp; D.prod = prod = f3.Produk()
    W = f3.Penulis(od, None, None, prod); stat = []
    for nm, fn in [('tutupan lahan tahunan', p4_lulc), ('GHSL', p4_ghsl), ('vegetasi', p4_vegetasi), ('iklim', p4_iklim), ('bencana', p4_bencana),
                   ('pertanian dan ternak', p4_pertanian), ('kebun dan tambang', p4_kebun_tambang), ('pesisir, energi, akses', p4_pesisir_energi_akses)]:
        t1 = time.time()
        try: fn(D, W, stat)
        except Exception as e: prod.lewati(nm, 'galat: ' + repr(e)[:150]); log('  GALAT', nm, repr(e)[:200]); traceback.print_exc()
        log(f'  {nm} {time.time() - t1:.0f} dtk'); gc.collect()
    for k, v in STATUS.items():
        if str(v).startswith('gagal'): prod.lewati(k, 'sumber nasional gagal diunduh pada putaran ini')
    if stat: W.csv('statistik_fase4', 'statistik_fase4_wilayah', pd.DataFrame(stat), 'Ringkasan nilai tema fase 4 untuk wilayah ini', 'Rata-rata, minimum, maksimum, atau jumlah nilai sel di dalam wilayah.', sorted({k for p in prod.daftar for k in p['src']}))
    z = f3.kemas3(od, dst, nama, f'rupabumi_{slug_}', prod, grup_daftar=GRUP4, kepala='DATA TAMBAHAN (FASE 4)', label=LABEL4, sisip='f4_')
    open(P(dst, 'SELESAI_FASE4.txt'), 'w').write(f'{datetime.datetime.now().isoformat()}\n' + '\n'.join(z) + '\n' + '\n'.join(f'dilewati: {t} - {a}' for t, a in prod.dilewati) + '\n'
                                                 + 'sumber_siap: ' + json.dumps(sumber_siap()) + '\n')
    shutil.rmtree(od, ignore_errors=True); gc.collect()
    log(f'fase 4 selesai {nama}: {len(z)} zip, {time.time() - t0:.0f} dtk')
def jalankan_fase4(provinsi='semua', kabkota=None):
    muat_status(); B = P(CFG['CACHE'], 'batas_dasar.gpkg')
    prov = gpd.read_file(B, layer='provinsi').sort_values('kode_prov'); kab = gpd.read_file(B, layer='kabkota')
    if provinsi != 'semua': prov = prov[prov.kode_prov.isin([str(x) for x in provinsi])]
    gagal = []
    for _, p in prov.iterrows():
        ks = kab[kab.kode_prov == p.kode_prov]
        if kabkota: ks = ks[ks.slug.isin(kabkota)]
        for _, k in ks.iterrows():
            rel = P('paket', 'kabkota', p.slug, k.slug); d = P(CFG['OUT'], rel)
            if not perlu_ulang4(d) or not os.path.exists(P(d, 'SELESAI_FASE3.txt')): continue
            try: olah4_wilayah(k.geometry, k.slug, rel, f'{k.nama}, {p.nama}', shp=p.kode_prov in CFG['SHP_PROV'])
            except Exception as e: log('GAGAL fase 4', k.nama, repr(e)[:300]); gagal.append(k.nama); traceback.print_exc()
    log('FASE 4 SELESAI. Gagal:', gagal if gagal else 'tidak ada'); return gagal
