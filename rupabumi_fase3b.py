# RUPABUMI FASE 3B: peta olahan lanjutan per kab/kota, hanya dari data yang sudah ada (fase 1, 2, 3, dan 4 bila ada).
# Tahap A: risiko dan keterpaparan per jenis bencana, kerentanan, zona aman dan titik kumpul, kesesuaian 26 komoditas
#          dan ternak/perikanan, ringkasan komoditas, prioritas rehabilitasi, lahan cadangan, konflik penggunaan lahan.
# Semua hasil berlabel "hasil olahan Rupabumi" (indikatif, bukan data resmi). Metode, bobot, dan rujukan ditulis di BACA_SAYA.
# Tidak menulis nama atau email siapa pun ke file.
import os, io, re, gc, glob, json, math, time, shutil, zipfile, datetime, subprocess, traceback, warnings
import numpy as np, pandas as pd, geopandas as gpd, shapely, pyogrio, rasterio
from scipy import ndimage as ndi
import rupabumi_dataset as r
import rupabumi_fase3 as f3
from rupabumi_fase3 import skor, kelas5, gabung, teks_bobot, skor_wc, jarak, rasterkan, jumlah_titik, ke_grid, kelas_faktor
warnings.filterwarnings('ignore')
P = os.path.join; CFG = r.CFG; log = r.log
VERSI3B = 'ABC'          # tahap yang sudah ada di kode; wilayah diulang bila penandanya belum memuat semua tahap ini
REMOTE = os.environ.get('REMOTE', '')
f3.SUMBER.setdefault('usgs', ('USGS ANSS ComCat (katalog gempa)', 'Domain publik', 'U.S. Geological Survey, Earthquake Hazards Program. ANSS Comprehensive Earthquake Catalog (ComCat).'))
LABEL3B = 'Hasil olahan lanjutan Rupabumi, indikatif untuk referensi, bukan data resmi.'

GRUP3B = {
 'risiko_bencana': 'Risiko bencana per jenis (bahaya x kerentanan / kapasitas), kerentanan sosial dan fisik, kapasitas akses layanan, indeks multi bahaya',
 'keterpaparan': 'Penduduk terpapar per jenis bencana, jalan di zona bahaya, statistik keterpaparan dan risiko per kecamatan',
 'evakuasi': 'Zona relatif aman, jarak ke zona aman, dan titik kumpul indikatif',
 'kesesuaian_pangan_hortikultura': 'Kesesuaian lahan tanaman pangan dan hortikultura (13 komoditas)',
 'kesesuaian_perkebunan': 'Kesesuaian lahan tanaman perkebunan dan buah (7 komoditas)',
 'kesesuaian_ternak_perikanan': 'Kesesuaian lokasi sapi, kambing, ayam, tambak udang, tambak bandeng, kolam air tawar',
 'lahan_lanjutan': 'Komoditas paling sesuai, jumlah komoditas sesuai, prioritas rehabilitasi lahan kritis, lahan cadangan pertanian, konflik penggunaan lahan',
 'iklim_lanjutan': 'Iklim lanjutan dari CHIRPS dan DEM: tren dan anomali hujan, variabilitas, Koppen, Junghuhn, evapotranspirasi, neraca air, indeks kekeringan, musim tanam, erosivitas',
 'morfometri': 'Morfometri: geomorfon, kekasaran vektor, keterbukaan topografi, radiasi matahari potensial, TPI regional, morfometri sub-DAS, punggungan, kemiringan alur',
 'hidrologi_lanjutan': 'Hidrologi lanjutan: bilangan kurva SCS, limpasan, koefisien limpasan, debit puncak dan waktu konsentrasi sub-DAS, potensi air tanah, kondisi resapan, rawan genangan jalan, SPI',
 'hutan_lanjutan': 'Hutan lanjutan: hutan 2024, garis depan deforestasi, hotspot kehilangan hutan, hutan utuh, emisi karbon, koridor, laju deforestasi per kecamatan',
 'perubahan_lahan': 'Perubahan tutupan lahan Esri 2017-2023: matriks perubahan, ekspansi terbangun, alih fungsi, frekuensi perubahan, tutupan dominan, laju per kecamatan, proyeksi 2030',
 'jasa_ekosistem': 'Jasa ekosistem: penyedia pangan dan air, pengatur banjir dan iklim, habitat, rekreasi, pengendali erosi, daya dukung pangan per kecamatan',
 'permukiman_kota': 'Permukiman dan kota: tutupan bangunan, luas lantai, bangunan tinggi, indeks kekotaan, kemudahan jalan kaki, jarak ke ruang hijau, RTH dan pola kota per kecamatan, pulau panas kota',
 'akses_layanan': 'Akses layanan: waktu tempuh ke SD, SMP, SMA, puskesmas/klinik, rumah sakit, bank, kepadatan jalan dan simpang',
 'pesisir_energi': 'Pesisir dan energi: kemiringan pantai, rehabilitasi mangrove, wisata pantai, mikrohidro, PLTS atap dan lahan, PLTB angin, biomassa residu',
 'perencanaan': 'Perencanaan: fungsi kawasan SK Mentan, kesesuaian permukiman baru, industri, TPA, wisata alam, prioritas lokasi SD dan puskesmas baru',
 'statistik_skoring': 'Indeks pembangunan wilayah sederhana, peringkat kecamatan per tema, tipologi kecamatan (klaster)',
 'penduduk_lanjutan': 'Penduduk lanjutan: rasio jenis kelamin, proporsi kelompok umur, rasio ketergantungan proksi, penduduk di lereng curam, di dataran rendah pesisir, dan tanpa akses faskes, ringkasan per kecamatan',
}

# ---------------- masukan ----------------
LEWATI_ZIP = ('_olahan2_', '_kontur.zip', '_hillshade.zip', '_dem_copernicus_glo90.zip', '_curah_hujan_chirps_bulanan_')
def _ambil_zip(rel, zd):
    os.makedirs(zd, exist_ok=True)
    for z in glob.glob(P(CFG['OUT'], rel, '*.zip')):
        b = os.path.basename(z)
        if any(k in b for k in LEWATI_ZIP) or os.path.exists(P(zd, b)): continue
        try: shutil.copy(z, P(zd, b))
        except Exception: pass
    if REMOTE:
        cmd = ['rclone', 'copy', f'{REMOTE}/{rel}', zd, '--include', '*.zip', '--ignore-existing', '--transfers', '8', '-q']
        for k in LEWATI_ZIP: cmd[4:4] = ['--exclude', f'*{k}*']
        subprocess.run(cmd, check=False)
GEOM_SUF = re.compile(r'_(titik|garis|poligon)$'); BAG = re.compile(r'_bagian\d+$')
def _shp_ke_gpkg(xd, out_gpkg, kolom_bangunan=('luas_m2', 'tinggi_m')):
    """SHP hasil tahap 5 (nama kolom pendek) dikembalikan ke GeoPackage dengan nama kolom lengkap (dari kamus kolom)."""
    shps = sorted(glob.glob(P(xd, '*.shp')))
    if not shps: return 0
    kel = {}
    for s in shps:
        L = BAG.sub('', os.path.splitext(os.path.basename(s))[0]); kel.setdefault(L, []).append(s)
    n = 0
    for L, fs in kel.items():
        kam = None
        for cand in (L, GEOM_SUF.sub('', L)):
            k = P(xd, cand + '_kamus_kolom.csv')
            if os.path.exists(k):
                try:
                    kk = pd.read_csv(k)
                    if 'kolom_shp' in kk: kam = dict(zip(kk.kolom_shp, kk.kolom_lengkap)); break
                except Exception: pass
        gs = []
        for f in fs:
            cols = None
            if L.startswith('bangunan') and kam:
                inv = {v: k_ for k_, v in kam.items()}; cols = [inv[c] for c in kolom_bangunan if c in inv]
            g = pyogrio.read_dataframe(f, columns=cols)
            if kam: g = g.rename(columns=kam)
            gs.append(g)
        g = gpd.GeoDataFrame(pd.concat(gs, ignore_index=True), geometry='geometry', crs=4326)
        if len(g): pyogrio.write_dataframe(g, out_gpkg, layer=L, driver='GPKG', append=os.path.exists(out_gpkg)); n += 1
    return n
def siapkan_masukan3b(rel, slug_, tmp):
    shutil.rmtree(tmp, ignore_errors=True); zd = P(tmp, '_z'); _ambil_zip(rel, zd)
    pre = f'rupabumi_{slug_}_'; n = 0
    for z in sorted(glob.glob(P(zd, '*.zip'))):
        b = os.path.basename(z); tema = b[len(pre):-4] if b.startswith(pre) else b[:-4]
        xd = P(tmp, '_x', tema)
        try:
            with zipfile.ZipFile(z) as zz:
                for nm in zz.namelist():
                    if nm.startswith('shp/') or nm in ('BACA_SAYA.txt', 'LISENSI.txt'): continue
                    zz.extract(nm, xd)
        except Exception as e: log('  zip masukan rusak, dilewati:', b, repr(e)[:80]); continue
        for f in glob.glob(P(xd, '**', '*'), recursive=True):
            if not os.path.isfile(f): continue
            ext = os.path.splitext(f)[1].lower()
            if ext in ('.tif', '.gpkg', '.csv') and not f.endswith('_kamus_kolom.csv'):
                t = P(tmp, os.path.basename(f))
                if not os.path.exists(t): shutil.move(f, t)
        try: _shp_ke_gpkg(xd, P(tmp, tema + '.gpkg'))
        except Exception as e: log('  SHP gagal dibaca:', tema, repr(e)[:120])
        shutil.rmtree(xd, ignore_errors=True); os.remove(z); n += 1
    shutil.rmtree(zd, ignore_errors=True); shutil.rmtree(P(tmp, '_x'), ignore_errors=True)
    return n

# ---------------- bantu ----------------
def baca(D, pat, band=1, rs='near', desc=None):
    p = D.f(pat)
    if not p: return None
    if desc is not None:
        with rasterio.open(p) as s:
            ds = list(s.descriptions); band = ds.index(desc) + 1 if desc in ds else None
        if band is None: return None
    return ke_grid(p, D.G, band=band, rs=rs)
def kelas_bahaya(a):
    """Kelas bahaya 1-5; kelas 6 (badan air) dan 0 jadi 0."""
    if a is None: return None
    k = np.nan_to_num(a, nan=0).astype('int16'); k[(k < 1) | (k > 5)] = 0; return k.astype('uint8')
PROV_HRSL = {}          # kelompok penduduk HRSL dari paket provinsi (kab/kota hanya punya total)
def pop_grid(D, pat):
    p = D.f(pat)
    if not p:
        k = [v for g, v in PROV_HRSL.items() if g in pat]; p = k[0] if k else None
    if not p: return None
    from rasterio.windows import from_bounds
    b = D.poly.bounds
    with rasterio.open(p) as q:
        w = from_bounds(b[0] - 0.01, b[1] - 0.01, b[2] + 0.01, b[3] + 0.01, q.transform).round_offsets().round_lengths()
        w = w.intersection(rasterio.windows.Window(0, 0, q.width, q.height))
        a = q.read(1, window=w).astype('float32'); nd = q.nodata; t = q.window_transform(w)
    ok = np.isfinite(a) & (a > 0) & ((a != nd) if nd is not None else True); rr, cc = np.nonzero(ok)
    out = jumlah_titik(D.G, t.c + t.a * (cc + 0.5), t.f + t.e * (rr + 0.5), a[ok]).astype('float32'); out[~D.M] = 0; return out
def siapkan_prov_hrsl(pslug):
    PROV_HRSL.clear(); d = P(CFG['CACHE'], 'f3b_prov', pslug); os.makedirs(d, exist_ok=True)
    rel = P('paket', 'provinsi', pslug)
    for z in glob.glob(P(CFG['OUT'], rel, '*penduduk_meta_hrsl_30m_*.zip')):
        if not os.path.exists(P(d, os.path.basename(z))): shutil.copy(z, d)
    if REMOTE: subprocess.run(['rclone', 'copy', f'{REMOTE}/{rel}', d, '--include', '*penduduk_meta_hrsl_30m_*.zip', '--ignore-existing', '-q'], check=False)
    for z in glob.glob(P(d, '*.zip')):
        try:
            with zipfile.ZipFile(z) as zz:
                for nm in zz.namelist():
                    if nm.endswith('.tif') and not os.path.exists(P(d, os.path.basename(nm))): zz.extract(nm, d)
        except Exception as e: log('  zip HRSL provinsi rusak:', os.path.basename(z), repr(e)[:80])
    for f in glob.glob(P(d, '**', 'penduduk_meta_hrsl_30m_*.tif'), recursive=True):
        PROV_HRSL[os.path.basename(f)[len('penduduk_meta_hrsl_30m_'):-4]] = f
    log(f'  kelompok penduduk HRSL provinsi: {sorted(PROV_HRSL)}')
def rata_jendela(a, D, m=1000):
    k = max(1, int(round(m / D.res_m)))
    return ndi.uniform_filter(np.nan_to_num(a).astype('float32'), size=k, mode='constant')
def label_kecamatan(D):
    if D.kec is None or not len(D.kec): return None, None
    k = D.kec.reset_index(drop=True)
    lab = np.zeros(D.G.shape, 'int32')
    for i, g in enumerate(k.geometry.values):
        m = f3.rasterkan([g], D.G, all_touched=False).astype(bool); lab[m] = i + 1
    lab[~D.M] = 0; return lab, k
def per_kec(lab, n, v):
    return np.bincount(lab.ravel(), weights=np.nan_to_num(v).ravel().astype('float64'), minlength=n + 1)[1:]
L4 = [(1, 'S1 sangat sesuai', '#1a9850'), (2, 'S2 cukup sesuai', '#91cf60'), (3, 'S3 sesuai marginal', '#fee08b'), (4, 'N tidak sesuai', '#d73027')]
LR = [(1, 'Sangat rendah', '#1a9850'), (2, 'Rendah', '#a6d96a'), (3, 'Sedang', '#ffffbf'), (4, 'Tinggi', '#fdae61'), (5, 'Sangat tinggi', '#d73027')]
DJ = 'Djaenudin, D., Marwan, H., Subagjo, H. dan Hidayat, A. 2011. Petunjuk Teknis Evaluasi Lahan untuk Komoditas Pertanian. Balai Besar Litbang Sumberdaya Lahan Pertanian; FAO. 1976. A Framework for Land Evaluation. FAO Soils Bulletin 32.'

# ---------------- risiko bencana ----------------
BAHAYA = [('banjir', 'Banjir', 'olahan_kerawanan_banjir.tif'), ('longsor', 'Tanah longsor', 'olahan_kerawanan_longsor.tif'),
          ('kekeringan', 'Kekeringan', 'olahan_kerawanan_kekeringan.tif'), ('karhutla', 'Kebakaran hutan dan lahan', 'olahan_kerawanan_karhutla.tif')]
def bahaya_gempa(D, W):
    G = D.G; parts = []; nb = []
    js = baca(D, 'olahan_jarak_sesar_aktif.tif', band=2)
    parts.append((0.35, skor(js, [5, 10, 25, 50], [5, 4, 3, 2, 1]) if js is not None else None)); nb.append(('jarak ke sesar aktif', .35))
    ep = None; p = D.f('gempa_usgs.gpkg')
    if p:
        g = f3.baca_gpkg(p, None, ['magnitudo'])
        if g is not None and len(g):
            g = g[g.magnitudo >= 5]
            if len(g):
                Gk = G.dengan_res(0.05); c = jumlah_titik(Gk, shapely.get_x(g.geometry.values), shapely.get_y(g.geometry.values))
                c = ndi.gaussian_filter(c, 2.0) / (Gk.m2 / 1e6) * 1e4          # kejadian M>=5 per 10.000 km2
                ep = f3._kegrid(c.astype('float32'), Gk, G); ep = f3.isi_nan(ep)
    parts.append((0.35, skor(ep, [0.5, 1, 2, 4], [1, 2, 3, 4, 5]) if ep is not None else None)); nb.append(('kepadatan episenter M >= 5 sejak 1900 (USGS)', .35))
    amp = skor(D.lereng_pct, [1, 3, 8, 15], [5, 4, 3, 2, 1])         # proksi Vs30 dari lereng (Wald dan Allen 2007): datar = tanah lunak
    parts.append((0.30, amp)); nb.append(('amplifikasi tanah (proksi lereng, Wald dan Allen 2007)', .30))
    if parts[0][1] is None and parts[1][1] is None: D.prod.lewati('Bahaya gempa', 'tidak ada sesar dan episenter di sekitar wilayah'); return None
    S, _ = gabung(parts); k = kelas5(S)
    W.tif('risiko_bencana', 'olahan2_bahaya_gempa_indikatif', k, 'uint8', 0, 'Bahaya guncangan gempa bumi (indikatif, 5 kelas)',
          f'Overlay skor berbobot: {teks_bobot(nb, parts)}. Kelas interval sama dari skor 1-5.', ['gem', 'cop', 'usgs'],
          'Wald, D. J. dan Allen, T. I. 2007. Topographic slope as a proxy for seismic site conditions and amplification. BSSA 97(5): 1379-1395; katalog USGS ComCat.', LR,
          'Sangat indikatif. Bukan peta bahaya gempa resmi (Peta Sumber dan Bahaya Gempa Indonesia 2017, PuSGeN). Tidak memodelkan percepatan tanah.')
    return k
def bahaya_tsunami(D, W):
    if not D.pesisir: return None
    jp = f3.jarak_vektor([D.pantai], D, 0.0)
    s = (skor(D.Zf, [3, 5, 10, 20], [5, 4, 3, 2, 1]) * 0.6 + skor(jp, [500, 1000, 3000, 5000], [5, 4, 3, 2, 1]) * 0.4)
    k = kelas5(s); k[(D.Zf > 30) | (jp > 10000)] = 1
    W.tif('risiko_bencana', 'olahan2_bahaya_tsunami_bertingkat', k, 'uint8', 0, 'Bahaya tsunami bertingkat 5 kelas (indikatif)',
          'Skor elevasi (< 3, 3-5, 5-10, 10-20, > 20 m; bobot 60%) dan jarak dari pantai (< 0,5, 0,5-1, 1-3, 3-5, > 5 km; bobot 40%). Di atas 30 m atau lebih dari 10 km dari pantai = sangat rendah.',
          ['cop', 'osm'], 'Pendekatan elevasi-jarak pantai, lihat Perka BNPB No. 2 Tahun 2012.', LR,
          'SANGAT INDIKATIF. Tidak memodelkan sumber gempa dan gelombang. Untuk evakuasi pakai peta resmi BNPB/BMKG/InaRISK.')
    D.jp = jp; return k
def bahaya_abrasi(D):
    if not D.pesisir: return None
    kc = baca(D, 'olahan_kerentanan_pesisir_indikatif.tif', band=1)
    if kc is None: return None
    k = np.select([kc == 1, kc == 2, kc == 3], [2, 3, 4], 0).astype('uint8')
    gp = baca(D, 'olahan_perubahan_garis_pantai_1984_2021.tif')
    if gp is not None: k[(jarak(gp == 1, D.G) <= 500) & (k > 0)] = 5
    return k
def bahaya_gunung_api(D):
    p = D.f('olahan_kebencanaan.gpkg') or D.f('olahan_radius_gunung_api_indikatif.gpkg')
    g = f3.baca_gpkg(p, 'gunung_api') if p else None
    if g is None or not len(g): return None
    js = f3.jarak_vektor(g.geometry.representative_point().values, D, 0.3) / 1000
    k = np.select([js <= 3, js <= 5, js <= 10, js <= 15, js <= 30], [5, 4, 3, 2, 1], 0).astype('uint8')
    return k if k.any() else None
