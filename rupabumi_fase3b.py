# RUPABUMI FASE 3B: peta olahan lanjutan per kab/kota, hanya dari data yang sudah ada (fase 1, 2, 3, dan 4 bila ada).
# Tahap A: risiko dan keterpaparan per jenis bencana, kerentanan, zona aman dan titik kumpul, kesesuaian 26 komoditas
#          dan ternak/perikanan, ringkasan komoditas, prioritas rehabilitasi, lahan cadangan, konflik penggunaan lahan.
# Semua hasil berlabel "hasil olahan Rupabumi" (indikatif, bukan data resmi). Metode, bobot, dan rujukan ditulis di BACA_SAYA.
# Tidak menulis nama atau email siapa pun ke file.
import os, re, gc, glob, json, math, time, shutil, zipfile, datetime, subprocess, traceback, warnings
import numpy as np, pandas as pd, geopandas as gpd, shapely, pyogrio, rasterio
from scipy import ndimage as ndi
import rupabumi_dataset as r
import rupabumi_fase3 as f3
from rupabumi_fase3 import skor, kelas5, gabung, teks_bobot, skor_wc, jarak, rasterkan, jumlah_titik, ke_grid, kelas_faktor
warnings.filterwarnings('ignore')
P = os.path.join; CFG = r.CFG; log = r.log
VERSI3B = 'A'           # tahap yang sudah ada di kode; wilayah diulang bila penandanya belum memuat semua tahap ini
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
def pop_grid(D, pat):
    p = D.f(pat)
    if not p: return None
    with rasterio.open(p) as q: a = q.read(1).astype('float32'); nd = q.nodata; t = q.transform
    ok = np.isfinite(a) & (a > 0) & ((a != nd) if nd is not None else True); rr, cc = np.nonzero(ok)
    out = jumlah_titik(D.G, t.c + t.a * (cc + 0.5), t.f + t.e * (rr + 0.5), a[ok]).astype('float32'); out[~D.M] = 0; return out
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

# ---------------- alur ----------------
def selesai3b(dst):
    f = P(dst, 'SELESAI_FASE3B.txt')
    if not os.path.exists(f): return False
    for l in open(f, encoding='utf-8'):
        if l.startswith('tahap: '): return set(VERSI3B) <= set(l[7:].strip())
    return False
def olah3b_wilayah(poly, slug_, rel, nama, shp=False):
    dst = P(CFG['OUT'], rel)
    if selesai3b(dst): log('lewati fase 3B (sudah)', nama); return
    t0 = time.time(); log('fase 3B mulai', nama)
    tmp = P(CFG['WORK'], 'f3bin', slug_); od = P(CFG['WORK'], 'f3bout', slug_); shutil.rmtree(od, ignore_errors=True)
    n = siapkan_masukan3b(rel, slug_, tmp); log('  masukan', n, 'zip')
    poly = shapely.make_valid(poly)
    D = f3.Dasar(tmp, poly, slug_); D.nama = nama; D.shp = shp; D.kelas = []; D.prod = prod = f3.Produk()
    W = f3.Penulis(od, D.G, D.M, prod)
    log(f'  grid {D.G.H}x{D.G.W} sel, resolusi {D.res_m} m, pesisir={D.pesisir}')
    ks = {}
    for nm, fn in [('risiko', lambda: produk_risiko(D, W)), ('evakuasi', lambda: produk_evakuasi(D, W)), ('kesesuaian', lambda: ks.update(produk_kesesuaian(D, W) or {})),
                   ('ternak dan perikanan', lambda: produk_ternak_ikan(D, W)), ('lahan lanjutan', lambda: produk_lahan_lanjut(D, W, ks))]:
        t1 = time.time()
        try: fn()
        except Exception as e: prod.lewati(nm, 'galat: ' + repr(e)[:150]); log('  GALAT', nm, repr(e)[:200]); traceback.print_exc()
        log(f'  {nm} {time.time() - t1:.0f} dtk'); gc.collect()
    z = f3.kemas3(od, dst, nama, f'rupabumi_{slug_}', prod, grup_daftar=GRUP3B, kepala='DATA TEROLAH LANJUTAN (FASE 3B)', label=LABEL3B, sisip='olahan2_')
    open(P(dst, 'SELESAI_FASE3B.txt'), 'w').write(f'{datetime.datetime.now().isoformat()}\n' + '\n'.join(z) + '\n' + '\n'.join(f'dilewati: {t} - {a}' for t, a in prod.dilewati) + f'\ntahap: {VERSI3B}\n')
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
            if selesai3b(d) or not os.path.exists(P(d, 'SELESAI_FASE3.txt')): continue
            try: olah3b_wilayah(k.geometry, k.slug, rel, f'{k.nama}, {p.nama}', shp=p.kode_prov in CFG['SHP_PROV'])
            except Exception as e: log('GAGAL fase 3B', k.nama, repr(e)[:300]); gagal.append(k.nama); traceback.print_exc()
    log('FASE 3B SELESAI. Gagal:', gagal if gagal else 'tidak ada'); return gagal