def produk_risiko(D, W):
    G, M = D.G, D.M; res = f'{D.res_m} m'; out = {}
    pop = D.pop if D.pop is not None else np.zeros(G.shape, 'float32')
    km2 = G.m2 / 1e6
    dens = rata_jendela(pop, D) / km2                                   # jiwa/km2 (rata-rata jendela 1 km)
    rent = None
    a = pop_grid(D, 'penduduk_meta_hrsl_30m_lansia_60plus.tif'); b = pop_grid(D, 'penduduk_meta_hrsl_30m_balita.tif')
    if a is not None and b is not None:
        rent = rata_jendela(a + b, D) / np.maximum(rata_jendela(pop, D), 1e-6) * 100
        rent[rata_jendela(pop, D) <= 0] = 0
    bld = rata_jendela(D.bld_n, D) / G.ha if D.bld_n is not None else None   # bangunan/ha
    parts = [(0.4, skor(dens, [50, 250, 1000, 5000], [1, 2, 3, 4, 5])), (0.2, skor(rent, [10, 15, 20, 25], [1, 2, 3, 4, 5]) if rent is not None else None),
             (0.4, skor(bld, [1, 5, 15, 30], [1, 2, 3, 4, 5]) if bld is not None else None)]
    nb = [('kepadatan penduduk', .4), ('proporsi lansia + balita', .2), ('kepadatan bangunan', .4)]
    V, _ = gabung(parts); V = np.where((dens < 1) & ((bld < 0.01) if bld is not None else True), 1.0, V).astype('float32')
    W.tif('risiko_bencana', 'olahan2_kerentanan_sosial_fisik', [kelas5(V), V], 'float32', -9999, 'Kerentanan sosial dan fisik (indeks 1-5 dan kelas)',
          f'Skor berbobot dalam jendela 1 km: {teks_bobot(nb, parts)}. Ambang kepadatan 50, 250, 1.000, 5.000 jiwa/km2; kelompok rentan 10, 15, 20, 25%; bangunan 1, 5, 15, 30 per ha. Wilayah tanpa penduduk dan bangunan = 1.',
          ['hrsl', 'osm'], 'Komponen kerentanan sosial dan fisik mengikuti Perka BNPB No. 2 Tahun 2012 tentang Pedoman Umum Pengkajian Risiko Bencana, disederhanakan.', LR,
          'Tanpa data kemiskinan dan disabilitas.', desc=['kelas', 'indeks'], presisi=2)
    if rent is not None:
        W.tif('risiko_bencana', 'olahan2_proporsi_kelompok_rentan_persen', rent, 'float32', -9999, 'Proporsi lansia (60+) dan balita terhadap total penduduk (%), jendela 1 km',
              'Jumlah penduduk model HRSL lansia 60+ dan balita dibagi total penduduk dalam jendela bergerak 1 km.', ['hrsl'], '', presisi=1)
    wt = baca(D, 'olahan_waktu_tempuh_motor_menit.tif', desc='faskes')
    C = skor(wt, [15, 30, 60, 120], [5, 4, 3, 2, 1]) if wt is not None else np.full(G.shape, 3.0, 'float32')
    if wt is not None:
        W.tif('risiko_bencana', 'olahan2_kapasitas_akses_faskes', kelas5(C).astype('uint8'), 'uint8', 0, 'Kapasitas (proksi): kemudahan menjangkau fasilitas kesehatan',
              'Waktu tempuh motor ke faskes terdekat (fase 3): <= 15 menit = 5 (kapasitas sangat tinggi), 15-30 = 4, 30-60 = 3, 60-120 = 2, > 120 = 1.', ['osm', 'poi'], 'Perka BNPB No. 2 Tahun 2012 (komponen kapasitas), proksi akses layanan.',
              [(1, 'Sangat rendah', '#d73027'), (2, 'Rendah', '#fdae61'), (3, 'Sedang', '#ffffbf'), (4, 'Tinggi', '#a6d96a'), (5, 'Sangat tinggi', '#1a9850')])
    H = {}
    for kode, nama, f in BAHAYA:
        k = kelas_bahaya(baca(D, f))
        if k is not None and k.any(): H[kode] = (nama, k)
    for kode, nama, fn in [('gempa', 'Gempa bumi', lambda: bahaya_gempa(D, W)), ('tsunami', 'Tsunami', lambda: bahaya_tsunami(D, W)),
                           ('abrasi', 'Abrasi pantai', lambda: bahaya_abrasi(D)), ('gunung_api', 'Letusan gunung api', lambda: bahaya_gunung_api(D))]:
        try:
            k = fn()
            if k is not None and k.any(): H[kode] = (nama, k)
        except Exception as e: D.prod.lewati(f'Bahaya {nama}', repr(e)[:120])
    if not H: D.prod.lewati('Risiko bencana', 'tidak ada peta bahaya'); return out
    for kode, (nama, k) in H.items():
        RI = np.where(k > 0, k * V / np.maximum(C, 1), 0).astype('float32')
        kr = np.where(k > 0, np.digitize(RI, [1, 2.5, 5, 9]) + 1, 0).astype('uint8')
        W.tif('risiko_bencana', f'olahan2_risiko_{kode}', [kr, RI], 'float32', -9999, f'Risiko {nama.lower()} (indikatif, 5 kelas)',
              f'Indeks risiko = bahaya (kelas 1-5) x kerentanan (indeks 1-5) / kapasitas (skor 1-5). Kelas: <= 1 sangat rendah, 1-2,5 rendah, 2,5-5 sedang, 5-9 tinggi, > 9 sangat tinggi. Resolusi {res}.',
              ['cop', 'hrsl', 'osm', 'poi'], 'R = H x V / C, Perka BNPB No. 2 Tahun 2012; UNDRR (2017) terminologi risiko bencana.', LR,
              'Indikatif. Bukan kajian risiko bencana resmi (KRB) BNPB/BPBD.', desc=['kelas', 'indeks'], presisi=2)
        tp = np.where(k >= 4, pop, 0).astype('float32')
        W.tif('keterpaparan', f'olahan2_penduduk_terpapar_{kode}', tp, 'float32', -9999, f'Penduduk di zona bahaya {nama.lower()} tinggi dan sangat tinggi (jiwa per sel)',
              f'Penduduk model per sel ({res}) pada sel dengan kelas bahaya 4-5; sel lain 0.', ['hrsl'], '', presisi=2)
        out[kode] = (nama, k, kr)
    km = np.maximum.reduce([v[1] for v in out.values()]); jm = sum((v[1] >= 4).astype('uint8') for v in out.values())
    W.tif('risiko_bencana', 'olahan2_indeks_multi_bahaya', [km, jm], 'uint8', 0, 'Indeks multi bahaya: kelas bahaya tertinggi dan jumlah jenis bahaya tinggi',
          f'Band 1 = kelas tertinggi dari {len(out)} jenis bahaya ({", ".join(v[0].lower() for v in out.values())}); band 2 = jumlah jenis bahaya berkelas 4-5 di sel itu.', ['cop', 'osm'], '', LR, desc=['kelas_maks', 'jumlah_bahaya_tinggi'])
    # statistik per kecamatan
    lab, kec = label_kecamatan(D)
    rows = []
    if lab is not None:
        n = len(kec); bn = D.bld_n if D.bld_n is not None else np.zeros(G.shape)
        g = kec[['nama', 'geometry']].copy(); g['penduduk'] = per_kec(lab, n, pop).round()
        for kode, (nama, k, kr) in out.items():
            for kl in range(1, 6):
                rows += [dict(kecamatan=kec.nama.iloc[i], bahaya=nama, kelas_bahaya=kl, penduduk=round(float(v)), bangunan=round(float(b_)))
                         for i, (v, b_) in enumerate(zip(per_kec(lab, n, np.where(k == kl, pop, 0)), per_kec(lab, n, np.where(k == kl, bn, 0))))]
            sel = per_kec(lab, n, (k > 0).astype('float32')); rr = per_kec(lab, n, np.where(k > 0, kr, 0))
            g[f'r_{kode}'] = np.round(rr / np.maximum(sel, 1), 2)
            g[f'pt_{kode}'] = per_kec(lab, n, np.where(k >= 4, pop, 0)).round()
        rk = [c for c in g.columns if c.startswith('r_')]
        g['risiko_rata'] = g[rk].mean(axis=1).round(2); g['peringkat'] = g.risiko_rata.rank(ascending=False, method='min').astype(int)
        W.vek('keterpaparan', 'olahan2_risiko_per_kecamatan', {'risiko_kecamatan': g}, 'Ringkasan risiko dan penduduk terpapar per kecamatan',
              'r_<bahaya> = rata-rata kelas risiko (1-5) sel berpenduduk di kecamatan; pt_<bahaya> = penduduk di kelas bahaya 4-5; peringkat 1 = risiko rata-rata tertinggi.', ['hrsl', 'osm'], '', shp=D.shp)
        W.csv('keterpaparan', 'statistik_keterpaparan_per_bahaya_kecamatan', pd.DataFrame(rows), 'Penduduk dan bangunan per kelas bahaya, per kecamatan, untuk 8 jenis bahaya',
              'Penjumlahan penduduk model dan jumlah bangunan pada sel tiap kelas bahaya.', ['hrsl', 'osm'])
    # jalan di zona bahaya
    if D.jalan is not None and len(D.jalan):
        j = D.jalan[D.jalan.geom_type.isin(['LineString', 'MultiLineString'])].copy()
        if len(j):
            mid = j.geometry.interpolate(0.5, normalized=True); rr_, cc_ = G.rc(mid.x.values, mid.y.values)
            ok = (rr_ >= 0) & (rr_ < G.H) & (cc_ >= 0) & (cc_ < G.W); keep = np.zeros(len(j), bool)
            for kode, (nama, k, kr) in out.items():
                if kode not in ('banjir', 'longsor', 'tsunami', 'abrasi', 'gunung_api'): continue
                v = np.zeros(len(j), 'uint8'); v[ok] = k[rr_[ok], cc_[ok]]; j[f'b_{kode}'] = v; keep |= v >= 4
            j = j[keep]
            if len(j):
                W.vek('keterpaparan', 'olahan2_jalan_di_zona_bahaya', {'jalan_zona_bahaya': j[['nama', 'kelas_osm'] + [c for c in j.columns if c.startswith('b_')] + ['geometry']]},
                      'Ruas jalan yang titik tengahnya berada di zona bahaya banjir, longsor, tsunami, abrasi, atau gunung api tinggi (kelas 4-5)',
                      'Kelas bahaya diambil di titik tengah ruas. Kolom b_<bahaya> = kelas bahaya 1-5 (0 = tidak dinilai).', ['osm', 'cop'], shp=D.shp)
    D.H = out; D.V = V; D.dens = dens
    return out

def produk_evakuasi(D, W):
    G, M = D.G, D.M; H = getattr(D, 'H', {})
    if not H: return
    tidak = np.zeros(G.shape, bool)
    for kode in ('banjir', 'longsor', 'tsunami', 'gunung_api', 'abrasi'):
        if kode in H: tidak |= H[kode][1] >= 3
    kg = baca(D, 'olahan_potensi_genangan_hand.tif')
    if kg is not None: tidak |= np.isin(np.nan_to_num(kg).astype(int), [4, 5, 6])
    if D.wc is not None: tidak |= D.wc == 80
    aman = M & ~tidak & (D.lereng_pct < 15)
    lab, n = ndi.label(aman); minsel = max(1, int(1.0 / G.ha))          # minimal 1 ha
    if n:
        sz = np.bincount(lab.ravel()); aman &= sz[lab] >= minsel
    ja = jarak(aman, G); ja[~M] = np.nan
    LA = [(1, 'Relatif aman (bahaya rendah, lereng < 15%)', '#1a9850'), (2, 'Bukan zona aman', '#f46d43')]
    za = np.where(aman, 1, 2).astype('uint8')
    W.tif('evakuasi', 'olahan2_zona_relatif_aman', za, 'uint8', 0, 'Zona relatif aman dari banjir, longsor, tsunami, gunung api, dan abrasi',
          'Sel aman = kelas bahaya 1-2 untuk semua jenis bahaya tersebut, bukan potensi genangan HAND sedang-tinggi, lereng < 15%, bukan badan air, dan membentuk hamparan minimal 1 ha.',
          ['cop', 'osm', 'wc'], '', LA, 'Indikatif. Jalur dan tempat evakuasi resmi ditetapkan BPBD.')
    W.tif('evakuasi', 'olahan2_jarak_ke_zona_aman_m', ja, 'float32', -9999, 'Jarak garis lurus ke zona relatif aman terdekat (m)', 'Jarak Euklides dari tiap sel ke sel zona relatif aman terdekat.', ['cop', 'osm'], presisi=0)
    if D.poi is not None and len(D.poi):
        p = D.poi[D.poi.kelompok.isin(['pendidikan', 'ibadah', 'pemerintahan_layanan_publik'])].copy()
        if len(p):
            pt = p.geometry.representative_point(); rr, cc = G.rc(pt.x.values, pt.y.values)
            ok = (rr >= 0) & (rr < G.H) & (cc >= 0) & (cc < G.W); di = np.zeros(len(p), bool); di[ok] = aman[rr[ok], cc[ok]]
            p = p[di]; pt = pt[di]
            if len(p):
                pop = D.pop if D.pop is not None else np.zeros(G.shape)
                k = max(1, int(round(1000 / D.res_m))); ps = ndi.uniform_filter(pop.astype('float64'), size=2 * k + 1, mode='constant') * (2 * k + 1) ** 2
                rr, cc = G.rc(pt.x.values, pt.y.values)
                p = gpd.GeoDataFrame({'nama': p.nama.values, 'jenis': p.kelompok.values, 'penduduk_1km': np.round(ps[rr, cc]).astype(int)}, geometry=pt.values, crs=4326)
                W.vek('evakuasi', 'olahan2_titik_kumpul_indikatif', {'titik_kumpul': p}, 'Calon titik kumpul indikatif (sekolah, tempat ibadah, kantor layanan publik di zona relatif aman)',
                      'POI Overture kelompok pendidikan, ibadah, dan pemerintahan/layanan publik yang berada di zona relatif aman. penduduk_1km = penduduk model dalam kotak sekitar 2 x 2 km.',
                      ['poi', 'osm', 'cop'], '', 'Calon saja; kelayakan bangunan dan kapasitas belum dinilai.', shp=D.shp)

# ---------------- kesesuaian komoditas ----------------
def R(*x): return [list(x[0]), list(x[1]), list(x[2])]
L8 = R([(0, 8)], [(8, 15)], [(15, 25)]); L30 = R([(0, 8)], [(8, 15)], [(15, 30)])
KS2 = {
 # pangan dan hortikultura
 'padi_gogo': dict(nama='Padi gogo', g='kesesuaian_pangan_hortikultura', suhu=R([(24, 29)], [(22, 24), (29, 32)], [(18, 22), (32, 35)]), ch=R([(1500, 2500)], [(1200, 1500), (2500, 3500)], [(900, 1200), (3500, 4500)]), lereng=L8, ph=R([(5.5, 7.5)], [(5.0, 5.5), (7.5, 8.0)], [(4.5, 5.0), (8.0, 8.5)]), banjir=True),
 'kedelai': dict(nama='Kedelai', g='kesesuaian_pangan_hortikultura', suhu=R([(23, 25)], [(20, 23), (25, 28)], [(18, 20), (28, 32)]), ch=R([(1200, 2500)], [(900, 1200), (2500, 3500)], [(700, 900), (3500, 4500)]), lereng=L8, ph=R([(5.5, 7.5)], [(5.0, 5.5), (7.5, 7.8)], [(4.5, 5.0), (7.8, 8.5)]), banjir=True),
 'kacang_tanah': dict(nama='Kacang tanah', g='kesesuaian_pangan_hortikultura', suhu=R([(25, 27)], [(20, 25), (27, 30)], [(18, 20), (30, 34)]), ch=R([(1200, 2500)], [(900, 1200), (2500, 3500)], [(700, 900), (3500, 4500)]), lereng=L8, ph=R([(6.0, 7.0)], [(5.0, 6.0), (7.0, 7.5)], [(4.5, 5.0), (7.5, 8.0)]), liat=R([(10, 35)], [(5, 10), (35, 50)], [(0, 5), (50, 60)]), banjir=True),
 'ubi_jalar': dict(nama='Ubi jalar', g='kesesuaian_pangan_hortikultura', suhu=R([(22, 25)], [(20, 22), (25, 30)], [(18, 20), (30, 35)]), ch=R([(1000, 2000)], [(800, 1000), (2000, 3000)], [(600, 800), (3000, 4000)]), lereng=L8, ph=R([(5.5, 7.5)], [(5.0, 5.5), (7.5, 8.0)], [(4.5, 5.0), (8.0, 8.5)]), banjir=True),
 'sorgum': dict(nama='Sorgum', g='kesesuaian_pangan_hortikultura', suhu=R([(24, 30)], [(22, 24), (30, 34)], [(20, 22), (34, 36)]), ch=R([(900, 1800)], [(700, 900), (1800, 2500)], [(500, 700), (2500, 3500)]), lereng=L8, ph=R([(5.5, 7.5)], [(5.0, 5.5), (7.5, 8.0)], [(4.5, 5.0), (8.0, 8.5)]), banjir=True),
 'kentang': dict(nama='Kentang', g='kesesuaian_pangan_hortikultura', suhu=R([(15, 20)], [(13, 15), (20, 23)], [(10, 13), (23, 25)]), ch=R([(1200, 2500)], [(1000, 1200), (2500, 3500)], [(800, 1000), (3500, 4500)]), lereng=L30, ph=R([(5.0, 6.5)], [(4.5, 5.0), (6.5, 7.0)], [(4.0, 4.5), (7.0, 7.5)]), banjir=True),
 'cabai': dict(nama='Cabai', g='kesesuaian_pangan_hortikultura', suhu=R([(21, 27)], [(16, 21), (27, 28)], [(14, 16), (28, 30)]), ch=R([(1200, 2500)], [(900, 1200), (2500, 3000)], [(700, 900), (3000, 4000)]), lereng=L8, ph=R([(6.0, 7.6)], [(5.5, 6.0), (7.6, 8.0)], [(5.0, 5.5), (8.0, 8.5)]), banjir=True),
 'bawang_merah': dict(nama='Bawang merah', g='kesesuaian_pangan_hortikultura', suhu=R([(25, 32)], [(20, 25), (32, 35)], [(13, 20), (35, 40)]), ch=R([(1000, 2000)], [(800, 1000), (2000, 2500)], [(600, 800), (2500, 3500)]), lereng=L8, ph=R([(6.0, 7.8)], [(5.5, 6.0), (7.8, 8.0)], [(5.0, 5.5), (8.0, 8.5)]), banjir=True),
 'tomat': dict(nama='Tomat', g='kesesuaian_pangan_hortikultura', suhu=R([(18, 26)], [(16, 18), (26, 30)], [(13, 16), (30, 35)]), ch=R([(1200, 2500)], [(900, 1200), (2500, 3000)], [(700, 900), (3000, 4000)]), lereng=L8, ph=R([(6.0, 7.6)], [(5.5, 6.0), (7.6, 8.0)], [(5.0, 5.5), (8.0, 8.5)]), banjir=True),
 'kubis': dict(nama='Kubis', g='kesesuaian_pangan_hortikultura', suhu=R([(15, 24)], [(13, 15), (24, 28)], [(10, 13), (28, 30)]), ch=R([(1200, 2500)], [(1000, 1200), (2500, 3500)], [(800, 1000), (3500, 4500)]), lereng=L30, ph=R([(6.0, 7.5)], [(5.5, 6.0), (7.5, 8.0)], [(5.0, 5.5), (8.0, 8.5)]), banjir=True),
 'pisang': dict(nama='Pisang', g='kesesuaian_pangan_hortikultura', suhu=R([(25, 27)], [(22, 25), (27, 30)], [(18, 22), (30, 35)]), ch=R([(1500, 2500)], [(1250, 1500), (2500, 3000)], [(1000, 1250), (3000, 4000)]), lereng=L30, ph=R([(5.6, 7.5)], [(5.2, 5.6), (7.5, 8.0)], [(4.5, 5.2), (8.0, 8.5)]), banjir=True),
 'nanas': dict(nama='Nanas', g='kesesuaian_pangan_hortikultura', suhu=R([(22, 32)], [(20, 22), (32, 34)], [(18, 20), (34, 35)]), ch=R([(1200, 2500)], [(1000, 1200), (2500, 3000)], [(800, 1000), (3000, 4000)]), lereng=L8, ph=R([(5.0, 6.5)], [(4.5, 5.0), (6.5, 7.0)], [(4.0, 4.5), (7.0, 7.5)]), banjir=True),
 'mangga': dict(nama='Mangga', g='kesesuaian_pangan_hortikultura', suhu=R([(24, 28)], [(22, 24), (28, 32)], [(18, 22), (32, 36)]), ch=R([(1250, 1750)], [(1000, 1250), (1750, 2500)], [(750, 1000), (2500, 3500)]), lereng=L30, ph=R([(5.5, 7.8)], [(5.0, 5.5), (7.8, 8.0)], [(4.5, 5.0), (8.0, 8.5)]), banjir=True),
 # perkebunan dan buah tahunan
 'kopi_arabika': dict(nama='Kopi arabika', g='kesesuaian_perkebunan', suhu=R([(16, 22)], [(15, 16), (22, 24)], [(14, 15), (24, 26)]), ch=R([(1500, 2500)], [(1200, 1500), (2500, 3000)], [(1000, 1200), (3000, 3500)]), lereng=L30, ph=R([(5.6, 6.6)], [(5.3, 5.6), (6.6, 7.0)], [(5.0, 5.3), (7.0, 7.5)]), banjir=True),
 'teh': dict(nama='Teh', g='kesesuaian_perkebunan', suhu=R([(18, 23)], [(15, 18), (23, 26)], [(13, 15), (26, 28)]), ch=R([(2000, 3500)], [(1700, 2000), (3500, 4000)], [(1200, 1700), (4000, 5000)]), lereng=L30, ph=R([(4.5, 5.6)], [(4.0, 4.5), (5.6, 6.0)], [(3.5, 4.0), (6.0, 6.5)]), banjir=True),
 'cengkeh': dict(nama='Cengkeh', g='kesesuaian_perkebunan', suhu=R([(25, 28)], [(23, 25), (28, 32)], [(20, 23), (32, 35)]), ch=R([(1500, 2500)], [(1250, 1500), (2500, 3500)], [(1000, 1250), (3500, 4000)]), lereng=L30, ph=R([(5.5, 7.0)], [(5.0, 5.5), (7.0, 7.5)], [(4.5, 5.0), (7.5, 8.0)]), banjir=True),
 'pala': dict(nama='Pala', g='kesesuaian_perkebunan', suhu=R([(25, 28)], [(20, 25), (28, 32)], [(18, 20), (32, 35)]), ch=R([(2000, 3500)], [(1500, 2000), (3500, 4000)], [(1000, 1500), (4000, 5000)]), lereng=L30, ph=R([(5.5, 7.0)], [(5.0, 5.5), (7.0, 7.5)], [(4.5, 5.0), (7.5, 8.0)]), banjir=True),
 'lada': dict(nama='Lada', g='kesesuaian_perkebunan', suhu=R([(22, 30)], [(20, 22), (30, 34)], [(18, 20), (34, 36)]), ch=R([(2000, 3000)], [(1500, 2000), (3000, 4000)], [(1250, 1500), (4000, 5000)]), lereng=L30, ph=R([(5.5, 7.0)], [(5.0, 5.5), (7.0, 7.5)], [(4.5, 5.0), (7.5, 8.0)]), banjir=True),
 'durian': dict(nama='Durian', g='kesesuaian_perkebunan', suhu=R([(25, 28)], [(22, 25), (28, 32)], [(20, 22), (32, 35)]), ch=R([(1500, 2500)], [(1200, 1500), (2500, 3500)], [(1000, 1200), (3500, 4500)]), lereng=L30, ph=R([(5.5, 7.0)], [(5.0, 5.5), (7.0, 7.5)], [(4.5, 5.0), (7.5, 8.0)]), banjir=True),
 'tembakau': dict(nama='Tembakau', g='kesesuaian_perkebunan', suhu=R([(22, 28)], [(20, 22), (28, 32)], [(18, 20), (32, 35)]), ch=R([(1000, 2000)], [(800, 1000), (2000, 2500)], [(600, 800), (2500, 3500)]), lereng=L8, ph=R([(5.5, 6.5)], [(5.0, 5.5), (6.5, 7.5)], [(4.5, 5.0), (7.5, 8.0)]), banjir=True),
}
NAMA_FASE3 = {'padi_sawah': 'Padi sawah', 'jagung': 'Jagung', 'kelapa_sawit': 'Kelapa sawit', 'karet': 'Karet', 'kopi_robusta': 'Kopi robusta', 'kakao': 'Kakao', 'kelapa': 'Kelapa', 'ubi_kayu': 'Ubi kayu', 'tebu': 'Tebu'}

def iklim_dasar(D):
    ch = D.ch; bk = None
    p = D.f('curah_hujan_chirps_rata_bulanan_*.tif')
    if p:
        with rasterio.open(p) as s: nb = s.count
        if nb >= 12:
            bk = sum((ke_grid(p, D.G, band=b, rs='bil') < 60).astype('float32') for b in range(1, 13))
    return ch, bk
def produk_kesesuaian(D, W):
    G = D.G; soil = D.tanah; ch, bk = iklim_dasar(D); D.bk = bk
    if ch is None or 'ph_h2o' not in soil: D.prod.lewati('Kesesuaian komoditas', 'butuh CHIRPS dan SoilGrids fase 2'); return {}
    suhu = 26.3 - 0.6 * D.Zf / 100; hasil = {}
    tak = np.isin(D.wc, [50, 80]) if D.wc is not None else np.zeros(G.shape, bool)
    gen = baca(D, 'olahan_potensi_genangan_hand.tif'); gen = np.isin(np.nan_to_num(gen).astype(int), [5]) if gen is not None else None
    rows = []
    for kode, kr in KS2.items():
        f = [kelas_faktor(suhu, kr['suhu']), kelas_faktor(D.lereng_pct, kr['lereng']), kelas_faktor(soil['ph_h2o'], kr['ph']), kelas_faktor(ch, kr['ch'])]
        if 'liat' in kr and 'liat' in soil: f.append(kelas_faktor(soil['liat'], kr['liat']))
        if kr.get('banjir') and gen is not None: f.append(np.where(gen, 3, 1).astype('uint8'))
        k = np.maximum.reduce(f); k[tak] = 0; hasil[kode] = k
        W.tif(kr['g'], f'olahan2_kesesuaian_lahan_{kode}', k, 'uint8', 0, f'Kesesuaian lahan {kr["nama"]} (aktual, disederhanakan)',
              'Metode faktor pembatas: kelas akhir = kelas terburuk dari suhu udara (Braak: 26,3 - 0,6 x ketinggian/100 m), lereng, pH tanah 0-30 cm, curah hujan tahunan'
              + (', kadar liat' if 'liat' in kr else '') + (', dan genangan (HAND < 1 m dari fase 3 menjadi S3)' if gen is not None else '') + '. Terbangun dan badan air tidak dinilai (0).',
              ['cop', 'chirps', 'soil', 'wc'], DJ, L4, 'Ambang disarikan dan disederhanakan dari Djaenudin dkk. (2011) dan literatur agronomi; drainase, kedalaman efektif, KTK, dan kejenuhan basa belum dinilai.')
        for fk in ['suhu', 'ch', 'lereng', 'ph', 'liat']:
            if fk in kr:
                for i, kl in enumerate(['S1', 'S2', 'S3']):
                    rows.append(dict(komoditas=kr['nama'], faktor={'suhu': 'suhu (C)', 'ch': 'curah hujan (mm/th)', 'lereng': 'lereng (%)', 'ph': 'pH H2O', 'liat': 'liat (%)'}[fk], kelas=kl,
                                     rentang='; '.join(f'{a}-{b}' for a, b in kr[fk][i])))
    W.csv('kesesuaian_pangan_hortikultura', 'kriteria_kesesuaian_komoditas_tambahan', pd.DataFrame(rows), 'Kriteria kesesuaian lahan 20 komoditas tambahan', 'Ambang tiap faktor per komoditas. Di luar rentang S3 = N.', ['soil'], DJ)
    return hasil

def produk_ternak_ikan(D, W):
    G, M = D.G, D.M; wc = D.wc
    if wc is None: D.prod.lewati('Kesesuaian ternak dan perikanan', 'butuh ESA WorldCover'); return
    suhu = 26.3 - 0.6 * D.Zf / 100; soil = D.tanah; ch = D.ch
    jj = jarak(rasterkan(D.jalan.geometry.values, G).astype(bool), G) if D.jalan is not None and len(D.jalan) else np.full(G.shape, 5000.0, 'float32')
    jp = jarak(D.bld_n > 0, G) if D.bld_n is not None else np.full(G.shape, 2000.0, 'float32')
    bangunan_padat = (rata_jendela(D.bld_n, D, 300) / G.ha > 10) if D.bld_n is not None else np.zeros(G.shape, bool)
    hijau = ndi.uniform_filter(np.isin(wc, [20, 30, 40]).astype('float32'), size=max(1, int(2000 / D.res_m)))
    air = np.zeros(G.shape, bool)
    if D.air is not None and len(D.air): air |= rasterkan(D.air.geometry.values, G).astype(bool)
    air |= wc == 80; ja = jarak(air, G)
    bahaya_b = kelas_bahaya(baca(D, 'olahan_kerawanan_banjir.tif')); bb = bahaya_b if bahaya_b is not None else np.zeros(G.shape, 'uint8')
    tak = np.isin(wc, [50, 80, 95]); hutan = wc == 10
    def tulis(kode, nama, k, metode, src, ruj):
        k = k.astype('uint8'); k[tak | ~M] = 0
        W.tif('kesesuaian_ternak_perikanan', f'olahan2_kesesuaian_{kode}', k, 'uint8', 0, f'Kesesuaian lokasi {nama} (indikatif)', metode, src, ruj, L4,
              'Indikatif. Status lahan, tata ruang, dan izin lingkungan belum diperhitungkan. Mangrove, terbangun, dan badan air tidak dinilai.')
    # ternak ruminansia (padang/pakan, lereng, suhu, akses)
    for kode, nama, lmax in [('sapi', 'peternakan sapi', (8, 15, 25)), ('kambing', 'peternakan kambing', (15, 25, 40))]:
        f = [kelas_faktor(D.lereng_pct, R([(0, lmax[0])], [(lmax[0], lmax[1])], [(lmax[1], lmax[2])])),
             kelas_faktor(suhu, R([(20, 28)], [(18, 20), (28, 32)], [(15, 18), (32, 35)])),
             np.select([hijau >= 0.5, hijau >= 0.25, hijau >= 0.1], [1, 2, 3], 4).astype('uint8'),
             np.select([jj <= 2000, jj <= 5000, jj <= 10000], [1, 2, 3], 4).astype('uint8'), np.where(bb >= 4, 3, 1).astype('uint8'),
             np.where(hutan, 3, 1).astype('uint8')]
        tulis(kode, nama, np.maximum.reduce(f),
              f'Faktor pembatas: lereng (S1 < {lmax[0]}%, S2 < {lmax[1]}%, S3 < {lmax[2]}%), suhu udara (Braak; S1 20-28 C), sumber pakan = proporsi rumput/semak/lahan pertanian dalam radius sekitar 1 km (S1 >= 50%, S2 >= 25%, S3 >= 10%), jarak ke jalan (S1 <= 2 km, S2 <= 5, S3 <= 10 km), bahaya banjir tinggi = S3, hutan = S3.',
              ['cop', 'wc', 'osm'], 'Kriteria umum lokasi peternakan ruminansia (Permentan No. 404/Kpts/OT.210/6/2002 tentang Pedoman Perizinan dan Pendaftaran Usaha Peternakan; literatur agrostologi).')
    # ayam (kandang)
    f = [kelas_faktor(D.lereng_pct, R([(0, 8)], [(8, 15)], [(15, 25)])), np.select([jj <= 1000, jj <= 3000, jj <= 5000], [1, 2, 3], 4).astype('uint8'),
         np.select([jp >= 500, jp >= 250, jp >= 100], [1, 2, 3], 4).astype('uint8'), np.where(bangunan_padat, 4, 1).astype('uint8'),
         np.where(bb >= 4, 4, np.where(bb == 3, 2, 1)).astype('uint8'), kelas_faktor(suhu, R([(18, 28)], [(15, 18), (28, 32)], [(13, 15), (32, 34)]))]
    tulis('ayam', 'peternakan ayam (kandang)', np.maximum.reduce(f),
          'Faktor pembatas: lereng (S1 < 8%), jarak ke jalan (S1 <= 1 km, S2 <= 3, S3 <= 5 km), jarak dari bangunan terdekat (S1 >= 500 m, S2 >= 250, S3 >= 100 m), kawasan padat (> 10 bangunan/ha) = N, bahaya banjir tinggi = N, suhu udara.',
          ['cop', 'osm', 'wc'], 'Permentan No. 31/Permentan/OT.140/2/2014 tentang Pedoman Budi Daya Ayam Pedaging dan Ayam Petelur yang Baik (jarak dari permukiman).')
    # kolam air tawar
    liat = soil.get('liat')
    f = [kelas_faktor(D.lereng_pct, R([(0, 3)], [(3, 8)], [(8, 15)])), np.select([ja <= 500, ja <= 1000, ja <= 2000], [1, 2, 3], 4).astype('uint8'),
         (kelas_faktor(liat, R([(20, 100)], [(15, 20)], [(10, 15)])) if liat is not None else np.ones(G.shape, 'uint8')),
         (np.select([ch >= 1500, ch >= 1200, ch >= 900], [1, 2, 3], 4).astype('uint8') if ch is not None else np.ones(G.shape, 'uint8')), np.where(bb >= 5, 3, 1).astype('uint8')]
    tulis('kolam_air_tawar', 'kolam ikan air tawar', np.maximum.reduce(f),
          'Faktor pembatas: lereng (S1 < 3%, S2 < 8%, S3 < 15%), jarak ke sumber air (sungai/badan air; S1 <= 500 m, S2 <= 1 km, S3 <= 2 km), kadar liat tanah (S1 >= 20%), curah hujan tahunan (S1 >= 1.500 mm), bahaya banjir sangat tinggi = S3.',
          ['cop', 'osm', 'soil', 'chirps', 'wc'], 'Kriteria umum lokasi budidaya ikan kolam (Kementerian Kelautan dan Perikanan; Boyd, C. E. 1995. Bottom Soils, Sediment, and Pond Aquaculture).')
    if not D.pesisir: D.prod.lewati('Kesesuaian tambak udang dan bandeng', 'wilayah tidak berbatasan dengan laut'); return
    jp_ = getattr(D, 'jp', None)
    if jp_ is None: jp_ = f3.jarak_vektor([D.pantai], D, 0.0)
    for kode, nama, el, jk in [('tambak_udang', 'tambak udang', (2, 3, 5), (1000, 2000, 4000)), ('tambak_bandeng', 'tambak bandeng', (3, 5, 8), (2000, 4000, 6000))]:
        f = [np.select([D.Zf <= el[0], D.Zf <= el[1], D.Zf <= el[2]], [1, 2, 3], 4).astype('uint8'), np.select([jp_ <= jk[0], jp_ <= jk[1], jp_ <= jk[2]], [1, 2, 3], 4).astype('uint8'),
             kelas_faktor(D.lereng_pct, R([(0, 2)], [(2, 3)], [(3, 5)])), (kelas_faktor(liat, R([(20, 100)], [(15, 20)], [(10, 15)])) if liat is not None else np.ones(G.shape, 'uint8'))]
        tulis(kode, nama, np.maximum.reduce(f),
              f'Faktor pembatas: ketinggian (S1 <= {el[0]} m, S2 <= {el[1]}, S3 <= {el[2]} m dpl), jarak dari pantai (S1 <= {jk[0] / 1000:g} km, S2 <= {jk[1] / 1000:g}, S3 <= {jk[2] / 1000:g} km), lereng (S1 < 2%), kadar liat tanah (S1 >= 20%). Mangrove sengaja tidak dinilai (0) agar tidak mendorong pembukaan mangrove.',
              ['cop', 'osm', 'soil', 'wc'], 'Kriteria lokasi tambak (Poernomo, A. 1992. Pemilihan Lokasi Tambak Udang Berwawasan Lingkungan. Puslitbang Perikanan; Hardjowigeno, S. dan Widiatmaka 2007. Evaluasi Kesesuaian Lahan dan Perencanaan Tataguna Lahan).')

def produk_lahan_lanjut(D, W, ks):
    G, M = D.G, D.M
    semua = dict(ks)
    for kode, nm in NAMA_FASE3.items():
        a = baca(D, f'olahan_kesesuaian_lahan_{kode}.tif')
        if a is not None: semua[kode] = np.nan_to_num(a).astype('uint8')
    if semua:
        kodes = list(semua); nama = {**NAMA_FASE3, **{k: v['nama'] for k, v in KS2.items()}}
        best = np.full(G.shape, 9, 'uint8'); idx = np.zeros(G.shape, 'uint8'); n12 = np.zeros(G.shape, 'uint8')
        for i, k in enumerate(kodes):
            a = np.where(semua[k] == 0, 9, semua[k]).astype('uint8'); lebih = a < best
            best[lebih] = a[lebih]; idx[lebih] = i; n12 += (a <= 2); del a, lebih
        cod = np.where(best <= 2, idx + 1, 0).astype('uint8'); cod[~M] = 0; n12[~M] = 0
        pal = ['#1b9e77', '#d95f02', '#7570b3', '#e7298a', '#66a61e', '#e6ab02', '#a6761d', '#666666', '#1f78b4', '#b2df8a', '#fb9a99', '#fdbf6f', '#cab2d6', '#ffff99', '#8dd3c7', '#bebada', '#fb8072', '#80b1d3', '#b3de69', '#fccde5', '#d9d9d9', '#bc80bd', '#ccebc5', '#ffed6f', '#e41a1c', '#377eb8', '#4daf4a', '#984ea3', '#ff7f00']
        leg = [(i + 1, nama.get(k, k), pal[i % len(pal)]) for i, k in enumerate(kodes)]
        W.tif('lahan_lanjutan', 'olahan2_komoditas_paling_sesuai', cod, 'uint8', 0, f'Komoditas dengan kelas kesesuaian terbaik per sel (dari {len(kodes)} komoditas)',
              'Kode = komoditas pertama (urutan legenda) yang mencapai kelas terbaik di sel itu, hanya bila kelasnya S1 atau S2; 0 = tidak ada yang S1/S2 atau tidak dinilai.', ['cop', 'chirps', 'soil', 'wc'], DJ, leg)
        W.tif('lahan_lanjutan', 'olahan2_jumlah_komoditas_sesuai', n12, 'uint8', 255, 'Jumlah komoditas dengan kelas S1 atau S2 per sel', f'Dari {len(kodes)} komoditas fase 3 dan fase 3B.', ['cop', 'chirps', 'soil', 'wc'], DJ)
    lk = baca(D, 'olahan_lahan_kritis.tif'); tbe = baca(D, 'olahan_tingkat_bahaya_erosi.tif'); km = baca(D, 'olahan_kemampuan_lahan.tif')
    if lk is not None:
        lk = np.nan_to_num(lk).astype(int); tb = np.nan_to_num(tbe).astype(int) if tbe is not None else np.full(G.shape, 3)
        air = np.zeros(G.shape, bool)
        if D.air is not None and len(D.air): air = rasterkan(D.air.geometry.values, G).astype(bool)
        dekat = jarak(air, G) <= 1000
        s = np.where(np.isin(lk, [1, 2, 3]), (4 - lk) * 2 + np.clip(tb - 2, 0, 3) + dekat.astype(int) + (D.lereng_pct > 25).astype(int), 0)
        pr = np.select([s >= 8, s >= 5, s >= 1], [1, 2, 3], 0).astype('uint8'); pr[~M] = 0
        LP = [(1, 'Prioritas I (segera)', '#a50026'), (2, 'Prioritas II', '#f46d43'), (3, 'Prioritas III', '#fee08b')]
        W.tif('lahan_lanjutan', 'olahan2_prioritas_rehabilitasi_lahan_kritis', pr, 'uint8', 0, 'Prioritas rehabilitasi lahan kritis (indikatif)',
              'Hanya lahan sangat kritis, kritis, dan agak kritis (fase 3). Skor = tingkat kekritisan (sangat kritis 6, kritis 4, agak kritis 2) + bahaya erosi berat (+1 s.d. +3) + dekat sungai/badan air <= 1 km (+1) + lereng > 25% (+1). Skor >= 8 prioritas I, 5-7 prioritas II, 1-4 prioritas III.',
              ['hansen', 'cop', 'chirps', 'soil', 'wc', 'osm'], 'Mengacu pada prinsip penetapan prioritas RHL dalam Permen LHK No. P.105/MENLHK/SETJEN/KUM.1/12/2018 (kekritisan, erosi, perlindungan sempadan); bobot Rupabumi.', LP)
    if D.wc is not None and km is not None:
        km_ = np.nan_to_num(km).astype(int); wc = D.wc
        bisa = np.isin(wc, [20, 30, 60]) & (km_ >= 1) & (km_ <= 4)
        bb = kelas_bahaya(baca(D, 'olahan_kerawanan_banjir.tif'))
        if bb is not None: bisa &= bb < 4
        cad = np.zeros(G.shape, 'uint8')
        sawah = semua.get('padi_sawah'); kering = [semua[k] for k in ('jagung', 'kedelai', 'ubi_kayu', 'kacang_tanah', 'sorgum') if k in semua]
        if kering: cad[bisa & (np.minimum.reduce([np.where(x == 0, 9, x) for x in kering]) <= 2)] = 2
        if sawah is not None: cad[bisa & (sawah >= 1) & (sawah <= 2)] = 1
        cad[~M] = 0
        LC = [(1, 'Cadangan sawah (padi sawah S1/S2)', '#238b45'), (2, 'Cadangan lahan kering (palawija S1/S2)', '#a1d99b')]
        W.tif('lahan_lanjutan', 'olahan2_lahan_cadangan_pertanian', cad, 'uint8', 0, 'Lahan cadangan pertanian (indikatif)',
              'Sel semak, padang rumput, atau lahan terbuka (WorldCover 2021) dengan kemampuan lahan I-IV, bukan bahaya banjir tinggi, dan sesuai (S1/S2) untuk padi sawah atau minimal satu palawija.',
              ['wc', 'cop', 'chirps', 'soil'], 'Konsep lahan cadangan dalam UU No. 41 Tahun 2009 tentang Perlindungan Lahan Pertanian Pangan Berkelanjutan, disederhanakan.', LC,
              'Status kepemilikan, kawasan hutan, dan tata ruang belum diperhitungkan.')
        konf = np.zeros(G.shape, 'uint8')
        konf[(wc == 40) & (km_ >= 6)] = 1
        konf[(wc == 50) & (km_ >= 7)] = 2
        if bb is not None: konf[(wc == 50) & (bb >= 4)] = 3
        bl = kelas_bahaya(baca(D, 'olahan_kerawanan_longsor.tif'))
        if bl is not None: konf[(wc == 50) & (bl >= 4)] = 4
        konf[(wc == 60) & (km_ >= 1) & (km_ <= 2)] = 5
        konf[~M] = 0
        LK = [(1, 'Pertanian di lahan kelas VI-VIII', '#fc8d59'), (2, 'Terbangun di lahan kelas VII-VIII', '#d73027'), (3, 'Terbangun di bahaya banjir tinggi', '#4575b4'),
              (4, 'Terbangun di bahaya longsor tinggi', '#7f3b08'), (5, 'Lahan terbuka di lahan kelas I-II (belum termanfaatkan)', '#ffffbf')]
        W.tif('lahan_lanjutan', 'olahan2_konflik_penggunaan_lahan', konf, 'uint8', 0, 'Ketidaksesuaian penggunaan lahan dengan kemampuan dan bahaya (indikatif)',
              'Tumpang susun tutupan lahan WorldCover 2021 dengan kemampuan lahan dan kerawanan banjir/longsor fase 3. Bila beberapa jenis berlaku, yang tertulis terakhir di legenda dipakai.',
              ['wc', 'cop', 'chirps', 'soil'], 'Arsyad, S. 2010. Konservasi Tanah dan Air; prinsip kesesuaian pemanfaatan ruang.', LK)

# ================= TAHAP B =================
from rasterio.warp import reproject
from rasterio.enums import Resampling
NAMA_BLN = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni', 'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember']
def baca_asli(p):
    with rasterio.open(p) as s: return s.read().astype('float32'), s.transform, s.nodata, list(s.descriptions)
def ke_G(a, tr, D, rs='bilinear'):
    out = np.full(D.G.shape, np.nan, 'float32')
    reproject(np.asarray(a, 'float32'), out, src_transform=tr, src_crs='EPSG:4326', src_nodata=np.nan, dst_transform=D.G.tr, dst_crs='EPSG:4326', dst_nodata=np.nan, resampling=getattr(Resampling, rs))
    return f3.isi_nan(out)
def produk_iklim2(D, W):
    G, M = D.G, D.M; suhu = (26.3 - 0.6 * D.Zf / 100).astype('float32')
    p = D.f('curah_hujan_chirps_tahunan_*.tif')
    if p:
        A, tr, nd, ds = baca_asli(p); A[A == nd] = np.nan
        th = []
        for i, d in enumerate(ds):
            m = re.search(r'(19|20)\d\d', d or ''); th.append(int(m.group()) if m else None)
        if None in th: y0 = int(re.search(r'(\d{4})_\d{4}', os.path.basename(p)).group(1)); th = list(range(y0, y0 + A.shape[0]))
        th = np.array(th); n = len(th)
        if n >= 10:
            i, j = np.triu_indices(n, 1)
            sl = (A[j] - A[i]) / (th[j] - th[i])[:, None, None]; sen = np.nanmedian(sl, axis=0); del sl
            S = np.nansum(np.sign(A[j] - A[i]), axis=0); var = n * (n - 1) * (2 * n + 5) / 18
            Z = np.where(S > 0, (S - 1) / np.sqrt(var), np.where(S < 0, (S + 1) / np.sqrt(var), 0))
            sig = np.select([Z >= 1.96, Z <= -1.96], [1, 2], 0).astype('float32')
            W.tif('iklim_lanjutan', 'olahan2_tren_curah_hujan_tahunan', [ke_G(sen, tr, D), ke_G(sig, tr, D, 'nearest')], 'float32', -9999,
                  f'Tren curah hujan tahunan {th[0]}-{th[-1]} (mm per tahun) dan signifikansinya',
                  'Band 1 = kemiringan Sen (median kemiringan semua pasangan tahun). Band 2 = uji Mann-Kendall: 1 = naik signifikan (alfa 5%), 2 = turun signifikan, 0 = tidak signifikan. Dihitung di grid CHIRPS 0,05 derajat lalu diinterpolasi.',
                  ['chirps'], 'Sen, P. K. 1968. Estimates of the regression coefficient based on Kendall tau. JASA 63: 1379-1389; Mann (1945); Kendall (1975).', desc=['mm_per_tahun', 'signifikansi'], presisi=2)
            nor = (th >= 1991) & (th <= 2020); nor = nor if nor.sum() >= 10 else np.ones(n, bool)
            mu = np.nanmean(A[nor], axis=0); sd = np.nanstd(A[nor], axis=0)
            akhir = th >= th[-1] - 4
            an = (np.nanmean(A[akhir], axis=0) / np.maximum(mu, 1) - 1) * 100
            W.tif('iklim_lanjutan', 'olahan2_anomali_curah_hujan_5_tahun_terakhir', ke_G(an, tr, D), 'float32', -9999, f'Anomali curah hujan {th[-1] - 4}-{th[-1]} terhadap normal (%)',
                  f'Rata-rata 5 tahun terakhir dibanding rata-rata normal ({th[nor][0]}-{th[nor][-1]}), dalam persen.', ['chirps'], 'WMO. 2017. WMO Guidelines on the Calculation of Climate Normals. WMO-No. 1203.', presisi=1)
            cv = sd / np.maximum(mu, 1) * 100
            W.tif('iklim_lanjutan', 'olahan2_variabilitas_curah_hujan_cv', ke_G(cv, tr, D), 'float32', -9999, 'Koefisien variasi curah hujan tahunan (%)', 'Simpangan baku dibagi rata-rata curah hujan tahunan periode normal.', ['chirps'], presisi=1)
            fk = np.nanmean(A < 0.8 * mu, axis=0) * 100
            W.tif('iklim_lanjutan', 'olahan2_frekuensi_tahun_kering', ke_G(fk, tr, D), 'float32', -9999, f'Persentase tahun kering {th[0]}-{th[-1]} (hujan < 80% normal)',
                  'Persentase tahun dengan curah hujan tahunan kurang dari 80% rata-rata normal.', ['chirps'], 'Ambang 80% mengikuti kategori di bawah normal BMKG (sifat hujan).', presisi=1)
            Dk = (A - mu) / np.maximum(sd, 1e-6)
            W.tif('iklim_lanjutan', 'olahan2_indeks_hujan_baku_tahunan_terakhir', ke_G(Dk[-1], tr, D), 'float32', -9999, f'Indeks hujan baku tahun {th[-1]} (z-score)',
                  'Selisih hujan tahun terakhir dengan rata-rata normal dibagi simpangan baku; < -1 kering, > 1 basah. Pendekatan sederhana mirip SPI-12 dengan asumsi sebaran normal.', ['chirps'], 'McKee, T. B., Doesken, N. J. dan Kleist, J. 1993. The relationship of drought frequency and duration to time scales. 8th Conf. Applied Climatology.', presisi=2)
            del A, Dk
    # Junghuhn
    jz = np.digitize(D.Zf, [700, 1500, 2500]).astype('uint8') + 1
    W.tif('iklim_lanjutan', 'olahan2_zona_iklim_junghuhn', jz, 'uint8', 0, 'Zona iklim Junghuhn (berdasarkan ketinggian)', 'Ketinggian DEM: < 700 m panas, 700-1.500 m sedang, 1.500-2.500 m sejuk, > 2.500 m dingin.', ['cop'],
          'Junghuhn, F. W. 1854 dalam Tjasyono, B. 2004. Klimatologi. ITB.', [(1, 'Panas (< 700 m)', '#d73027'), (2, 'Sedang (700-1.500 m)', '#fdae61'), (3, 'Sejuk (1.500-2.500 m)', '#abd9e9'), (4, 'Dingin (> 2.500 m)', '#4575b4')])
    # bulanan
    pb = D.f('curah_hujan_chirps_rata_bulanan_*.tif')
    if not pb: D.prod.lewati('Iklim bulanan lanjutan', 'tidak ada rata-rata bulanan CHIRPS'); return
    Bm, trm, ndm, _ = baca_asli(pb); Bm[Bm == ndm] = np.nan
    if Bm.shape[0] < 12: return
    per = re.search(r'(\d{4})_(\d{4})', os.path.basename(pb)); per = f'{per.group(1)}-{per.group(2)}' if per else ''
    Pm = np.stack([ke_G(Bm[k], trm, D) for k in range(12)]); Pm = np.maximum(Pm, 0); del Bm
    Pa = Pm.sum(axis=0)
    T = np.maximum(suhu, 0.1); I = 12 * (T / 5) ** 1.514; a_ = 6.75e-7 * I ** 3 - 7.71e-5 * I ** 2 + 1.792e-2 * I + 0.49239
    hari = np.array([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31], 'float32')
    pm1 = np.where(T >= 26.5, -415.85 + 32.24 * T - 0.43 * T ** 2, 16 * (10 * T / I) ** a_)
    pm1 = pm1.astype('float32'); PETa = (pm1 * hari.sum() / 30).astype('float32')
    def pet(k): return pm1 * (hari[k] / 30)
    NAs = np.zeros(G.shape, 'float32'); nsur = np.zeros(G.shape, 'float32'); ndef = np.zeros(G.shape, 'float32'); LGP = np.zeros(G.shape, 'float32')
    namin = np.full(G.shape, np.inf, 'float32'); bk_ = np.zeros(G.shape, 'uint8')
    for k in range(12):
        na = Pm[k] - pet(k); NAs += na; nsur += na > 0; ndef += na < 0; LGP += Pm[k] >= 0.5 * pet(k)
        lebih = na < namin; namin[lebih] = na[lebih]; bk_[lebih] = k + 1; del na, lebih
    cat = f'Rata-rata bulanan CHIRPS {per}' + (' (periode masih terbatas; akan diperbarui saat data bulanan lengkap)' if per and int(per[-4:]) - int(per[:4]) < 20 else '') + '.'
    W.tif('iklim_lanjutan', 'olahan2_evapotranspirasi_potensial_thornthwaite', PETa, 'float32', -9999, 'Evapotranspirasi potensial tahunan Thornthwaite (mm/tahun)',
          'Suhu bulanan dari rumus Braak (26,3 - 0,6 x ketinggian/100 m; di tropis suhu hampir tetap sepanjang tahun), indeks panas I dan eksponen a Thornthwaite, panjang hari 12 jam.', ['cop'],
          'Thornthwaite, C. W. 1948. An approach toward a rational classification of climate. Geographical Review 38: 55-94.', presisi=0)
    W.tif('iklim_lanjutan', 'olahan2_neraca_air_klimatik', [NAs, nsur, ndef], 'float32', -9999, 'Neraca air klimatik: surplus/defisit tahunan (mm) dan jumlah bulan surplus dan defisit',
          f'P - ETP Thornthwaite per bulan. Band 1 total tahunan, band 2 jumlah bulan surplus, band 3 jumlah bulan defisit. {cat}', ['chirps', 'cop'], 'Thornthwaite dan Mather (1955).', desc=['neraca_mm', 'bulan_surplus', 'bulan_defisit'], presisi=0)
    AI = Pa / np.maximum(PETa, 1)
    kai = np.select([AI < 0.05, AI < 0.2, AI < 0.5, AI < 0.65, AI < 1.0], [1, 2, 3, 4, 5], 6).astype('uint8')
    W.tif('iklim_lanjutan', 'olahan2_indeks_kekeringan_unep', [kai, AI], 'float32', -9999, 'Indeks kekeringan (aridity index) UNEP = P / ETP',
          f'Kelas: < 0,05 hiper-arid, 0,05-0,2 arid, 0,2-0,5 semi-arid, 0,5-0,65 sub-humid kering, 0,65-1 sub-humid lembap, >= 1 humid. {cat}', ['chirps', 'cop'], 'UNEP. 1992. World Atlas of Desertification.',
          [(1, 'Hiper-arid', '#8c510a'), (2, 'Arid', '#d8b365'), (3, 'Semi-arid', '#f6e8c3'), (4, 'Sub-humid kering', '#c7eae5'), (5, 'Sub-humid lembap', '#5ab4ac'), (6, 'Humid', '#01665e')], desc=['kelas', 'indeks'], presisi=2)
    W.tif('iklim_lanjutan', 'olahan2_lama_musim_tanam_bulan', LGP, 'float32', -9999, 'Lama musim tanam (bulan dengan hujan >= 0,5 ETP)', f'Jumlah bulan dengan curah hujan rata-rata >= setengah ETP Thornthwaite. {cat}', ['chirps', 'cop'],
          'FAO. 1978. Report on the Agro-ecological Zones Project. World Soil Resources Report 48.', presisi=0)
    mk = np.argmin(Pm, axis=0); onset = np.zeros(G.shape, 'uint8')
    for s_ in range(1, 13):
        k = (mk + s_) % 12; v = np.take_along_axis(Pm, k[None], 0)[0]
        baru = (onset == 0) & (v >= 150); onset[baru] = (k[baru] + 1)
    W.tif('iklim_lanjutan', 'olahan2_bulan_awal_musim_hujan', onset, 'uint8', 0, 'Bulan awal musim hujan (rata-rata)',
          f'Bulan pertama setelah bulan terkering yang curah hujan rata-ratanya >= 150 mm (kira-kira ambang 50 mm per dasarian BMKG). 0 = tidak ada bulan >= 150 mm. {cat}', ['chirps'], 'Kriteria awal musim hujan BMKG (curah hujan dasarian >= 50 mm berturut-turut), disederhanakan ke bulanan.',
          [(i + 1, NAMA_BLN[i], c) for i, c in enumerate(['#313695', '#4575b4', '#74add1', '#abd9e9', '#e0f3f8', '#ffffbf', '#fee090', '#fdae61', '#f46d43', '#d73027', '#a50026', '#762a83'])])
    W.tif('iklim_lanjutan', 'olahan2_bulan_paling_kritis_air', bk_, 'uint8', 0, 'Bulan paling kritis air (defisit P - ETP terbesar)', f'Bulan dengan nilai P - ETP terkecil. {cat}', ['chirps', 'cop'], '',
          [(i + 1, NAMA_BLN[i], c) for i, c in enumerate(['#313695', '#4575b4', '#74add1', '#abd9e9', '#e0f3f8', '#ffffbf', '#fee090', '#fdae61', '#f46d43', '#d73027', '#a50026', '#762a83'])])
    MFI = (Pm ** 2).sum(axis=0) / np.maximum(Pa, 1)
    W.tif('iklim_lanjutan', 'olahan2_indeks_fournier_modifikasi', MFI, 'float32', -9999, 'Indeks Fournier termodifikasi (agresivitas hujan)', f'MFI = jumlah (hujan bulanan kuadrat) / hujan tahunan. Kelas Arnoldus: < 60 sangat rendah, 60-90 rendah, 90-120 sedang, 120-160 tinggi, > 160 sangat tinggi. {cat}', ['chirps'],
          'Arnoldus, H. M. J. 1980. An approximation of the rainfall factor in the Universal Soil Loss Equation. Dalam De Boodt dan Gabriels (ed.), Assessment of Erosion.', presisi=1)
    R = (2.21 * (Pm / 10) ** 1.36).sum(axis=0)
    W.tif('iklim_lanjutan', 'olahan2_erosivitas_hujan_lenvain', R, 'float32', -9999, 'Erosivitas hujan tahunan (rumus Lenvain, satuan EI30)', f'R = jumlah 2,21 x (hujan bulanan dalam cm)^1,36. Rumus ini dikembangkan untuk Indonesia. {cat}', ['chirps'],
          'Lenvain, J. S. 1975. Dalam Bols, P. L. 1978. The Iso-erodent Map of Java and Madura. Soil Research Institute Bogor.', presisi=0)
    kop = np.zeros(G.shape, 'uint8'); Tmin = suhu; Pmin = Pm.min(axis=0)
    A_ = Tmin >= 18
    kop[A_ & (Pmin >= 60)] = 1; kop[A_ & (Pmin < 60) & (Pmin >= 100 - Pa / 25)] = 2; kop[A_ & (Pmin < 60) & (Pmin < 100 - Pa / 25)] = 3
    C_ = (~A_) & (suhu >= 10)
    kop[C_ & (Pmin < Pm.max(axis=0) / 10)] = 5; kop[C_ & (Pmin >= Pm.max(axis=0) / 10)] = 4
    kop[(suhu < 10) & (suhu >= 0)] = 6; kop[suhu < 0] = 7
    W.tif('iklim_lanjutan', 'olahan2_iklim_koppen', kop, 'uint8', 0, 'Klasifikasi iklim Koppen (disederhanakan)',
          f'Suhu bulanan dari rumus Braak (dianggap tetap sepanjang tahun) dan hujan bulanan CHIRPS. A (bulan terdingin >= 18 C): Af bila bulan terkering >= 60 mm, Am bila >= 100 - P/25, selain itu Aw. C tanpa musim kering jelas = Cfb, dengan musim kering = Cwb. ET bila suhu < 10 C, EF < 0 C. {cat}',
          ['chirps', 'cop'], 'Peel, M. C., Finlayson, B. L. dan McMahon, T. A. 2007. Updated world map of the Koppen-Geiger climate classification. HESS 11: 1633-1644.',
          [(1, 'Af hutan hujan tropis', '#0000fe'), (2, 'Am monsun tropis', '#0077ff'), (3, 'Aw sabana tropis', '#46a9fa'), (4, 'Cfb sedang tanpa musim kering (dataran tinggi)', '#64ff50'),
           (5, 'Cwb sedang musim dingin kering (dataran tinggi)', '#96ff96'), (6, 'ET tundra pegunungan', '#b2b2b2'), (7, 'EF es abadi', '#686868')])

def produk_morfometri(D, h, W):
    G, M = D.G, D.M; Z = D.Zf.astype('float32'); src = ['cop']
    def geser(a, dr, dc):
        out = np.empty_like(a); out[:] = a
        H_, W_ = a.shape; r0, r1 = max(0, dr), H_ + min(0, dr); c0, c1 = max(0, dc), W_ + min(0, dc)
        out[r0:r1, c0:c1] = a[r0 - dr:r1 - dr, c0 - dc:c1 - dc]; return out
    # geomorfon (Jasiewicz dan Stepinski 2013), jarak cari ~ 20 sel, ambang datar 1 derajat
    L = max(3, min(30, int(round(600 / D.res_m)))); t = np.tan(np.radians(1.0))
    plus = np.zeros(G.shape, 'uint8'); minus = np.zeros(G.shape, 'uint8')
    for dr, dc in [(-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1)]:
        maxa = np.full(G.shape, -9.0, 'float32'); mina = np.full(G.shape, 9.0, 'float32')
        for k in range(1, L + 1):
            dist = k * math.hypot(dr * G.dy, dc * G.dx); dz = geser(Z, -dr * k, -dc * k) - Z
            ang = dz / dist; maxa = np.maximum(maxa, ang); mina = np.minimum(mina, ang)
        zen = maxa; nad = -mina
        plus += (zen - nad > t); minus += (nad - zen > t)
    T10 = np.array([[1, 1, 1, 8, 8, 9, 9, 9, 10], [1, 1, 8, 8, 8, 9, 9, 9, 0], [1, 4, 6, 6, 7, 7, 9, 0, 0], [4, 4, 6, 6, 6, 7, 0, 0, 0],
                    [4, 4, 5, 6, 6, 0, 0, 0, 0], [3, 3, 5, 5, 0, 0, 0, 0, 0], [3, 3, 3, 0, 0, 0, 0, 0, 0], [3, 3, 0, 0, 0, 0, 0, 0, 0], [2, 0, 0, 0, 0, 0, 0, 0, 0]], 'uint8')
    gm = T10[minus, plus]
    LG = [(1, 'Datar', '#dcdcdc'), (2, 'Puncak', '#380000'), (3, 'Punggungan', '#c80000'), (4, 'Bahu lereng', '#ff5014'), (5, 'Taji (spur)', '#fad23c'),
          (6, 'Lereng', '#ffff3c'), (7, 'Cekungan lereng (hollow)', '#b4e614'), (8, 'Kaki lereng', '#3cfa96'), (9, 'Lembah', '#0000ff'), (10, 'Lubang/cekungan', '#000038')]
    W.tif('morfometri', 'olahan2_geomorfon', gm, 'uint8', 0, 'Bentuk lahan geomorfon (10 kelas)', f'Pola terner 8 arah: sudut zenit dan nadir dalam jarak cari {L} sel (sekitar {L * D.res_m} m), ambang datar 1 derajat, lalu dipetakan ke 10 bentuk lahan dasar.',
          src, 'Jasiewicz, J. dan Stepinski, T. F. 2013. Geomorphons - a pattern recognition approach to classification and mapping of landforms. Geomorphology 182: 147-156.', LG)
    del plus, minus
    # VRM
    sl = np.radians(D.lereng_deg); asp = np.radians(D.aspek)
    x = np.sin(sl) * np.sin(asp); y = np.sin(sl) * np.cos(asp); zc = np.cos(sl); n_ = 3
    sx, sy, sz = (ndi.uniform_filter(v, n_, mode='nearest') * n_ * n_ for v in (x, y, zc))
    vrm = (1 - np.sqrt(sx ** 2 + sy ** 2 + sz ** 2) / (n_ * n_)).astype('float32'); del x, y, zc, sx, sy, sz
    W.tif('morfometri', 'olahan2_kekasaran_vektor_vrm', vrm, 'float32', -9999, 'Vector Ruggedness Measure (VRM)', 'Dispersi vektor normal permukaan dalam jendela 3 x 3 sel: 0 = rata, mendekati 1 = sangat kasar. Berbeda dengan TRI, VRM tidak tergantung kemiringan.', src,
          'Sappington, J. M., Longshore, K. M. dan Thompson, D. B. 2007. Quantifying landscape ruggedness for animal habitat analysis. Journal of Wildlife Management 71: 1419-1426.', presisi=4)
    # keterbukaan (openness)
    Lo = max(3, min(20, int(round(500 / D.res_m)))); po = np.zeros(G.shape, 'float32'); no = np.zeros(G.shape, 'float32')
    for dr, dc in [(-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1)]:
        maxa = np.full(G.shape, -1e3, 'float32'); mina = np.full(G.shape, 1e3, 'float32')
        for k in range(1, Lo + 1):
            dist = k * math.hypot(dr * G.dy, dc * G.dx); ang = np.degrees(np.arctan((geser(Z, -dr * k, -dc * k) - Z) / dist))
            maxa = np.maximum(maxa, ang); mina = np.minimum(mina, ang)
        po += 90 - maxa; no += 90 + mina
    W.tif('morfometri', 'olahan2_keterbukaan_topografi', [po / 8, no / 8], 'float32', -9999, 'Keterbukaan topografi positif dan negatif (derajat)',
          f'Rata-rata sudut terbuka 8 arah dalam radius sekitar {Lo * D.res_m} m. Band 1 positif (tinggi = punggungan terbuka), band 2 negatif (tinggi = lembah tertutup).', src,
          'Yokoyama, R., Shirasawa, M. dan Pike, R. J. 2002. Visualizing topography by openness. Photogrammetric Engineering and Remote Sensing 68: 257-265.', desc=['positif', 'negatif'], presisi=1)
    del po, no
    # radiasi matahari potensial (langit cerah, tahunan, pendekatan cos sudut datang pada 4 tanggal x jam)
    lat = np.radians(G.tr.f + G.tr.e * G.H / 2); tot = np.zeros(G.shape, 'float32')
    for dek in [-23.44, 0, 23.44, 0]:
        dk = np.radians(dek)
        for jam in np.arange(-5.5, 6, 1.0):
            hsun = np.radians(15 * jam)
            alt = np.arcsin(np.sin(lat) * np.sin(dk) + np.cos(lat) * np.cos(dk) * np.cos(hsun))
            if alt <= 0: continue
            az = np.arctan2(-np.sin(hsun), np.tan(dk) * np.cos(lat) - np.sin(lat) * np.cos(hsun))
            ci = np.cos(sl) * np.sin(alt) + np.sin(sl) * np.cos(alt) * np.cos(az - asp)
            tot += np.maximum(ci, 0) * 1367 * 0.7 ** (1 / max(np.sin(alt), 0.05)) / 1000
    tot = tot / 4 * 365
    W.tif('morfometri', 'olahan2_radiasi_matahari_potensial', tot, 'float32', -9999, 'Radiasi matahari langsung potensial di permukaan (kWh/m2/tahun, langit cerah)',
          'Sudut datang matahari pada lereng dan aspek tiap sel, 4 tanggal wakil (solstis dan ekuinoks) x jam 06.30-17.30, transmisivitas atmosfer 0,7. Tanpa bayangan dan awan.', src,
          'Kumar, L., Skidmore, A. K. dan Knowles, E. 1997. Modelling topographic variation in solar radiation in a GIS environment. IJGIS 11: 475-497.', presisi=0)
    del sl, asp
    kx = max(1, int(round(5000 / G.dx))); ky = max(1, int(round(5000 / G.dy)))
    tpi5 = (Z - ndi.uniform_filter(Z, size=(2 * ky + 1, 2 * kx + 1), mode='nearest')).astype('float32')
    W.tif('morfometri', 'olahan2_tpi_regional_5km', tpi5, 'float32', -9999, 'Indeks posisi topografi regional radius 5 km (m)', 'Ketinggian sel dikurangi rata-rata ketinggian dalam jendela sekitar 10 x 10 km. Positif = lebih tinggi dari sekitarnya.', src, 'Weiss (2001).', presisi=1)
    if h is None: return
    # morfometri sub-DAS dan punggungan
    sub = h.sub.copy(); sub[~M] = -1
    gs = f3.poligon_label(np.where(M, sub, -1), G, M)
    if gs is not None:
        gs = gs[gs.label >= 0].copy(); gs = gs[(gs.to_crs(6933).area / 1e6) >= 1.0].copy()
        if len(gs):
            u = gs.to_crs(6933); A = u.area.values / 1e6; Pk = u.length.values / 1000
            lab = sub[M]; zz = Z[M]; dfz = pd.DataFrame({'l': lab, 'z': zz}); st = dfz.groupby('l').z.agg(['min', 'max', 'mean'])
            zmin = gs.label.map(st['min']).values; zmax = gs.label.map(st['max']).values; zmean = gs.label.map(st['mean']).values
            Lb = 1.4 * np.maximum(A, 1e-6) ** 0.6
            gs['luas_km2'] = A.round(3); gs['keliling_km'] = Pk.round(2)
            gs['rasio_bulat'] = (4 * np.pi * A / np.maximum(Pk, 1e-6) ** 2).round(3)
            gs['rasio_memanjang'] = (2 * np.sqrt(A / np.pi) / np.maximum(Lb, 1e-6)).round(3)
            gs['relief_m'] = (zmax - zmin).round(1); gs['rasio_relief'] = ((zmax - zmin) / 1000 / np.maximum(Lb, 1e-6)).round(4)
            gs['melton'] = ((zmax - zmin) / 1000 / np.sqrt(np.maximum(A, 1e-6))).round(3)
            gs['integral_hipsometri'] = ((zmean - zmin) / np.maximum(zmax - zmin, 1e-6)).round(3)
            gs['bentuk'] = np.where(gs.rasio_bulat >= 0.5, 'membulat', np.where(gs.rasio_memanjang < 0.6, 'memanjang', 'sedang'))
            gs['tahap_geomorfik'] = np.select([gs.integral_hipsometri > 0.6, gs.integral_hipsometri >= 0.35], ['muda (belum seimbang)', 'dewasa (seimbang)'], 'tua (monadnock)')
            D.subdas = gs
            W.vek('morfometri', 'olahan2_morfometri_sub_das', {'morfometri_sub_das': gs.drop(columns=['id', 'label'])}, 'Morfometri sub-DAS',
                  'Luas, keliling, rasio kebulatan Miller (4 pi A / P^2), rasio memanjang Schumm (diameter lingkaran setara / panjang DAS; panjang DAS didekati hukum Hack L = 1,4 A^0,6), relief, rasio relief, angka Melton, dan integral hipsometri Strahler ((rata-rata - min)/(maks - min)).',
                  src, 'Miller (1953); Schumm, S. A. 1956. Evolution of drainage systems. GSA Bulletin 67; Melton, M. A. 1965; Strahler, A. N. 1952. Hypsometric analysis of erosional topography. GSA Bulletin 63; Hack, J. T. 1957.',
                  'Sub-DAS terpotong batas kab/kota; panjang DAS dari pendekatan, bukan alur terpanjang terukur.', shp=D.shp)
            ba = gs.boundary.union_all() if hasattr(gs.boundary, 'union_all') else shapely.union_all(gs.boundary.values)
            ba = shapely.line_merge(ba.difference(shapely.make_valid(D.poly).boundary.buffer(G.res * 2)))
            if not ba.is_empty:
                pg = gpd.GeoDataFrame({'jenis': ['punggungan (batas sub-DAS)']}, geometry=[ba], crs=4326).explode(index_parts=False)
                pg['panjang_km'] = (pg.to_crs(pg.estimate_utm_crs()).length / 1000).round(3); pg = pg[pg.panjang_km > 0.05]
                W.vek('morfometri', 'olahan2_garis_punggungan', {'punggungan': pg}, 'Garis punggungan / batas pemisah aliran antar sub-DAS',
                      'Batas antar poligon sub-DAS hasil analisis DEM, tanpa batas wilayah administrasi.', src, '', shp=D.shp)
    sg = f3.garis_sungai(D, h)
    if sg is not None and len(sg):
        a0 = []; a1 = []
        for geom in sg.geometry.values:
            c = shapely.get_coordinates(geom); r0, c0 = G.rc(c[:1, 0], c[:1, 1]); r1, c1 = G.rc(c[-1:, 0], c[-1:, 1])
            r0 = np.clip(r0, 0, G.H - 1); c0 = np.clip(c0, 0, G.W - 1); r1 = np.clip(r1, 0, G.H - 1); c1 = np.clip(c1, 0, G.W - 1)
            a0.append(float(h.zc[r0[0], c0[0]])); a1.append(float(h.zc[r1[0], c1[0]]))
        sg['beda_tinggi_m'] = np.round(np.abs(np.array(a0) - np.array(a1)), 1)
        sg['kemiringan_persen'] = (sg.beda_tinggi_m / np.maximum(sg.panjang_km * 1000, 1) * 100).round(3)
        sg['kelas_kemiringan'] = pd.cut(sg.kemiringan_persen, [-1, 0.1, 0.5, 2, 5, 1e9], labels=['sangat landai (< 0,1%)', 'landai (0,1-0,5%)', 'sedang (0,5-2%)', 'curam (2-5%)', 'sangat curam (> 5%)']).astype(str)
        W.vek('morfometri', 'olahan2_kemiringan_alur_sungai', {'kemiringan_alur': sg}, 'Kemiringan memanjang tiap ruas alur sungai (dari DEM)',
              'Beda tinggi DEM terkoreksi (setelah pengisian cekungan) antara hulu dan hilir ruas dibagi panjang ruas.', src, '', 'DEM permukaan; di dataran sangat datar kemiringan bisa 0.', shp=D.shp)

HSG_CN = {10: (30, 55, 70, 77), 20: (35, 56, 70, 77), 30: (39, 61, 74, 80), 40: (67, 78, 85, 89), 50: (77, 85, 90, 92), 60: (77, 86, 91, 94), 70: (98, 98, 98, 98), 80: (98, 98, 98, 98), 90: (85, 85, 85, 85), 95: (78, 78, 78, 78), 100: (49, 69, 79, 84)}
def produk_hidrologi2(D, h, W):
    G, M = D.G, D.M; wc = D.wc; soil = D.tanah
    if wc is None: D.prod.lewati('Hidrologi lanjutan', 'butuh ESA WorldCover'); return
    pas = soil.get('pasir'); lia = soil.get('liat')
    if pas is not None and lia is not None:
        hsg = np.select([(pas > 70) & (lia < 10), (pas > 50) | (lia < 20), lia < 40], [0, 1, 2], 3).astype('uint8')
    else: hsg = np.full(G.shape, 2, 'uint8')
    CN = np.full(G.shape, 75, 'float32')
    for k, v in HSG_CN.items():
        m = wc == k
        for g in range(4): CN[m & (hsg == g)] = v[g]
    W.tif('hidrologi_lanjutan', 'olahan2_bilangan_kurva_scs_cn', [CN, hsg + 1], 'float32', -9999, 'Bilangan kurva SCS-CN (kondisi kelembapan II) dan kelompok hidrologi tanah',
          'CN dari tutupan lahan WorldCover dan kelompok hidrologi tanah (A pasir > 70% dan liat < 10%, B pasir > 50% atau liat < 20%, C liat < 40%, D lainnya; dari SoilGrids 0-30 cm). Tabel CN mengikuti TR-55. Band 2: 1 = A ... 4 = D.',
          ['wc', 'soil'], 'USDA-NRCS. 1986. Urban Hydrology for Small Watersheds. Technical Release 55.', desc=['CN', 'kelompok_tanah'], presisi=0)
    S = 25400 / np.maximum(CN, 1) - 254; Pd = 100.0
    Q = np.where(Pd > 0.2 * S, (Pd - 0.2 * S) ** 2 / (Pd + 0.8 * S), 0).astype('float32')
    W.tif('hidrologi_lanjutan', 'olahan2_limpasan_scs_hujan_100mm', Q, 'float32', -9999, 'Limpasan langsung SCS untuk hujan harian 100 mm (mm)', 'Q = (P - 0,2 S)^2 / (P + 0,8 S), S = 25400/CN - 254, P = 100 mm (hujan harian lebat sebagai skenario).', ['wc', 'soil'],
          'USDA-SCS. 1972. National Engineering Handbook, Section 4 Hydrology.', presisi=1)
    sp = D.lereng_pct
    Ct = np.select([sp < 1, sp < 10, sp < 20], [0.03, 0.08, 0.16], 0.26)
    Cs = np.select([(pas if pas is not None else np.full(G.shape, 30)) > 60, (lia if lia is not None else np.full(G.shape, 30)) > 35], [0.04, 0.26], 0.16)
    Cv = skor_wc(wc, {10: 0.04, 95: 0.04, 20: 0.11, 40: 0.11, 30: 0.21, 60: 0.28, 90: 0.21}, 0.11)
    Cr = (Ct + Cs + Cv).astype('float32'); Cr[wc == 50] = 0.85; Cr[wc == 80] = 1.0
    W.tif('hidrologi_lanjutan', 'olahan2_koefisien_limpasan_hassing', Cr, 'float32', -9999, 'Koefisien limpasan metode Hassing',
          'C = Ct (topografi: < 1% 0,03; 1-10% 0,08; 10-20% 0,16; > 20% 0,26) + Cs (tanah: pasir 0,04; sedang 0,16; liat 0,26) + Cv (tutupan: hutan 0,04; pertanian/semak 0,11; rumput 0,21; terbuka 0,28). Terbangun 0,85, air 1.',
          ['cop', 'soil', 'wc'], 'Hassing, J. M. 1995 dalam Suripin. 2004. Sistem Drainase Perkotaan yang Berkelanjutan. Andi Offset.', presisi=2)
    if getattr(D, 'subdas', None) is not None and len(D.subdas):
        gs = D.subdas.copy(); sub = h.sub
        dfc = pd.DataFrame({'l': sub[M], 'c': Cr[M]}).groupby('l').c.mean()
        Lb = 1.4 * gs.luas_km2.clip(lower=1e-6) ** 0.6; Sl = (gs.relief_m / (Lb * 1000)).clip(lower=1e-4)
        tc = 0.0195 * (Lb * 1000) ** 0.77 * Sl ** -0.385 / 60
        I = 100 / 24 * (24 / tc.clip(lower=0.1)) ** (2 / 3)
        gs['koef_c'] = gs.label.map(dfc).round(2); gs['tc_jam'] = tc.round(2); gs['intensitas_mm_jam'] = I.round(1)
        gs['debit_puncak_m3_s'] = (0.278 * gs.koef_c * gs.intensitas_mm_jam * gs.luas_km2).round(2)
        W.vek('hidrologi_lanjutan', 'olahan2_debit_puncak_sub_das', {'debit_puncak_sub_das': gs[['luas_km2', 'relief_m', 'koef_c', 'tc_jam', 'intensitas_mm_jam', 'debit_puncak_m3_s', 'geometry']]},
              'Waktu konsentrasi (Kirpich) dan debit puncak rasional per sub-DAS untuk hujan harian 100 mm',
              'tc = 0,0195 L^0,77 S^-0,385 (menit, Kirpich) dengan L = 1,4 A^0,6 km (Hack) dan S = relief/L; intensitas Mononobe I = R24/24 x (24/tc)^(2/3) dengan R24 = 100 mm; Q = 0,278 C I A dengan C rata-rata Hassing sub-DAS.',
              ['cop', 'soil', 'wc'], 'Kirpich, Z. P. 1940. Time of concentration of small agricultural watersheds. Civil Engineering 10; Suripin (2004); SNI 2415:2016 Tata Cara Perhitungan Debit Banjir Rencana.',
              'Metode rasional cocok untuk DAS kecil (< 50 km2); hujan rencana 100 mm adalah skenario, bukan hasil analisis frekuensi.', shp=D.shp)
    air = np.zeros(G.shape, bool)
    if D.air is not None and len(D.air): air |= rasterkan(D.air.geometry.values, G).astype(bool)
    if h is not None: air |= h.sungai.reshape(G.shape)
    js = jarak(air, G); js[~M] = np.nan
    W.tif('hidrologi_lanjutan', 'olahan2_jarak_ke_sungai_badan_air_m', js, 'float32', -9999, 'Jarak ke sungai atau badan air terdekat (m)', 'Jarak garis lurus ke sungai/perairan OSM atau jaringan aliran DEM.', ['osm', 'cop'], presisi=0)
    kerap = ndi.uniform_filter(air.astype('float32'), size=max(3, int(round(1000 / D.res_m))))
    ch = D.ch if D.ch is not None else np.full(G.shape, 2000.0, 'float32')
    parts = [(0.25, skor(D.lereng_pct, [3, 8, 15, 30], [5, 4, 3, 2, 1])), (0.20, skor(ch, [1500, 2000, 2500, 3000], [1, 2, 3, 4, 5])),
             (0.20, skor(pas, [20, 35, 50, 65], [1, 2, 3, 4, 5]) if pas is not None else None), (0.15, skor(kerap, [0.02, 0.05, 0.1, 0.2], [5, 4, 3, 2, 1])),
             (0.10, skor_wc(wc, {10: 5, 95: 4, 20: 4, 30: 3, 40: 3, 90: 4, 60: 2, 50: 1})), (0.10, skor(h.hand, [2, 5, 15, 40], [5, 4, 3, 2, 1]) if h is not None else None)]
    nb = [('lereng', .25), ('curah hujan', .2), ('kadar pasir tanah', .2), ('kerapatan alur (rendah = meresap)', .15), ('tutupan lahan', .1), ('HAND (dekat muka air)', .1)]
    S_, _ = gabung(parts); pa = kelas5(S_); pa[wc == 80] = 0
    W.tif('hidrologi_lanjutan', 'olahan2_potensi_air_tanah', pa, 'uint8', 0, 'Potensi air tanah (indikatif, 5 kelas)', f'Overlay skor berbobot: {teks_bobot(nb, parts)}.',
          ['cop', 'chirps', 'soil', 'wc', 'osm'], 'Pendekatan analisis multikriteria zona potensi air tanah, misal Jha, M. K. dkk. 2010. Groundwater management and development by integrated remote sensing and GIS. Water Resources Management 24.', LR,
          'Indikatif. Tanpa data geologi/akuifer dan sumur. Bukan peta Cekungan Air Tanah (CAT) resmi.')
    s_inf = skor(pas, [20, 35, 50, 65], [1, 2, 3, 4, 5]) if pas is not None else np.full(G.shape, 3.0, 'float32')
    s_ch = skor(ch, [1500, 2000, 2500, 3000], [1, 2, 3, 4, 5]); s_sl = skor(D.lereng_pct, [8, 15, 25, 40], [5, 4, 3, 2, 1])
    s_tl = skor_wc(wc, {10: 5, 95: 5, 20: 4, 40: 3, 30: 3, 90: 4, 60: 2, 50: 1})
    pot = (s_inf * 0.4 + s_ch * 0.3 + s_sl * 0.3); akt = (pot * 0.7 + s_tl * 0.3)
    kr_ = np.select([akt >= 4.2, akt >= 3.4, akt >= 2.6, akt >= 1.8], [1, 2, 3, 4], 5).astype('uint8'); kr_[wc == 80] = 0
    W.tif('hidrologi_lanjutan', 'olahan2_kondisi_daerah_resapan', [kr_, pot, akt], 'float32', -9999, 'Kondisi daerah resapan air (potensi alami dan aktual)',
          'Potensi resapan = infiltrasi tanah (tekstur pasir, 40%) + curah hujan (30%) + lereng (30%). Aktual = 70% potensi + 30% tutupan lahan. Kelas: 1 baik ... 5 sangat buruk.',
          ['soil', 'chirps', 'cop', 'wc'], 'Peraturan Menteri Kehutanan No. P.32/Menhut-II/2009 tentang Tata Cara Penyusunan RTkRHL-DAS (penilaian daerah resapan), disederhanakan.',
          [(1, 'Baik', '#1a9850'), (2, 'Normal alami', '#a6d96a'), (3, 'Mulai kritis', '#ffffbf'), (4, 'Agak kritis', '#fdae61'), (5, 'Kritis', '#d73027')], desc=['kelas', 'potensi', 'aktual'], presisi=2)
    if h is not None:
        spi = np.log(np.maximum(h.sca, 1) * np.maximum(np.tan(np.radians(D.lereng_deg)), 0.001)).astype('float32')
        W.tif('hidrologi_lanjutan', 'olahan2_indeks_daya_alir_spi', spi, 'float32', -9999, 'Stream Power Index (ln, daya erosi aliran permukaan)', 'SPI = ln(luas tangkapan spesifik x tan lereng). Nilai tinggi = alur/parit berpotensi tergerus.', ['cop'],
              'Moore, I. D., Grayson, R. B. dan Ladson, A. R. 1991. Digital terrain modelling. Hydrological Processes 5: 3-30.', presisi=2)
        if D.jalan is not None and len(D.jalan):
            j = D.jalan[D.jalan.geom_type.isin(['LineString', 'MultiLineString'])]
            if len(j):
                seg = shapely.segmentize(j.geometry.values, 100 / 111320.0); pts, nm, kl = [], [], []
                for g_, a, b in zip(seg, j.nama.values, j.kelas_osm.values):
                    for c in shapely.get_coordinates(g_)[::2]: pts.append(c); nm.append(a); kl.append(b)
                if pts:
                    pts = np.array(pts); rr, cc = G.rc(pts[:, 0], pts[:, 1]); ok = (rr >= 0) & (rr < G.H) & (cc >= 0) & (cc < G.W)
                    rr, cc, pts = rr[ok], cc[ok], pts[ok]; nm = np.array(nm, object)[ok]; kl = np.array(kl, object)[ok]
                    hand = h.hand[rr, cc]; twi = h.twi[rr, cc]; acc = h.acc_km2[rr, cc]
                    pil = (hand < 1) & ((twi > 12) | (acc > 0.5))
                    if pil.any():
                        g = gpd.GeoDataFrame({'nama_jalan': nm[pil], 'kelas_osm': kl[pil], 'hand_m': hand[pil].round(2), 'twi': twi[pil].round(1), 'luas_hulu_km2': acc[pil].round(2)},
                                             geometry=gpd.points_from_xy(pts[pil, 0], pts[pil, 1]), crs=4326)
                        W.vek('hidrologi_lanjutan', 'olahan2_titik_rawan_genangan_jalan', {'rawan_genangan_jalan': g}, 'Titik jalan rawan genangan (indikatif)',
                              'Titik sampel tiap sekitar 200 m di sepanjang jalan yang HAND-nya < 1 m dan berada di jalur aliran (TWI > 12 atau luas hulu > 0,5 km2).', ['osm', 'cop'], '',
                              'Tanpa data drainase jalan dan gorong-gorong.', shp=D.shp)

def produk_hutan2(D, W):
    G, M = D.G, D.M
    if D.tc is None or D.loss is None: D.prod.lewati('Hutan lanjutan', 'data Hansen fase 1 tidak ada'); return
    h0 = (D.tc >= 30) & M; L = D.loss; h24 = h0 & (L == 0)
    W.tif('hutan_lanjutan', 'olahan2_tutupan_hutan_2024', h24.astype('uint8') + (h0 & ~h24).astype('uint8') * 2, 'uint8', 0, 'Tutupan hutan 2024 dan hutan yang hilang 2001-2024',
          'Hutan 2000 = tutupan pohon Hansen >= 30%. 1 = masih berhutan 2024, 2 = hilang 2001-2024.', ['hansen'], 'Hansen dkk. (2013).', [(1, 'Hutan 2024', '#006d2c'), (2, 'Hutan hilang 2001-2024', '#fd8d3c')])
    baru = h0 & (L >= 20); lama = h0 & (L >= 15) & (L < 20)
    jb = jarak(baru, G)
    fr = np.zeros(G.shape, 'uint8'); fr[h24 & (jb <= 1000)] = 2; fr[h24 & (jb <= 300)] = 1; fr[baru] = 3
    if fr.any():
        W.tif('hutan_lanjutan', 'olahan2_garis_depan_deforestasi', fr, 'uint8', 0, 'Garis depan deforestasi: hutan tersisa yang dekat kehilangan terbaru (2020-2024)',
              '3 = hilang 2020-2024; 1 = hutan 2024 dalam 300 m dari kehilangan itu; 2 = hutan 2024 dalam 300-1.000 m.', ['hansen'], 'Konsep deforestation frontier, misal Pacheco, P. dkk. 2021. Deforestation fronts. WWF.',
              [(1, 'Hutan sangat terancam (< 300 m)', '#d73027'), (2, 'Hutan terancam (300-1.000 m)', '#fdae61'), (3, 'Hilang 2020-2024', '#7f0000')])
    rec = (h0 & (L >= 15)).astype('float32') * G.ha
    sig = max(1, 1000 / D.res_m); kd = ndi.gaussian_filter(rec, sig) / (G.m2 / 1e6) * 100
    if rec.any():
        W.tif('hutan_lanjutan', 'olahan2_hotspot_kehilangan_hutan', [kelas5(skor(kd, [1, 5, 15, 30], [1, 2, 3, 4, 5])), kd], 'float32', -9999, 'Hotspot kehilangan hutan 2015-2024',
              'Kepadatan kernel Gaussian (sigma 1 km) luas hutan hilang 2015-2024 (ha per km2 x 100 = persen). Kelas: < 1, 1-5, 5-15, 15-30, > 30%.', ['hansen'], '', LR, desc=['kelas', 'persen'], presisi=2)
    jj = jarak(rasterkan(D.jalan.geometry.values, G).astype(bool), G) if D.jalan is not None and len(D.jalan) else np.full(G.shape, 1e5, 'float32')
    lab, n = ndi.label(h24, structure=np.ones((3, 3)))
    if n:
        sz = np.bincount(lab.ravel()) * G.ha; besar = (sz >= 500)[lab] & h24
        utuh = besar & (jj > 1000) & (jb > 500)
        if utuh.any():
            W.tif('hutan_lanjutan', 'olahan2_hutan_utuh_indikatif', utuh.astype('uint8'), 'uint8', 0, 'Hutan utuh indikatif',
                  'Hutan 2024 pada hamparan >= 500 ha, lebih dari 1 km dari jalan, dan lebih dari 500 m dari kehilangan 2020-2024.', ['hansen', 'osm'],
                  'Mengacu konsep Intact Forest Landscape (Potapov dkk. 2017) dalam skala lokal yang jauh lebih kecil.', [(1, 'Hutan utuh indikatif', '#00441b')])
        sedang = (sz >= 50)[lab] & h24
        gap = ndi.binary_closing(sedang, structure=np.ones((3, 3)), iterations=max(1, int(round(150 / D.res_m)))) & ~h24 & M
        if gap.any():
            W.tif('hutan_lanjutan', 'olahan2_koridor_hutan_potensial', gap.astype('uint8'), 'uint8', 0, 'Celah sempit antar petak hutan (calon koridor)',
                  'Sel bukan hutan yang tertutup oleh operasi closing morfologi (radius sekitar 150 m) di antara petak hutan >= 50 ha, yaitu celah <= sekitar 300 m.', ['hansen'],
                  'Pendekatan morfologi spasial (Vogt dkk. 2007) untuk konektivitas.', [(1, 'Calon koridor', '#e7298a')])
    agb = None; p = D.f('biomassa_dan_karbon_cci_2020_100m.tif')
    if p: agb = ke_grid(p, G, band=1, rs='bil')
    if agb is None or not np.isfinite(agb).any(): agb = np.where(D.tc >= 30, 2.5 * D.tc, 0).astype('float32'); sumber_agb = 'pendekatan 2,5 x persen tutupan pohon (maks 250 Mg/ha)'
    else: sumber_agb = 'biomassa ESA CCI 2020 (fase 4)'
    ef = np.where(h0 & (L > 0), np.nan_to_num(agb) * 1.24 * 0.47 * 44 / 12, 0).astype('float32')
    W.tif('hutan_lanjutan', 'olahan2_emisi_karbon_dari_deforestasi', ef, 'float32', -9999, 'Emisi CO2 dari kehilangan hutan 2001-2024 (ton CO2 per ha)',
          f'Biomassa atas tanah dari {sumber_agb}, ditambah biomassa bawah tanah (rasio akar 0,24), fraksi karbon 0,47, dikali 44/12. Dihitung pada piksel hutan yang hilang.', ['hansen'],
          'IPCC. 2006. Guidelines for National Greenhouse Gas Inventories, Vol. 4 AFOLU; rasio akar-tajuk 0,24 (Mokany dkk. 2006).', presisi=1,
          catatan='Perkiraan kasar; biomassa sebelum hilang tidak diketahui sehingga dipakai pendekatan.')
    rows = [dict(tahun=2000 + y, emisi_ton_co2=round(float(ef[(L == y) & h0].sum() * G.ha), 1), hutan_hilang_ha=round(float(((L == y) & h0).sum() * G.ha), 2)) for y in range(1, 25)]
    W.csv('hutan_lanjutan', 'statistik_emisi_karbon_per_tahun', pd.DataFrame(rows), 'Emisi CO2 dan luas hutan hilang per tahun', 'Jumlah emisi per piksel hilang x luas piksel.', ['hansen'], 'IPCC (2006).')
    lab_k, kec = label_kecamatan(D)
    if lab_k is not None:
        nk = len(kec); g = kec[['nama', 'geometry']].copy()
        g['hutan_2000_ha'] = (per_kec(lab_k, nk, h0) * G.ha).round(1)
        for a, b in [(1, 10), (11, 20), (21, 24)]:
            g[f'hilang_{2000 + a}_{2000 + b}_ha'] = (per_kec(lab_k, nk, h0 & (L >= a) & (L <= b)) * G.ha).round(1)
        g['hutan_2024_ha'] = (per_kec(lab_k, nk, h24) * G.ha).round(1)
        g['laju_persen_per_tahun'] = ((g.hutan_2000_ha - g.hutan_2024_ha) / g.hutan_2000_ha.clip(lower=0.01) / 24 * 100).round(3)
        W.vek('hutan_lanjutan', 'olahan2_laju_deforestasi_per_kecamatan', {'deforestasi_kecamatan': g}, 'Luas hutan dan laju deforestasi per kecamatan dan per dekade',
              'Penjumlahan piksel Hansen per kecamatan. Laju = (hutan 2000 - hutan 2024) / hutan 2000 / 24 tahun.', ['hansen', 'osm'], '', shp=D.shp)

def produk_penduduk2(D, W):
    G, M = D.G, D.M; pop = D.pop if D.pop is not None else None
    if pop is None: D.prod.lewati('Penduduk lanjutan', 'tidak ada data penduduk'); return
    gr = {k: pop_grid(D, f'penduduk_meta_hrsl_30m_{k}.tif') for k in ['laki_laki', 'perempuan', 'balita', 'lansia_60plus', 'pemuda_15_24', 'perempuan_usia_subur_15_49']}
    tot = rata_jendela(pop, D); ada = tot > 1e-3
    def rasio(a, b, f=100):
        return np.where(ada & (rata_jendela(b, D) > 1e-3), rata_jendela(a, D) / np.maximum(rata_jendela(b, D), 1e-6) * f, np.nan).astype('float32')
    if gr['laki_laki'] is not None and gr['perempuan'] is not None:
        W.tif('penduduk_lanjutan', 'olahan2_rasio_jenis_kelamin', rasio(gr['laki_laki'], gr['perempuan']), 'float32', -9999, 'Rasio jenis kelamin (laki-laki per 100 perempuan), jendela 1 km',
              'Penduduk model HRSL laki-laki dibagi perempuan x 100 dalam jendela bergerak 1 km.', ['hrsl'], 'Meta dan CIESIN, High Resolution Settlement Layer (kelompok penduduk).', presisi=1)
    for k, nm in [('balita', 'balita (0-4 tahun)'), ('lansia_60plus', 'lansia (60 tahun ke atas)'), ('pemuda_15_24', 'pemuda (15-24 tahun)'), ('perempuan_usia_subur_15_49', 'perempuan usia subur (15-49 tahun)')]:
        if gr[k] is not None:
            W.tif('penduduk_lanjutan', f'olahan2_proporsi_{k}_persen', rasio(gr[k], pop), 'float32', -9999, f'Proporsi {nm} terhadap total penduduk (%), jendela 1 km',
                  f'Penduduk model HRSL kelompok {nm} dibagi total penduduk HRSL dalam jendela bergerak 1 km.', ['hrsl'], 'Meta dan CIESIN, HRSL.', presisi=1)
    if gr['balita'] is not None and gr['lansia_60plus'] is not None:
        tg = gr['balita'] + gr['lansia_60plus']
        W.tif('penduduk_lanjutan', 'olahan2_rasio_ketergantungan_proksi', rasio(tg, np.maximum(pop - tg, 0)), 'float32', -9999, 'Rasio ketergantungan proksi (balita + lansia per 100 penduduk lain), jendela 1 km',
              'Proksi karena HRSL tidak memuat kelompok 5-14 tahun: (balita + lansia 60+) / (total - balita - lansia) x 100.', ['hrsl'], 'Konsep rasio ketergantungan BPS, disesuaikan dengan kelompok yang tersedia.', presisi=1,
              catatan='Lebih kecil dari rasio ketergantungan BPS karena anak 5-14 tahun tidak terhitung sebagai tanggungan.')
    W.tif('penduduk_lanjutan', 'olahan2_penduduk_di_lereng_curam', np.where(D.lereng_pct > 25, pop, 0).astype('float32'), 'float32', -9999, 'Penduduk yang tinggal di lereng > 25% (jiwa per sel)',
          'Penduduk model per sel pada sel dengan lereng lebih dari 25%.', ['hrsl', 'cop'], '', presisi=2)
    if D.pesisir:
        W.tif('penduduk_lanjutan', 'olahan2_penduduk_dataran_rendah_pesisir', np.where(D.Zf <= 5, pop, 0).astype('float32'), 'float32', -9999, 'Penduduk di dataran rendah <= 5 m dpl (jiwa per sel)',
              'Penduduk model per sel pada ketinggian DEM <= 5 m (rawan rob, kenaikan muka laut, tsunami).', ['hrsl', 'cop'], 'Konsep Low Elevation Coastal Zone (McGranahan dkk. 2007), ambang 5 m.', presisi=2)
    wt = baca(D, 'olahan_waktu_tempuh_motor_menit.tif', desc='faskes')
    if wt is not None:
        W.tif('penduduk_lanjutan', 'olahan2_penduduk_tanpa_akses_faskes_30_menit', np.where(np.nan_to_num(wt, nan=999) > 30, pop, 0).astype('float32'), 'float32', -9999,
              'Penduduk yang perlu lebih dari 30 menit naik motor ke faskes terdekat (jiwa per sel)', 'Penduduk model pada sel dengan waktu tempuh motor ke faskes > 30 menit (fase 3).', ['hrsl', 'osm', 'poi'], '', presisi=2)
    lab, kec = label_kecamatan(D)
    if lab is not None:
        nk = len(kec); g = kec[['nama', 'geometry']].copy(); g['luas_km2'] = (g.to_crs(6933).area / 1e6).round(2)
        g['penduduk'] = per_kec(lab, nk, pop).round(); g['kepadatan_jiwa_km2'] = (g.penduduk / g.luas_km2.clip(lower=0.01)).round(1)
        for k, c in [('laki_laki', 'laki_laki'), ('perempuan', 'perempuan'), ('balita', 'balita'), ('lansia_60plus', 'lansia'), ('pemuda_15_24', 'pemuda'), ('perempuan_usia_subur_15_49', 'pus')]:
            if gr[k] is not None: g[c] = per_kec(lab, nk, gr[k]).round()
        if 'laki_laki' in g and 'perempuan' in g: g['rasio_jk'] = (g.laki_laki / g.perempuan.clip(lower=1) * 100).round(1)
        for c in ['balita', 'lansia', 'pemuda', 'pus']:
            if c in g: g[f'persen_{c}'] = (g[c] / g.penduduk.clip(lower=1) * 100).round(2)
        if D.jalan is not None and len(D.jalan):
            pj = f3.panjang_per_sel(G, D.jalan.geometry.values); g['jalan_km'] = per_kec(lab, nk, pj).round(2)
            g['penduduk_per_km_jalan'] = (g.penduduk / g.jalan_km.clip(lower=0.01)).round(1); g['kepadatan_jalan_km_km2'] = (g.jalan_km / g.luas_km2.clip(lower=0.01)).round(3)
        W.vek('penduduk_lanjutan', 'olahan2_indikator_penduduk_per_kecamatan', {'penduduk_kecamatan': g}, 'Indikator kependudukan per kecamatan',
              'Penjumlahan penduduk model HRSL per kecamatan: kepadatan, rasio jenis kelamin, proporsi kelompok umur, panjang jalan dan penduduk per km jalan.', ['hrsl', 'osm'], '',
              'Angka model, bukan hasil sensus/registrasi BPS dan Dukcapil.', shp=D.shp)

# ================= TAHAP C =================
try:
    import rupabumi_fase4 as _f4      # mendaftarkan sumber fase 4 (Esri, MODIS, Global Solar/Wind Atlas, CCI) ke f3.SUMBER
except Exception as _e: log('fase 3B: sumber fase 4 tidak terdaftar:', repr(_e)[:100])
IO_NAMA = {1: 'Air', 2: 'Pohon', 4: 'Vegetasi tergenang', 5: 'Tanaman pertanian', 7: 'Terbangun', 8: 'Lahan terbuka', 9: 'Salju/es', 10: 'Awan', 11: 'Semak dan padang rumput'}
def esri(D):
    p = D.f('tutupan_lahan_esri_io_10m_2017_2023.tif')
    if not p: return None, None
    with rasterio.open(p) as s: n = s.count; ds = list(s.descriptions)
    th = [int(d) if d and d.isdigit() else 2017 + i for i, d in enumerate(ds)]
    return {t: np.nan_to_num(ke_grid(p, D.G, band=i + 1, rs='mode'), nan=0).astype('uint8') for i, t in enumerate(th)}, th
def produk_perubahan_lahan(D, W):
    G, M = D.G, D.M; E, th = esri(D)
    if E is None: D.prod.lewati('Perubahan lahan Esri', 'paket tutupan lahan fase 4 belum ada'); return
    a0, a1 = E[th[0]], E[th[-1]]; t0, t1 = th[0], th[-1]
    kode = np.where(M & (a0 > 0) & (a1 > 0), a0.astype('int16') * 100 + a1, 0).astype('int16')
    pas = sorted({int(x) for x in np.unique(kode[kode > 0])}); leg = []
    pal = ['#1b9e77', '#d95f02', '#7570b3', '#e7298a', '#66a61e', '#e6ab02', '#a6761d', '#666666', '#1f78b4', '#b2df8a', '#fb9a99', '#fdbf6f', '#cab2d6', '#ffff99', '#8dd3c7', '#bebada', '#fb8072', '#80b1d3']
    for i, k in enumerate(pas):
        a, b = divmod(k, 100); leg.append((k, f'{IO_NAMA.get(a, a)} tetap' if a == b else f'{IO_NAMA.get(a, a)} ke {IO_NAMA.get(b, b)}', '#e0e0e0' if a == b else pal[i % len(pal)]))
    W.tif('perubahan_lahan', f'olahan2_perubahan_tutupan_lahan_{t0}_{t1}', kode, 'int16', 0, f'Perubahan tutupan lahan {t0}-{t1} (kode dari-ke)', f'Kode = kelas {t0} x 100 + kelas {t1} (kelas Esri: 1 air, 2 pohon, 4 vegetasi tergenang, 5 pertanian, 7 terbangun, 8 terbuka, 11 semak/padang rumput).',
          ['io'], 'Karra dkk. (2021); Pontius, R. G. dkk. 2004. Detecting important categorical land changes while accounting for persistence. Agriculture, Ecosystems and Environment 101: 251-268.', leg)
    mat = pd.crosstab(pd.Series(a0[M]).map(IO_NAMA), pd.Series(a1[M]).map(IO_NAMA)) * G.ha
    W.csv('perubahan_lahan', f'matriks_transisi_{t0}_{t1}_ha', mat.round(2).reset_index(), f'Matriks transisi tutupan lahan {t0}-{t1} (ha)', 'Baris = kelas awal, kolom = kelas akhir.', ['io'])
    tb = np.zeros(G.shape, 'uint16')
    for i in range(1, len(th)):
        baru = (E[th[i]] == 7) & (E[th[i - 1]] != 7) & (tb == 0); tb[baru] = th[i]
    tb[~M] = 0
    W.tif('perubahan_lahan', 'olahan2_ekspansi_terbangun_per_tahun', tb, 'uint16', 0, f'Tahun pertama menjadi area terbangun ({th[1]}-{t1})', 'Tahun pertama sel berubah menjadi kelas terbangun dari kelas lain pada data Esri tahunan.', ['io'],
          'Karra dkk. (2021).', [(t, str(t), c) for t, c in zip(th[1:], ['#fee5d9', '#fcbba1', '#fc9272', '#fb6a4a', '#de2d26', '#a50f15'])])
    af = np.zeros(G.shape, 'uint8'); af[(a0 == 5) & (a1 == 7)] = 1; af[(a0 == 5) & np.isin(a1, [8, 11])] = 2; af[(a0 == 2) & (a1 == 5)] = 3; af[(a0 == 2) & (a1 == 7)] = 4; af[(a0 == 2) & np.isin(a1, [8, 11])] = 5; af[~M] = 0
    W.tif('perubahan_lahan', f'olahan2_alih_fungsi_lahan_{t0}_{t1}', af, 'uint8', 0, f'Alih fungsi lahan pertanian dan hutan {t0}-{t1}', 'Dari pasangan kelas Esri tahun awal dan akhir.', ['io'], 'Karra dkk. (2021).',
          [(1, 'Pertanian ke terbangun', '#e31a1c'), (2, 'Pertanian ke terbuka/semak', '#fdbf6f'), (3, 'Pohon ke pertanian', '#ff7f00'), (4, 'Pohon ke terbangun', '#6a3d9a'), (5, 'Pohon ke terbuka/semak', '#b15928')])
    nub = sum((E[th[i]] != E[th[i - 1]]).astype('uint8') for i in range(1, len(th))); nub[~M] = 255
    W.tif('perubahan_lahan', 'olahan2_frekuensi_perubahan_tutupan', nub, 'uint8', 255, f'Jumlah pergantian kelas tutupan lahan {t0}-{t1}', '0 = stabil; nilai tinggi bisa menandai lahan dinamis (rotasi tanaman, tambak, lahan basah) atau kesalahan klasifikasi.', ['io'], '')
    st = np.stack([E[t] for t in th]); dom = np.zeros(G.shape, 'uint8'); best = np.zeros(G.shape, 'uint8')
    for k in IO_NAMA:
        c = (st == k).sum(axis=0).astype('uint8'); lb = c > best; dom[lb] = k; best[lb] = c[lb]
    del st; dom[~M] = 0
    W.tif('perubahan_lahan', f'olahan2_tutupan_lahan_dominan_{t0}_{t1}', dom, 'uint8', 0, f'Tutupan lahan paling sering {t0}-{t1} (modus)', 'Kelas yang paling sering muncul per sel selama periode; meredam salah klasifikasi tahunan.', ['io'], '', _f4.IO_LEG if '_f4' in globals() else None)
    lab, kec = label_kecamatan(D)
    if lab is not None:
        nk = len(kec); g = kec[['nama', 'geometry']].copy()
        for k, nm in [(7, 'terbangun'), (2, 'pohon'), (5, 'pertanian')]:
            x0 = per_kec(lab, nk, a0 == k) * G.ha; x1 = per_kec(lab, nk, a1 == k) * G.ha
            g[f'{nm}_{t0}_ha'] = x0.round(1); g[f'{nm}_{t1}_ha'] = x1.round(1); g[f'{nm}_ubah_persen'] = ((x1 - x0) / np.maximum(x0, 0.01) * 100).round(2)
        W.vek('perubahan_lahan', 'olahan2_laju_perubahan_lahan_per_kecamatan', {'perubahan_kecamatan': g}, f'Luas dan persentase perubahan terbangun, pohon, pertanian per kecamatan {t0}-{t1}', 'Penjumlahan piksel Esri per kecamatan.', ['io', 'osm'], shp=D.shp)
    # proyeksi terbangun 2030 (permintaan dari laju tahunan, alokasi berdasarkan potensi)
    nb0 = (a0 == 7)[M].sum(); nb1 = (a1 == 7)[M].sum()
    if nb1 > 0 and t1 > t0:
        r_ = max(0.0, (nb1 / max(nb0, 1)) ** (1 / (t1 - t0)) - 1); target = int(round(nb1 * (1 + r_) ** (2030 - t1)))
        tambah = max(0, target - nb1)
        jb = jarak(a1 == 7, G); jj = jarak(rasterkan(D.jalan.geometry.values, G).astype(bool), G) if D.jalan is not None and len(D.jalan) else np.full(G.shape, 1e4, 'float32')
        pot = -(jb / 500 + jj / 1000 + D.lereng_pct / 10)
        boleh = M & ~np.isin(a1, [1, 4, 7]) & (D.lereng_pct < 25)
        if tambah and boleh.any():
            v = np.where(boleh, pot, -np.inf).ravel(); idx = np.argpartition(-v, min(tambah, boleh.sum()) - 1)[:min(tambah, boleh.sum())]
            p30 = a1.copy(); p30.ravel()[idx] = 7
        else: p30 = a1.copy()
        p30[~M] = 0
        W.tif('perubahan_lahan', 'olahan2_proyeksi_tutupan_lahan_2030', p30, 'uint8', 0, 'Proyeksi tutupan lahan 2030 (skenario tren terbangun)',
              f'Permintaan luas terbangun 2030 dari laju pertumbuhan tahunan {t0}-{t1} ({r_ * 100:.2f}%/tahun). Tambahan dialokasikan ke sel dengan potensi tertinggi (dekat terbangun dan jalan, lereng landai), bukan air atau lereng > 25%. Kelas lain dianggap tetap.',
              ['io', 'osm', 'cop'], 'Pendekatan permintaan-alokasi seperti model CLUE-S (Verburg, P. H. dkk. 2002. Environmental Management 30: 391-405), sangat disederhanakan.', _f4.IO_LEG if '_f4' in globals() else None,
              'Skenario, bukan prediksi pasti. Tidak memperhitungkan rencana tata ruang dan kebijakan.')
    D.E = E; D.esri_akhir = a1

def produk_jasa_ekosistem(D, W):
    G, M = D.G, D.M; wc = D.wc
    if wc is None: return
    def tulis(kode, nama, tabel, metode, tambah=None, src=('wc',)):
        s = skor_wc(wc, tabel, 0)
        if tambah is not None: s = np.clip(s * 0.6 + tambah * 0.4, 0, 5)
        k = np.where(M & (s > 0), np.clip(np.round(s), 1, 5), 0).astype('uint8')
        W.tif('jasa_ekosistem', f'olahan2_jasa_ekosistem_{kode}', k, 'uint8', 0, f'Jasa ekosistem: {nama} (indikatif, 5 kelas)', metode, list(src),
              'Burkhard, B. dkk. 2012. Mapping ecosystem service supply, demand and budgets. Ecological Indicators 21: 17-29; Permen LHK No. P.13/2019 (pendekatan jasa ekosistem dalam DDDT LH).', LR,
              'Pendekatan matriks tutupan lahan (proksi); bukan pengukuran langsung.')
    tulis('penyedia_pangan', 'penyedia pangan', {40: 5, 30: 3, 20: 2, 10: 2, 90: 2, 95: 3, 80: 3, 60: 1, 50: 1}, 'Skor kapasitas per kelas WorldCover (pertanian 5, mangrove/perairan 3, padang rumput 3, hutan/semak 2, terbangun dan terbuka 1).')
    wy = None
    if D.ch is not None:
        et = 26.3 - 0.6 * D.Zf / 100
        wy = skor(D.ch - (1000 + 20 * et), [500, 1000, 1500, 2000], [1, 2, 3, 4, 5])
    tulis('penyedia_air', 'penyedia air', {10: 5, 95: 4, 90: 4, 80: 5, 20: 3, 30: 3, 40: 2, 60: 1, 50: 1}, 'Skor tutupan lahan (60%) dan surplus hujan terhadap penguapan tahunan pendekatan (40%).', wy, ('wc', 'chirps'))
    rt = skor(D.lereng_pct, [3, 8, 15, 30], [5, 4, 3, 2, 1])
    tulis('pengatur_banjir', 'pengatur tata air dan banjir', {10: 5, 95: 5, 90: 5, 20: 4, 30: 3, 40: 3, 60: 1, 50: 1, 80: 4}, 'Skor tutupan lahan (60%) dan kemampuan menahan air dari lereng landai (40%).', rt, ('wc', 'cop'))
    ca = None
    if D.tc is not None: ca = skor(np.where(D.loss > 0, 0, D.tc) if D.loss is not None else D.tc, [10, 30, 50, 70], [1, 2, 3, 4, 5])
    tulis('pengatur_iklim', 'pengatur iklim (penyimpan karbon)', {10: 5, 95: 5, 90: 4, 20: 3, 30: 2, 40: 2, 60: 1, 50: 1, 80: 1}, 'Skor tutupan lahan (60%) dan persen tutupan pohon 2024 Hansen (40%).', ca, ('wc', 'hansen'))
    jj = jarak(rasterkan(D.jalan.geometry.values, G).astype(bool), G) if D.jalan is not None and len(D.jalan) else np.full(G.shape, 1e4, 'float32')
    hb = skor(jj, [250, 500, 1000, 3000], [1, 2, 3, 4, 5])
    tulis('habitat', 'habitat keanekaragaman hayati', {10: 5, 95: 5, 90: 4, 80: 3, 20: 3, 30: 3, 40: 2, 60: 1, 50: 1}, 'Skor tutupan alami (60%) dan jauh dari jalan (40%).', hb, ('wc', 'osm'))
    air = np.zeros(G.shape, bool)
    if D.air is not None and len(D.air): air |= rasterkan(D.air.geometry.values, G).astype(bool)
    dek = skor(jarak(air, G), [200, 500, 1000, 3000], [5, 4, 3, 2, 1]) * 0.5 + skor(D.lereng_pct, [3, 8, 15, 30], [2, 3, 4, 5, 5]) * 0.5
    tulis('rekreasi_estetika', 'rekreasi dan keindahan alam', {10: 5, 95: 4, 80: 5, 90: 4, 20: 3, 30: 4, 40: 3, 60: 2, 50: 1}, 'Skor kealamian tutupan lahan (60%) dan kedekatan dengan air serta variasi relief (40%).', dek, ('wc', 'osm', 'cop'))
    er = baca(D, 'olahan_erosi_usle.tif')
    ec = None
    if er is not None: ec = skor(er, [15, 60, 180, 480], [5, 4, 3, 2, 1])
    tulis('pengendali_erosi', 'pengendali erosi', {10: 5, 95: 5, 90: 5, 20: 4, 30: 4, 40: 2, 60: 1, 50: 3, 80: 3}, 'Skor tutupan lahan (60%) dan kebalikan laju erosi USLE fase 3 (40%).', ec, ('wc', 'cop', 'soil', 'chirps'))
    lab, kec = label_kecamatan(D)
    if lab is not None and D.pop is not None:
        nk = len(kec); g = kec[['nama', 'geometry']].copy()
        g['lahan_pertanian_ha'] = (per_kec(lab, nk, wc == 40) * G.ha).round(1); g['penduduk'] = per_kec(lab, nk, D.pop).round()
        g['produksi_setara_beras_ton'] = (g.lahan_pertanian_ha * 5.0 * 0.6).round(1); g['kebutuhan_ton'] = (g.penduduk * 0.139).round(1)
        g['rasio_daya_dukung'] = (g.produksi_setara_beras_ton / g.kebutuhan_ton.clip(lower=0.01)).round(2)
        g['status'] = np.where(g.rasio_daya_dukung >= 1, 'surplus (terlampaui belum)', 'defisit (terlampaui)')
        W.vek('jasa_ekosistem', 'olahan2_daya_dukung_pangan_per_kecamatan', {'daya_dukung_pangan': g}, 'Daya dukung pangan per kecamatan (sederhana)',
              'Produksi setara beras = luas pertanian WorldCover x 5 ton GKG/ha x 0,6 (rendemen dan sebagian lahan untuk komoditas lain). Kebutuhan = penduduk model x 139 kg beras/kapita/tahun. Rasio >= 1 = surplus.',
              ['wc', 'hrsl', 'osm'], 'Permen LH No. 17 Tahun 2009 tentang Pedoman Penentuan Daya Dukung Lingkungan Hidup; konsumsi beras per kapita BPS (sekitar 139 kg/tahun).', 'Sangat disederhanakan: tidak membedakan sawah dan ladang, indeks pertanaman, dan perdagangan antarwilayah.', shp=D.shp)

def produk_kota(D, W):
    G, M = D.G, D.M
    if D.bld_n is None: D.prod.lewati('Permukiman dan kota', 'data bangunan tidak ada'); return
    f = max(1, int(round(100 / D.res_m))); Gk = G.turun(f) if f > 1 else G
    def ke100(a, how='sum'): return f3.blok(a.astype('float32'), f, how)[:Gk.H, :Gk.W] if f > 1 else a
    Mk = ke100(M.astype('float32'), 'max') > 0
    luas = ke100(D.bld_luas); n = ke100(D.bld_n); sel_m2 = Gk.m2
    tutup = np.clip(luas / sel_m2 * 100, 0, 100)
    W.tif('permukiman_kota', 'olahan2_rasio_tutupan_bangunan_persen', tutup, 'float32', -9999, 'Rasio tutupan bangunan (%) per sel sekitar 100 m', 'Jumlah luas tapak bangunan dibagi luas sel.', ['osm'], 'Konsep Koefisien Dasar Bangunan (KDB).', G=Gk, M=Mk, presisi=1)
    p = D.f('bangunan.gpkg'); lantai = None
    if p:
        try:
            ada = set(pyogrio.read_info(p)['fields'])
            b = pyogrio.read_dataframe(p, columns=[k for k in ('luas_m2', 'tinggi_m') if k in ada])
            if 'tinggi_m' not in b.columns: b['tinggi_m'] = np.nan
            if 'luas_m2' not in b.columns: b['luas_m2'] = shapely.area(b.to_crs(Gk.crs_m).geometry.values) if hasattr(Gk, 'crs_m') else 0.0
            c = shapely.centroid(b.geometry.values); x, y = shapely.get_x(c), shapely.get_y(c)
            lt = np.clip(np.round(b.tinggi_m.fillna(3.5).values / 3.5), 1, 60); lt[~np.isfinite(lt)] = 1
            lantai = jumlah_titik(Gk, x, y, b.luas_m2.fillna(0).values * lt).astype('float32')
            tinggi = jumlah_titik(Gk, x[lt >= 4], y[lt >= 4]).astype('float32'); del b, c
        except Exception as e: D.prod.lewati('Luas lantai', repr(e)[:100])
    if lantai is not None:
        W.tif('permukiman_kota', 'olahan2_perkiraan_luas_lantai', [lantai, lantai / sel_m2], 'float32', -9999, 'Perkiraan luas lantai bangunan (m2) dan koefisien lantai per sel sekitar 100 m',
              'Luas tapak x jumlah lantai; jumlah lantai = tinggi bangunan / 3,5 m (bila tinggi kosong dianggap 1 lantai). Band 2 = luas lantai / luas sel (mirip KLB).', ['osm'], 'Konsep Koefisien Lantai Bangunan (KLB).', G=Gk, M=Mk, desc=['luas_lantai_m2', 'koef_lantai'], presisi=2,
              catatan='Data tinggi bangunan Overture sering kosong; hasil cenderung di bawah kenyataan.')
        W.tif('permukiman_kota', 'olahan2_kepadatan_bangunan_tinggi', tinggi, 'float32', -9999, 'Jumlah bangunan 4 lantai ke atas per sel sekitar 100 m', 'Bangunan dengan tinggi >= 14 m (4 lantai x 3,5 m).', ['osm'], '', G=Gk, M=Mk, presisi=0)
    pop = ke100(D.pop) if D.pop is not None else np.zeros(Gk.shape)
    pk = pop / (sel_m2 / 1e6); poi = None
    if D.poi is not None and len(D.poi):
        pt = D.poi.geometry.representative_point(); poi = jumlah_titik(Gk, pt.x.values, pt.y.values)
    pj = f3.panjang_per_sel(Gk, D.jalan.geometry.values) / (sel_m2 / 1e6) if D.jalan is not None and len(D.jalan) else None
    sm = lambda a: ndi.uniform_filter(a.astype('float32'), 5)
    parts = [(0.35, skor(sm(tutup), [5, 15, 30, 45], [1, 2, 3, 4, 5])), (0.30, skor(sm(pk), [500, 2000, 5000, 10000], [1, 2, 3, 4, 5])),
             (0.20, skor(sm(poi), [0.5, 2, 5, 10], [1, 2, 3, 4, 5]) if poi is not None else None), (0.15, skor(sm(pj), [2, 5, 10, 15], [1, 2, 3, 4, 5]) if pj is not None else None)]
    nb = [('tutupan bangunan', .35), ('kepadatan penduduk', .3), ('kepadatan POI', .2), ('kepadatan jalan', .15)]
    S_, _ = gabung(parts); ik = kelas5(S_)
    W.tif('permukiman_kota', 'olahan2_indeks_kekotaan', [ik, S_], 'float32', -9999, 'Indeks kekotaan (urban-rural) 5 kelas', f'Skor berbobot (rata-rata jendela sekitar 500 m): {teks_bobot(nb, parts)}. 1 perdesaan ... 5 inti kota.', ['osm', 'hrsl', 'poi'],
          'Konsep klasifikasi urban-rural, misal Degree of Urbanisation (Eurostat/UN 2021) dan kriteria perkotaan BPS, disederhanakan.',
          [(1, 'Perdesaan', '#ffffcc'), (2, 'Peri-urban', '#c2e699'), (3, 'Suburban', '#fdae61'), (4, 'Perkotaan', '#f46d43'), (5, 'Inti kota', '#a50026')], G=Gk, M=Mk, desc=['kelas', 'skor'], presisi=2)
    if pj is not None:
        simp = None
        try:
            u_, n_s, _ = f3.simpul_jalan(D.jalan); ss = u_[n_s >= 3]; simp = jumlah_titik(Gk, ss[:, 0], ss[:, 1]) if len(ss) else None
        except Exception: simp = None
        kj = ndi.uniform_filter(pj, 10); W.tif('akses_layanan', 'olahan2_kepadatan_jalan_km_per_km2', kj, 'float32', -9999, 'Kepadatan jalan (km per km2), rata-rata jendela 1 km', 'Panjang jalan OSM per sel 100 m, dirata-rata dalam jendela 1 km.', ['osm'], '', G=Gk, M=Mk, presisi=2)
        if simp is not None:
            W.tif('akses_layanan', 'olahan2_kepadatan_simpang_per_km2', ndi.uniform_filter(simp.astype('float32'), 10) / (sel_m2 / 1e6), 'float32', -9999, 'Kepadatan simpang jalan (per km2), jendela 1 km', 'Titik pertemuan 3 ruas atau lebih per km2.', ['osm'], 'Ewing, R. dan Cervero, R. 2010. Travel and the built environment. JAPA 76: 265-294.', G=Gk, M=Mk, presisi=2)
            div = None
            if D.poi is not None and len(D.poi):
                kel = D.poi.kelompok.fillna('lain').values; pt = D.poi.geometry.representative_point()
                ks = sorted(set(kel)); cnt = np.stack([ndi.uniform_filter(jumlah_titik(Gk, pt.x.values[kel == k], pt.y.values[kel == k]).astype('float32'), 5) for k in ks])
                tot_ = cnt.sum(axis=0); pr = cnt / np.maximum(tot_, 1e-6); div = -(pr * np.log(np.maximum(pr, 1e-9))).sum(axis=0) / np.log(max(len(ks), 2)); del cnt
            parts = [(0.4, skor(ndi.uniform_filter(simp.astype('float32'), 5) / (sel_m2 / 1e6), [20, 50, 100, 150], [1, 2, 3, 4, 5])), (0.3, skor(div, [0.2, 0.4, 0.6, 0.8], [1, 2, 3, 4, 5]) if div is not None else None),
                     (0.3, skor(sm(pk), [500, 2000, 5000, 10000], [1, 2, 3, 4, 5]))]
            S2, _ = gabung(parts)
            W.tif('permukiman_kota', 'olahan2_indeks_kemudahan_jalan_kaki', kelas5(S2), 'uint8', 0, 'Indeks kemudahan berjalan kaki (walkability) 5 kelas',
                  'Kepadatan simpang (40%), keragaman jenis POI dalam sekitar 500 m (entropi, 30%), dan kepadatan penduduk (30%).', ['osm', 'poi', 'hrsl'], 'Frank, L. D. dkk. 2010. The development of a walkability index. British Journal of Sports Medicine 44: 924-933.', LR, G=Gk, M=Mk)
    if D.wc is not None:
        hijau = np.isin(D.wc, [10, 20, 30, 95]) & M; lab_, n_ = ndi.label(hijau)
        if n_:
            sz = np.bincount(lab_.ravel()) * G.ha; rth = hijau & (sz >= 0.5)[lab_]
            jr = jarak(rth, G); bt = D.wc == 50
            W.tif('permukiman_kota', 'olahan2_jarak_ke_ruang_hijau_m', np.where(bt & M, jr, np.nan), 'float32', -9999, 'Jarak dari area terbangun ke ruang hijau >= 0,5 ha (m)', 'Hanya dihitung untuk sel terbangun WorldCover. Ruang hijau = pohon, semak, rumput, mangrove dengan hamparan >= 0,5 ha.', ['wc'],
                  'WHO Regional Office for Europe. 2016. Urban green spaces and health (rekomendasi akses <= 300 m).', presisi=0)
            lab, kec = label_kecamatan(D)
            if lab is not None and D.pop is not None:
                nk = len(kec); g = kec[['nama', 'geometry']].copy()
                g['ruang_hijau_ha'] = (per_kec(lab, nk, rth) * G.ha).round(2); g['terbangun_ha'] = (per_kec(lab, nk, bt) * G.ha).round(2); g['penduduk'] = per_kec(lab, nk, D.pop).round()
                g['rth_m2_per_kapita'] = (g.ruang_hijau_ha * 1e4 / g.penduduk.clip(lower=1)).round(1)
                g['persen_terbangun'] = (g.terbangun_ha / (g.to_crs(6933).area / 1e4).clip(lower=0.01) * 100).round(2)
                bl = bt & M; lb2, nn = ndi.label(bl)
                if nn:
                    sz2 = np.bincount(lb2.ravel()); sz2[0] = 0; kec_lab = np.zeros(nn + 1, 'int32')
                    np.maximum.at(kec_lab, lb2[bl], lab[bl])
                    g['jumlah_petak_terbangun'] = [int(((kec_lab == i + 1) & (sz2 > 0)).sum()) for i in range(nk)]
                    g['indeks_petak_terbesar'] = [round(float(sz2[kec_lab == i + 1].max() / max(sz2[kec_lab == i + 1].sum(), 1) * 100), 1) if (kec_lab == i + 1).any() else 0 for i in range(nk)]
                    g['pola_kota'] = np.where(g.indeks_petak_terbesar >= 60, 'kompak', np.where(g.indeks_petak_terbesar >= 30, 'campuran', 'menyebar'))
                W.vek('permukiman_kota', 'olahan2_rth_dan_pola_kota_per_kecamatan', {'rth_pola_kota': g}, 'Ruang hijau per kapita dan pola kota (kompak/menyebar) per kecamatan',
                      'RTH per kapita = luas ruang hijau WorldCover / penduduk model. Indeks petak terbesar = luas petak terbangun terbesar / total terbangun (%): >= 60 kompak, 30-60 campuran, < 30 menyebar.', ['wc', 'hrsl', 'osm'],
                      'UU No. 26 Tahun 2007 (RTH 30%); McGarigal, K. 2015. FRAGSTATS Help (Largest Patch Index).', shp=D.shp)
    lst = D.f('suhu_permukaan_lahan_modis.tif')
    if lst:
        with rasterio.open(lst) as s: ds = list(s.descriptions)
        siang = [i + 1 for i, d in enumerate(ds) if d and 'siang' in d]
        arrs = [ke_grid(lst, G, band=b, rs='bil') for b in siang] if siang else []
        arrs = [a for a in arrs if np.isfinite(a[M]).mean() > 0.5]
        if arrs and D.wc is not None:
            ls = np.nanmean(np.stack(arrs), axis=0); ref = np.nanmean(ls[M & np.isin(D.wc, [10, 20, 30, 40])]) if (M & np.isin(D.wc, [10, 20, 30, 40])).any() else np.nanmean(ls[M])
            uhi = (ls - ref).astype('float32')
            W.tif('permukiman_kota', 'olahan2_pulau_panas_kota', [np.digitize(uhi, [0, 1, 2, 3, 4]).astype('float32'), uhi], 'float32', -9999, 'Pulau panas kota: selisih suhu permukaan siang terhadap rata-rata lahan bervegetasi (C)',
                  'Rata-rata LST MODIS siang beberapa tahun (fase 4) dikurangi rata-rata LST sel pohon/semak/rumput/pertanian di wilayah ini. Band 1 kelas: 0 (< 0), 1 (0-1), 2 (1-2), 3 (2-3), 4 (3-4), 5 (>= 4 C).',
                  ['modis', 'wc'], 'Peng, S. dkk. 2012. Surface urban heat island across 419 global big cities. Environmental Science and Technology 46: 696-703.', desc=['kelas', 'selisih_C'], presisi=2, catatan='Resolusi asli MODIS sekitar 1 km.')

TARGET2 = [('sd', 'sekolah dasar', r'elementary|primary_school|sekolah dasar|\bsd\b|madrasah ibtidaiyah'), ('smp', 'SMP', r'middle_school|junior_high|\bsmp\b|madrasah tsanawiyah'),
           ('sma', 'SMA/SMK', r'high_school|secondary_school|vocational|\bsma\b|\bsmk\b|madrasah aliyah'), ('puskesmas_klinik', 'puskesmas dan klinik', r'community_health|clinic|puskesmas|medical_center|health_center'),
           ('rumah_sakit', 'rumah sakit', r'hospital|rumah sakit'), ('bank', 'bank dan ATM', r'\bbank\b|atm|credit_union')]
def produk_akses2(D, W):
    from skimage.graph import MCP_Geometric
    G, M = D.G, D.M
    if D.poi is None or not len(D.poi): D.prod.lewati('Akses per jenis layanan', 'tidak ada POI'); return
    Ga = G.dengan_res(max(G.res, 0.0009)); Ma = f3._kegrid(M.astype('float32'), G, Ga, 'near') > 0.5
    if Ma.sum() < 4: return
    tx = (D.poi.kategori.fillna('') + ' ' + D.poi.kategori_alt.fillna('') + ' ' + D.poi.nama.fillna('')).str.lower()
    sm = np.full(Ga.shape, 4.0, 'float32')
    if D.wc is not None: wc = f3._kegrid(D.wc.astype('float32'), G, Ga, 'near'); sm[wc == 80] = np.nan
    if D.jalan is not None and len(D.jalan):
        for kls, v in sorted(f3.SPEED_MOTOR.items(), key=lambda t: t[1]):
            g = D.jalan[D.jalan.kelas_osm == kls]
            if len(g): sm[rasterkan(g.geometry.values, Ga).astype(bool)] = v
    cost = np.where(np.isfinite(sm), 60.0 / (sm * 1000.0), 1e6)
    pop = jumlah_titik(Ga, *G.xy(*np.nonzero(D.pop > 0)), D.pop[D.pop > 0]) if D.pop is not None else None
    arrs, desc, rows = [], [], []
    for k, nm, pat in TARGET2:
        t = D.poi[tx.str.contains(pat, regex=True)]
        if not len(t): D.prod.lewati(f'Akses {nm}', 'tidak ada titiknya'); continue
        pt = t.geometry.representative_point(); rr, cc = Ga.rc(pt.x.values, pt.y.values); ok = (rr >= 0) & (rr < Ga.H) & (cc >= 0) & (cc < Ga.W)
        if not ok.any(): continue
        mcp = MCP_Geometric(cost, sampling=(Ga.dy, Ga.dx), fully_connected=True); c, _ = mcp.find_costs(list(zip(rr[ok].tolist(), cc[ok].tolist())))
        c = c.astype('float32'); c[c > 5e4] = np.nan; arrs.append(c); desc.append(k)
        if pop is not None:
            tot = pop[Ma].sum()
            for th in [15, 30, 60]: rows.append(dict(layanan=nm, batas_menit=th, penduduk_terjangkau=round(float(pop[Ma & (c <= th)].sum())), persen=round(float(pop[Ma & (c <= th)].sum() / max(tot, 1e-9) * 100), 2)))
    if not arrs: return
    W.tif('akses_layanan', 'olahan2_waktu_tempuh_motor_per_jenis_layanan', arrs, 'float32', -9999, 'Waktu tempuh sepeda motor ke layanan terdekat per jenis (menit)',
          'Biaya jarak kumulatif pada grid (kecepatan jalan per kelas OSM seperti fase 3, di luar jalan 4 km/jam). Jenis layanan dipilih dari kategori dan nama POI Overture: ' + ', '.join(f'band {i + 1} = {d}' for i, d in enumerate(desc)) + '.',
          ['osm', 'poi', 'wc'], 'Weiss, D. J. dkk. 2018. A global map of travel time to cities. Nature 553: 333-336.', desc=desc, G=Ga, M=Ma, presisi=1, catatan='Jenis sekolah dan faskes dari kategori POI bisa tertukar atau tidak lengkap.')
    if rows: W.csv('akses_layanan', 'statistik_penduduk_terjangkau_per_jenis_layanan', pd.DataFrame(rows), 'Persentase penduduk dalam jangkauan 15, 30, 60 menit per jenis layanan', 'Penduduk model di sel dengan waktu tempuh <= batas.', ['osm', 'poi', 'hrsl'])
    if pop is not None:
        for k, nm in [('sd', 'sekolah dasar'), ('puskesmas_klinik', 'puskesmas/klinik')]:
            if k not in desc: continue
            c = arrs[desc.index(k)]; cel = np.where(Ma & (np.nan_to_num(c, nan=999) > 30), pop, 0).astype('float32')
            sc = ndi.uniform_filter(cel, 11) * 121; pr = np.where(cel > 0, kelas5(skor(sc, [50, 200, 500, 1500], [1, 2, 3, 4, 5])), 0).astype('uint8')
            W.tif('perencanaan', f'olahan2_prioritas_lokasi_{k}_baru', pr, 'uint8', 0, f'Prioritas lokasi {nm} baru (indikatif)',
                  f'Sel berpenduduk yang waktu tempuh motornya ke {nm} terdekat > 30 menit, diberi kelas menurut jumlah penduduk tak terlayani dalam jendela sekitar 1 km (< 50 ... > 1.500 jiwa).',
                  ['osm', 'poi', 'hrsl'], 'Pendekatan location-allocation sederhana; Permendikbud No. 1 Tahun 2021 (zonasi sekolah) dan Permenkes No. 43 Tahun 2019 (Puskesmas) sebagai konteks.', LR, G=Ga, M=Ma)
    D.akses2 = dict(zip(desc, arrs)); D.Ga = Ga; D.Ma = Ma

def produk_pesisir_energi2(D, W):
    G, M = D.G, D.M
    if D.pesisir:
        jp = getattr(D, 'jp', None)
        if jp is None: jp = f3.jarak_vektor([D.pantai], D, 0.0)
        z = (jp <= 500) & M
        W.tif('pesisir_energi', 'olahan2_kemiringan_pantai', np.where(z, D.lereng_pct, np.nan), 'float32', -9999, 'Kemiringan lahan pantai (%) dalam 500 m dari garis pantai', 'Lereng DEM di jalur 0-500 m dari garis pantai.', ['cop', 'osm'], presisi=1)
        mg = None; p = D.f('mangrove_gmw_2020.gpkg')
        if p:
            g = f3.baca_gpkg(p)
            if g is not None and len(g): mg = rasterkan(g.geometry.values, G, False).astype(bool)
        if mg is None and D.wc is not None: mg = D.wc == 95
        if mg is not None:
            cocok = (jp <= 2000) & (D.Zf <= 3) & (D.lereng_pct < 3) & M & ~mg
            if D.wc is not None: cocok &= ~np.isin(D.wc, [50, 80])
            dekat = jarak(mg, G) <= 2000
            cm = np.zeros(G.shape, 'uint8'); cm[cocok & dekat] = 1; cm[cocok & ~dekat] = 2
            W.tif('pesisir_energi', 'olahan2_celah_dan_kesesuaian_rehabilitasi_mangrove', cm, 'uint8', 0, 'Lahan pesisir sesuai untuk rehabilitasi mangrove (indikatif)',
                  'Sel bukan mangrove (GMW 2020) dalam 2 km dari pantai, ketinggian <= 3 m, lereng < 3%, bukan terbangun/air. 1 = dekat mangrove yang ada (<= 2 km, celah/tepi), 2 = jauh dari mangrove.', ['gmw', 'cop', 'osm', 'wc'],
                  'Kriteria lokasi rehabilitasi mangrove (Kementerian LHK; Lewis, R. R. 2005. Ecological engineering for successful management and restoration of mangrove forests. Ecological Engineering 24).',
                  [(1, 'Sesuai, dekat mangrove (celah/tepi)', '#1b7837'), (2, 'Sesuai, jauh dari mangrove', '#a6dba0')], 'Belum memperhitungkan pasang surut, salinitas, dan status lahan.')
        jj = jarak(rasterkan(D.jalan.geometry.values, G).astype(bool), G) if D.jalan is not None and len(D.jalan) else np.full(G.shape, 1e4, 'float32')
        wp = np.zeros(G.shape, 'uint8'); z2 = (jp <= 300) & M
        if D.wc is not None: z2 &= ~np.isin(D.wc, [50, 95])
        s_ = np.where(D.lereng_pct < 8, 2, 0) + np.where(jj <= 1000, 2, np.where(jj <= 3000, 1, 0)) + np.where(D.Zf <= 10, 1, 0)
        wp[z2] = np.select([s_[z2] >= 5, s_[z2] >= 3], [1, 2], 3)
        W.tif('pesisir_energi', 'olahan2_potensi_wisata_pantai', wp, 'uint8', 0, 'Potensi wisata pantai (indikatif)', 'Jalur 0-300 m dari pantai, bukan mangrove/terbangun. Skor: landai < 8% (+2), dekat jalan <= 1 km (+2) atau <= 3 km (+1), dataran rendah <= 10 m (+1). Kelas 1 tinggi (>= 5), 2 sedang (3-4), 3 rendah.',
              ['cop', 'osm', 'wc'], 'Yulianda, F. 2007. Ekowisata bahari sebagai alternatif pemanfaatan sumberdaya pesisir berbasis konservasi (indeks kesesuaian wisata pantai), disederhanakan.',
              [(1, 'Tinggi', '#08519c'), (2, 'Sedang', '#6baed6'), (3, 'Rendah', '#deebf7')], 'Tanpa data pasir, ombak, kecerahan air, dan keamanan pantai.')
    h = getattr(D, 'h', None)
    if h is not None and D.ch is not None:
        sg = f3.garis_sungai(D, h)
        if sg is not None and len(sg):
            et = 1000 + 20 * (26.3 - 0.6 * np.nanmean(D.Zf[M]) / 100); lim = max(0.0, float(np.nanmean(D.ch[M])) - et) / 1000
            a0, a1 = [], []
            for geom in sg.geometry.values:
                c = shapely.get_coordinates(geom); r0, c0 = G.rc(c[:1, 0], c[:1, 1]); r1, c1 = G.rc(c[-1:, 0], c[-1:, 1])
                a0.append(float(h.zc[np.clip(r0[0], 0, G.H - 1), np.clip(c0[0], 0, G.W - 1)])); a1.append(float(h.zc[np.clip(r1[0], 0, G.H - 1), np.clip(c1[0], 0, G.W - 1)]))
            sg['head_m'] = np.round(np.abs(np.array(a0) - np.array(a1)), 1)
            sg['debit_rata_m3_s'] = (sg.luas_hulu_km2 * 1e6 * lim / 31536000).round(3)
            sg['daya_kw'] = (9.81 * sg.debit_rata_m3_s * 0.3 * sg.head_m * 0.7).round(1)
            sg = sg[(sg.daya_kw >= 5) & (sg.head_m >= 5)]
            if len(sg):
                sg['kelas'] = pd.cut(sg.daya_kw, [0, 100, 1000, 1e9], labels=['pikohidro/mikrohidro kecil (5-100 kW)', 'mikrohidro (100-1.000 kW)', 'minihidro (> 1 MW)']).astype(str)
                W.vek('pesisir_energi', 'olahan2_potensi_mikrohidro', {'potensi_mikrohidro': sg}, 'Potensi pembangkit listrik mikrohidro per ruas sungai (indikatif)',
                      f'P = 9,81 x Q x H x 0,7 (efisiensi). Q andalan = 30% debit rata-rata; debit rata-rata = luas hulu x limpasan tahunan pendekatan ({lim * 1000:.0f} mm, hujan dikurangi penguapan). H = beda tinggi ujung ruas. Hanya ruas >= 5 kW dan H >= 5 m.',
                      ['cop', 'chirps'], 'Penche, C. 1998. Layman\'s Guidebook on How to Develop a Small Hydro Site. ESHA; Pedoman Teknis Standardisasi Peralatan dan Komponen PLTMH, Ditjen EBTKE.',
                      'Perkiraan awal; perlu pengukuran debit dan survei lokasi.', shp=D.shp)
    pv = D.f('surya_pvout.tif')
    if pv:
        pvo = ke_grid(pv, G, rs='bil')
        if D.bld_luas is not None:
            f = max(1, int(round(100 / D.res_m))); Gk = G.turun(f) if f > 1 else G
            lu = f3.blok(D.bld_luas.astype('float32'), f)[:Gk.H, :Gk.W] if f > 1 else D.bld_luas
            pvk = f3.blok(np.nan_to_num(pvo), f)[:Gk.H, :Gk.W] / (f * f) if f > 1 else pvo
            Mk = (f3.blok(M.astype('float32'), f, 'max')[:Gk.H, :Gk.W] > 0) if f > 1 else M
            atap = lu * 0.5 * 0.2 * pvk / 1000 * 365 / 365
            W.tif('pesisir_energi', 'olahan2_potensi_plts_atap_mwh_per_tahun', atap * 365 / 1000 * 1000 / 1000, 'float32', -9999, 'Potensi listrik PLTS atap (MWh per tahun) per sel sekitar 100 m',
                  'Luas atap = 50% luas tapak bangunan; kapasitas 0,2 kWp per m2 atap; produksi = kapasitas x PVOUT Global Solar Atlas (kWh/kWp/hari) x 365.', ['osm', 'gsa'], 'Global Solar Atlas 2.0; IESR. 2019. Laporan potensi PLTS atap di Indonesia.', G=Gk, M=Mk, presisi=2)
        if D.wc is not None:
            ok = M & np.isin(D.wc, [20, 30, 60]) & (D.lereng_pct < 5)
            for kode in ('banjir', 'longsor'):
                if kode in getattr(D, 'H', {}): ok &= D.H[kode][1] < 4
            kp = np.where(ok, np.digitize(np.nan_to_num(pvo), [3.6, 3.9, 4.2]) + 1, 0).astype('uint8')
            W.tif('pesisir_energi', 'olahan2_kesesuaian_plts_lahan', kp, 'uint8', 0, 'Kesesuaian lokasi PLTS terpasang di lahan (indikatif)',
                  'Hanya semak, padang rumput, lahan terbuka (WorldCover), lereng < 5%, bukan bahaya banjir/longsor tinggi. Kelas dari PVOUT (kWh/kWp/hari): 1 < 3,6; 2 3,6-3,9; 3 3,9-4,2; 4 >= 4,2.', ['gsa', 'wc', 'cop'], 'Global Solar Atlas 2.0.',
                  [(1, 'Rendah', '#fff7bc'), (2, 'Sedang', '#fec44f'), (3, 'Tinggi', '#ec7014'), (4, 'Sangat tinggi', '#993404')])
    an = sorted(glob.glob(P(D.tmp, 'angin_*.tif')))
    if an:
        ws = ke_grid(an[0], G, rs='bil')
        if np.isfinite(ws[M]).any() and D.wc is not None:
            ok = M & ~np.isin(D.wc, [50, 80, 10, 95]) & (D.lereng_pct < 15)
            ka = np.where(ok, np.digitize(np.nan_to_num(ws), [4, 5, 6, 7]) + 1, 0).astype('uint8')
            W.tif('pesisir_energi', 'olahan2_kesesuaian_pltb_angin', ka, 'uint8', 0, 'Kesesuaian lokasi PLTB (angin) indikatif', f'Data angin Global Wind Atlas ({os.path.basename(an[0])}); lahan bukan hutan, mangrove, terbangun, air, dan lereng < 15%. Kelas kecepatan: < 4, 4-5, 5-6, 6-7, >= 7 m/s.',
                  ['gwa', 'wc', 'cop'], 'Global Wind Atlas 3.0.', [(1, '< 4 m/s', '#f7fbff'), (2, '4-5 m/s', '#c6dbef'), (3, '5-6 m/s', '#6baed6'), (4, '6-7 m/s', '#2171b5'), (5, '>= 7 m/s', '#08306b')])
    if D.wc is not None:
        lab, kec = label_kecamatan(D)
        if lab is not None:
            nk = len(kec); g = kec[['nama', 'geometry']].copy(); g['pertanian_ha'] = (per_kec(lab, nk, D.wc == 40) * G.ha).round(1)
            g['residu_ton_per_tahun'] = (g.pertanian_ha * 5.0 * 1.5 * 0.5).round(0); g['energi_mwh_per_tahun'] = (g.residu_ton_per_tahun * 15.0 / 3.6 * 0.25).round(0)
            W.vek('pesisir_energi', 'olahan2_potensi_biomassa_residu_pertanian', {'potensi_biomassa': g}, 'Potensi energi listrik dari residu pertanian per kecamatan (indikatif)',
                  'Residu = luas pertanian x 5 t/ha hasil x rasio residu 1,5 x 50% bisa diambil; energi = residu x 15 GJ/t / 3,6 x efisiensi 25%.', ['wc', 'osm'], 'Koopmans, A. dan Koppejan, J. 1997. Agricultural and forest residues: generation, utilization and availability. FAO RWEDP.', 'Perkiraan kasar.', shp=D.shp)

def produk_perencanaan(D, W):
    G, M = D.G, D.M
    sl = D.lereng_pct; s1 = np.select([sl < 8, sl < 15, sl < 25, sl < 45], [20, 40, 60, 80], 100)
    K = None; soil = D.tanah
    if all(k in soil for k in ['pasir', 'debu', 'liat']):
        K = soil['debu'] / np.maximum(soil['pasir'] + soil['debu'] + soil['liat'], 1)
    s2 = np.select([K < 0.2, K < 0.3, K < 0.4, K < 0.5], [15, 30, 45, 60], 75) if K is not None else np.full(G.shape, 45, 'float32')
    ih = (D.ch / 180) if D.ch is not None else None
    s3 = np.select([ih < 13.6, ih < 20.7, ih < 27.7, ih < 34.8], [10, 20, 30, 40], 50) if ih is not None else np.full(G.shape, 30, 'float32')
    tot = (s1 + s2 + s3).astype('float32')
    fk = np.select([(tot >= 175) | (sl > 40) | (D.Zf >= 2000), tot >= 125], [1, 2], 3).astype('uint8')
    fk[(fk == 3) & (sl < 8)] = 4
    if D.wc is not None: fk[D.wc == 80] = 0
    fk[~M] = 0
    W.tif('perencanaan', 'olahan2_fungsi_kawasan_skoring_sk_mentan', [fk, tot], 'float32', -9999, 'Fungsi kawasan berdasarkan skoring SK Mentan 837/1980',
          'Skor = lereng (8, 15, 25, 45%: 20-100) + jenis tanah menurut kepekaan erosi (proksi fraksi debu SoilGrids: 15-75) + intensitas hujan (hujan tahunan/180 hari hujan: 10-50). >= 175, lereng > 40% atau >= 2.000 m dpl = lindung; 125-174 = penyangga; < 125 = budidaya tanaman tahunan; budidaya dengan lereng < 8% = budidaya tanaman semusim dan permukiman.',
          ['cop', 'soil', 'chirps'], 'SK Menteri Pertanian No. 837/Kpts/Um/11/1980 dan No. 683/Kpts/Um/8/1981 tentang Kriteria dan Tata Cara Penetapan Hutan Lindung dan Hutan Produksi.',
          [(1, 'Kawasan lindung', '#006d2c'), (2, 'Kawasan penyangga', '#74c476'), (3, 'Budidaya tanaman tahunan', '#fdae6b'), (4, 'Budidaya tanaman semusim dan permukiman', '#fee6ce')], desc=['fungsi', 'skor'], presisi=0,
          catatan='Jenis tanah diproksikan dari tekstur SoilGrids (tidak ada peta jenis tanah nasional berlisensi terbuka); hari hujan dianggap 180 hari/tahun. Bukan penetapan kawasan hutan resmi.')
    jj = jarak(rasterkan(D.jalan.geometry.values, G).astype(bool), G) if D.jalan is not None and len(D.jalan) else np.full(G.shape, 1e4, 'float32')
    jp_ = jarak(D.bld_n > 0, G) if D.bld_n is not None else np.full(G.shape, 1e4, 'float32')
    air = np.zeros(G.shape, bool)
    if D.air is not None and len(D.air): air |= rasterkan(D.air.geometry.values, G).astype(bool)
    ja = jarak(air, G); H = getattr(D, 'H', {})
    bb = H['banjir'][1] if 'banjir' in H else np.zeros(G.shape, 'uint8'); bl = H['longsor'][1] if 'longsor' in H else np.zeros(G.shape, 'uint8')
    tak = (np.isin(D.wc, [80, 95, 10]) if D.wc is not None else np.zeros(G.shape, bool)) | (fk == 1)
    def kelas(f, nama, metode, ruj, kode):
        k = np.maximum.reduce(f).astype('uint8'); k[tak | ~M] = 0
        W.tif('perencanaan', f'olahan2_kesesuaian_{kode}', k, 'uint8', 0, f'Kesesuaian lokasi {nama} (indikatif)', metode, ['cop', 'osm', 'wc', 'soil', 'chirps'], ruj, L4,
              'Indikatif. Tata ruang, status lahan, dan kajian lingkungan (AMDAL) belum diperhitungkan. Hutan, mangrove, air, dan kawasan lindung skoring tidak dinilai.')
    kelas([kelas_faktor(sl, R([(0, 8)], [(8, 15)], [(15, 25)])), np.select([jj <= 1000, jj <= 3000, jj <= 5000], [1, 2, 3], 4).astype('uint8'), np.where(bb >= 4, 4, np.where(bb == 3, 3, 1)).astype('uint8'),
           np.where(bl >= 4, 4, 1).astype('uint8'), np.where(jp_ < 100, 3, 1).astype('uint8')],
          'permukiman baru', 'Faktor pembatas: lereng (S1 < 8%, S2 < 15%, S3 < 25%), jarak ke jalan (S1 <= 1 km), bahaya banjir (tinggi = N, sedang = S3), bahaya longsor tinggi = N.', 'Permen PU No. 41/PRT/M/2007 tentang Pedoman Kriteria Teknis Kawasan Budi Daya.', 'permukiman_baru')
    kelas([kelas_faktor(sl, R([(0, 3)], [(3, 8)], [(8, 15)])), np.select([jj <= 500, jj <= 2000, jj <= 5000], [1, 2, 3], 4).astype('uint8'), np.select([jp_ >= 2000, jp_ >= 1000, jp_ >= 500], [1, 2, 3], 4).astype('uint8'),
           np.where(bb >= 4, 4, 1).astype('uint8'), np.select([ja >= 500, ja >= 200], [1, 2], 3).astype('uint8')],
          'kawasan industri', 'Faktor pembatas: lereng (S1 < 3%, S2 < 8%, S3 < 15%), jarak ke jalan (S1 <= 0,5 km, S2 <= 2, S3 <= 5 km), jarak dari permukiman (S1 >= 2 km, S2 >= 1, S3 >= 0,5 km), bahaya banjir tinggi = N, jarak ke sungai (S1 >= 500 m).',
          'Permenperin No. 40/M-IND/PER/6/2016 tentang Pedoman Teknis Pembangunan Kawasan Industri (lereng 0-15%, jarak dari permukiman minimal 2 km, dekat jalan arteri).', 'kawasan_industri')
    liat = soil.get('liat')
    kelas([kelas_faktor(sl, R([(0, 8)], [(8, 15)], [(15, 20)])), np.select([jp_ >= 1000, jp_ >= 500], [1, 3], 4).astype('uint8'), np.select([ja >= 300, ja >= 150], [1, 3], 4).astype('uint8'),
           np.where(bb >= 3, 4, 1).astype('uint8'), (kelas_faktor(liat, R([(30, 100)], [(20, 30)], [(10, 20)])) if liat is not None else np.ones(G.shape, 'uint8')), np.select([jj <= 3000, jj <= 10000], [1, 2], 3).astype('uint8')],
          'TPA (tempat pemrosesan akhir sampah)', 'Faktor pembatas: lereng (S1 < 8%, N > 20%), jarak dari permukiman (S1 >= 1 km, N < 500 m), jarak dari sungai/badan air (N < 150 m), bebas banjir (bahaya sedang ke atas = N), kadar liat tanah (S1 >= 30%, kedap), jarak ke jalan (S1 <= 3 km).',
          'SNI 03-3241-1994 tentang Tata Cara Pemilihan Lokasi Tempat Pembuangan Akhir Sampah.', 'tpa')
    nat = skor_wc(D.wc, {10: 5, 95: 5, 80: 4, 90: 4, 20: 3, 30: 4, 40: 2, 60: 2, 50: 1}) if D.wc is not None else np.full(G.shape, 3.0, 'float32')
    sw = nat * 0.4 + skor(jj, [500, 2000, 5000, 10000], [5, 4, 3, 2, 1]) * 0.3 + skor(D.lereng_pct, [3, 8, 25, 45], [3, 4, 5, 4, 2]) * 0.3
    kw = np.where(M, np.select([sw >= 4, sw >= 3.3, sw >= 2.6], [1, 2, 3], 4), 0).astype('uint8')
    W.tif('perencanaan', 'olahan2_kesesuaian_wisata_alam', kw, 'uint8', 0, 'Kesesuaian kawasan wisata alam (indikatif)', 'Skor kealamian tutupan lahan (40%), akses jalan (30%), variasi relief (30%). Kelas S1 >= 4, S2 >= 3,3, S3 >= 2,6, lainnya N.',
          ['wc', 'osm', 'cop'], 'Pendekatan analisis daya tarik wisata alam (misal Yulianda 2007), disederhanakan.', L4)

def produk_skoring(D, W):
    G, M = D.G, D.M; lab, kec = label_kecamatan(D)
    if lab is None or len(kec) < 2: D.prod.lewati('Skoring kecamatan', 'kurang dari 2 kecamatan'); return
    nk = len(kec); g = kec[['nama', 'geometry']].copy(); luas = (g.to_crs(6933).area / 1e6).clip(lower=0.01).values
    pop = per_kec(lab, nk, D.pop) if D.pop is not None else np.zeros(nk)
    ind = pd.DataFrame(index=range(nk))
    ind['kepadatan_penduduk'] = pop / luas
    if D.jalan is not None and len(D.jalan): ind['kepadatan_jalan'] = per_kec(lab, nk, f3.panjang_per_sel(G, D.jalan.geometry.values)) / luas
    if D.bld_n is not None: ind['kepadatan_bangunan'] = per_kec(lab, nk, D.bld_n) / luas
    if D.poi is not None and len(D.poi):
        pt = D.poi.geometry.representative_point(); ind['kepadatan_poi'] = per_kec(lab, nk, jumlah_titik(G, pt.x.values, pt.y.values)) / luas
    wt = baca(D, 'olahan_waktu_tempuh_motor_menit.tif', desc='faskes')
    if wt is not None and D.pop is not None: ind['akses_faskes_15mnt'] = per_kec(lab, nk, np.where(np.nan_to_num(wt, nan=999) <= 15, D.pop, 0)) / np.maximum(pop, 1)
    ws = baca(D, 'olahan_waktu_tempuh_motor_menit.tif', desc='sekolah')
    if ws is not None and D.pop is not None: ind['akses_sekolah_15mnt'] = per_kec(lab, nk, np.where(np.nan_to_num(ws, nan=999) <= 15, D.pop, 0)) / np.maximum(pop, 1)
    if D.wc is not None: ind['persen_terbangun'] = per_kec(lab, nk, D.wc == 50) / np.maximum(per_kec(lab, nk, M), 1)
    z = (ind - ind.min()) / (ind.max() - ind.min()).replace(0, 1)
    g['indeks_pembangunan'] = (z.mean(axis=1) * 100).round(1).values
    g['kelas_pembangunan'] = pd.cut(g.indeks_pembangunan, [-1, 20, 40, 60, 80, 101], labels=['sangat rendah', 'rendah', 'sedang', 'tinggi', 'sangat tinggi']).astype(str)
    g['peringkat_pembangunan'] = g.indeks_pembangunan.rank(ascending=False, method='min').astype(int)
    for c in ind.columns: g[c] = ind[c].round(4).values
    k = min(4, nk - 1)
    if k >= 2:
        from scipy.cluster.vq import kmeans2
        X = z.fillna(0).values.astype('float64'); np.random.seed(0)
        _, lb = kmeans2(X, k, minit='++', seed=0)
        urut = pd.Series(g.indeks_pembangunan.values).groupby(lb).mean().sort_values().index.tolist()
        nama_t = ['perdesaan/alami', 'transisi', 'pinggiran kota', 'pusat kota'][-k:] if k < 4 else ['perdesaan/alami', 'transisi', 'pinggiran kota', 'pusat kota']
        g['tipologi'] = [nama_t[urut.index(v)] for v in lb]
    W.vek('statistik_skoring', 'olahan2_indeks_pembangunan_dan_tipologi_kecamatan', {'indeks_kecamatan': g}, 'Indeks pembangunan wilayah sederhana, peringkat, dan tipologi kecamatan',
          'Indikator dinormalisasi min-maks antarkecamatan (kepadatan penduduk, jalan, bangunan, POI, akses faskes dan sekolah 15 menit, persen terbangun) lalu dirata-rata (0-100). Tipologi = klaster k-means (maks. 4) atas indikator yang sama, diberi nama menurut rata-rata indeksnya.',
          ['hrsl', 'osm', 'poi', 'wc'], 'Pendekatan indeks komposit (OECD/JRC. 2008. Handbook on Constructing Composite Indicators) dan klasterisasi k-means (MacQueen 1967).',
          'Relatif antarkecamatan dalam satu kab/kota; bukan Indeks Pembangunan Manusia/IPD resmi.', shp=D.shp)
    rows = []
    for tema, kol in [('pembangunan', 'indeks_pembangunan')] + [(c, c) for c in ind.columns]:
        for i in range(nk): rows.append(dict(tema=tema, kecamatan=g.nama.iloc[i], nilai=round(float(g[kol].iloc[i]), 4), peringkat=int(g[kol].rank(ascending=False, method='min').iloc[i])))
    if getattr(D, 'H', None):
        for kode, (nama, kb, kr) in D.H.items():
            v = per_kec(lab, nk, np.where(kb > 0, kr, 0)) / np.maximum(per_kec(lab, nk, kb > 0), 1)
            rr = pd.Series(v).rank(ascending=False, method='min')
            for i in range(nk): rows.append(dict(tema=f'risiko {nama.lower()}', kecamatan=g.nama.iloc[i], nilai=round(float(v[i]), 3), peringkat=int(rr.iloc[i])))
    W.csv('statistik_skoring', 'peringkat_kecamatan_per_tema', pd.DataFrame(rows), 'Peringkat kecamatan per tema (indikator pembangunan dan risiko bencana)', 'Peringkat 1 = nilai tertinggi.', ['hrsl', 'osm', 'poi', 'wc'])

# ---------------- alur ----------------
PERBAIKAN3B = 2           # naikkan untuk mengulang wilayah di ULANG3B
ULANG3B = {'Kepulauan Seribu', 'Sabu Raijua', 'Maluku Barat Daya', 'Kepulauan Tanimbar', 'Tolikara'}   # kolom sumber tidak lengkap pada putaran 30 Des
def selesai3b(dst, nama=''):
    f = P(dst, 'SELESAI_FASE3B.txt')
    if not os.path.exists(f): return False
    isi = open(f, encoding='utf-8').read().splitlines()
    if nama.split(',')[0].strip() in ULANG3B and f'perbaikan: {PERBAIKAN3B}' not in isi: return False
    for l in isi:
        if l.startswith('tahap: '): return set(VERSI3B) <= set(l[7:].strip())
    return False
def olah3b_wilayah(poly, slug_, rel, nama, shp=False):
    dst = P(CFG['OUT'], rel)
    if selesai3b(dst, nama): log('lewati fase 3B (sudah)', nama); return
    t0 = time.time(); log('fase 3B mulai', nama)
    tmp = P(CFG['WORK'], 'f3bin', slug_); od = P(CFG['WORK'], 'f3bout', slug_); shutil.rmtree(od, ignore_errors=True)
    n = siapkan_masukan3b(rel, slug_, tmp); log('  masukan', n, 'zip')
    poly = shapely.make_valid(poly)
    lama = f3.MAX_SEL; f3.MAX_SEL = int(os.environ.get('F3B_MAX_SEL', '8000000'))      # batas sel grid fase 3B (memori runner GitHub)
    try:
        D = f3.Dasar(tmp, poly, slug_)
        # lengkapi kolom yang kadang tidak ada di data sumber (pulau kecil, OSM jarang)
        for atr, kols in (('poi', ('nama', 'kelompok', 'kategori', 'kategori_alt')), ('jalan', ('kelas_osm', 'nama')),
                          ('air', ('nama', 'kelas_osm', 'jenis')), ('infra', ('nama', 'tipe', 'kelas')), ('alam', ('nama', 'kelas')), ('kec', ('nama',))):
            g_ = getattr(D, atr, None)
            if g_ is None: continue
            for k in kols:
                if k not in g_.columns: g_[k] = None
            if atr == 'kec': g_['nama'] = [n if isinstance(n, str) and n.strip() else f'Kecamatan {i + 1}' for i, n in enumerate(g_['nama'])]
    finally: f3.MAX_SEL = lama
    D.nama = nama; D.shp = shp; D.kelas = []; D.prod = prod = f3.Produk()
    W = f3.Penulis(od, D.G, D.M, prod)
    log(f'  grid {D.G.H}x{D.G.W} sel, resolusi {D.res_m} m, pesisir={D.pesisir}')
    ks = {}
    for nm, fn in [('risiko', lambda: produk_risiko(D, W)), ('evakuasi', lambda: produk_evakuasi(D, W)), ('kesesuaian', lambda: ks.update(produk_kesesuaian(D, W) or {})),
                   ('ternak dan perikanan', lambda: produk_ternak_ikan(D, W)), ('lahan lanjutan', lambda: produk_lahan_lanjut(D, W, ks)),
                   ('iklim lanjutan', lambda: produk_iklim2(D, W)), ('hidrologi DEM', lambda: setattr(D, 'h', f3.hidrologi(D))),
                   ('morfometri', lambda: produk_morfometri(D, getattr(D, 'h', None), W)), ('hidrologi lanjutan', lambda: produk_hidrologi2(D, getattr(D, 'h', None), W)),
                   ('hutan lanjutan', lambda: produk_hutan2(D, W)), ('penduduk lanjutan', lambda: produk_penduduk2(D, W)),
                   ('perubahan lahan', lambda: produk_perubahan_lahan(D, W)), ('jasa ekosistem', lambda: produk_jasa_ekosistem(D, W)), ('permukiman dan kota', lambda: produk_kota(D, W)),
                   ('akses per layanan', lambda: produk_akses2(D, W)), ('pesisir dan energi', lambda: produk_pesisir_energi2(D, W)), ('perencanaan', lambda: produk_perencanaan(D, W)),
                   ('skoring kecamatan', lambda: produk_skoring(D, W))]:
        t1 = time.time()
        try: fn()
        except Exception as e: prod.lewati(nm, 'galat: ' + repr(e)[:150]); log('  GALAT', nm, repr(e)[:200]); traceback.print_exc()
        log(f'  {nm} {time.time() - t1:.0f} dtk'); gc.collect()
    z = f3.kemas3(od, dst, nama, f'rupabumi_{slug_}', prod, grup_daftar=GRUP3B, kepala='DATA TEROLAH LANJUTAN (FASE 3B)', label=LABEL3B, sisip='olahan2_')
    open(P(dst, 'SELESAI_FASE3B.txt'), 'w').write(f'{datetime.datetime.now().isoformat()}\n' + '\n'.join(z) + '\n' + '\n'.join(f'dilewati: {t} - {a}' for t, a in prod.dilewati) + f'\ntahap: {VERSI3B}\nperbaikan: {PERBAIKAN3B}\n')
    shutil.rmtree(tmp, ignore_errors=True); shutil.rmtree(od, ignore_errors=True); del D; gc.collect()
    log(f'fase 3B selesai {nama}: {len(z)} zip, {sum(1 for p in prod.daftar if not p["file"].endswith(".csv"))} peta, {time.time() - t0:.0f} dtk')
def jalankan_fase3b(provinsi='semua', kabkota=None):
    f3.siapkan_fase3(); B = P(CFG['CACHE'], 'batas_dasar.gpkg')
    prov = gpd.read_file(B, layer='provinsi').sort_values('kode_prov'); kab = gpd.read_file(B, layer='kabkota')
    if provinsi != 'semua': prov = prov[prov.kode_prov.isin([str(x) for x in provinsi])]
    gagal = []
    for _, p in prov.iterrows():
        ks = kab[kab.kode_prov == p.kode_prov]
        if kabkota: ks = ks[ks.slug.isin(kabkota)]
        for _, k in ks.iterrows():
            rel = P('paket', 'kabkota', p.slug, k.slug); d = P(CFG['OUT'], rel)
            if selesai3b(d, f'{k.nama}, {p.nama}') or not os.path.exists(P(d, 'SELESAI_FASE3.txt')): continue
            if not getattr(siapkan_prov_hrsl, 'sudah', None) == p.slug:
                try: siapkan_prov_hrsl(p.slug)
                except Exception as e: log('  HRSL provinsi gagal:', repr(e)[:120])
                siapkan_prov_hrsl.sudah = p.slug
            try: olah3b_wilayah(k.geometry, k.slug, rel, f'{k.nama}, {p.nama}', shp=p.kode_prov in CFG['SHP_PROV'])
            except Exception as e: log('GAGAL fase 3B', k.nama, repr(e)[:300]); gagal.append(k.nama); traceback.print_exc()
    log('FASE 3B SELESAI. Gagal:', gagal if gagal else 'tidak ada'); return gagal
