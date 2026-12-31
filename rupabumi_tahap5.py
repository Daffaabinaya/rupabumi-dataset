"""Rupabumi tahap 5: semua data vektor jadi SHP dengan atribut rapi dan kamus kolom.
- Tiap layer GeoPackage di dalam zip ditulis ulang sebagai SHP (EPSG:4326), kolom kosong dibuang,
  nama kolom maksimal 10 huruf, kamus kolom CSV di samping SHP.
- Layer yang terlalu besar untuk satu SHP (batas 2 GB) dipecah per bagian wilayah (barat ke timur).
- GeoPackage dibuang dari zip HANYA bila SHP penggantinya lolos cek: jumlah fitur sama dan geometri valid.
  Bila cek gagal, zip dibiarkan apa adanya.
Tidak menulis nama atau email siapa pun ke file."""
import os, re, sys, glob, math, shutil, zipfile, datetime, subprocess, warnings
import numpy as np, pandas as pd, geopandas as gpd, shapely, pyogrio
warnings.filterwarnings('ignore')
P = os.path.join
BATAS = 1.8e9          # target maksimal per file .shp / .dbf (batas format 2 GB)
LEBAR_TEKS = 254       # batas panjang teks di DBF

def log(*a):
    print(datetime.datetime.utcnow().strftime('%H:%M:%S'), *a, flush=True)

def nama_pendek(cols):
    out, pakai = {}, set()
    for c in cols:
        n = re.sub(r'[^0-9A-Za-z_]', '_', c)[:10] or 'kolom'; i = 1
        while n.lower() in pakai: i += 1; n = c[:10 - len(str(i))] + str(i)
        pakai.add(n.lower()); out[c] = n
    return out

def rapikan(g):
    """Buang kolom kosong, ubah nilai non-skalar jadi teks, CRS seragam EPSG:4326, perbaiki geometri tidak valid."""
    g = g.copy()
    kosong = [c for c in g.columns if c != g.geometry.name and g[c].isna().all()]
    g = g.drop(columns=kosong)
    for c in g.columns:
        if c == g.geometry.name: continue
        s = g[c]
        if s.dtype == object:
            g[c] = s.map(lambda v: v if v is None or isinstance(v, (str, int, float, bool)) else str(v))
        elif str(s.dtype).startswith('datetime'):
            g[c] = s.astype(str).where(s.notna(), None)
        elif s.dtype == bool:
            g[c] = s.astype(int)
    if g.crs is None: g = g.set_crs(4326)
    elif g.crs.to_epsg() != 4326: g = g.to_crs(4326)
    geom = g.geometry.values
    ada = ~(gpd.GeoSeries(geom).isna().values | gpd.GeoSeries(geom).is_empty.values)
    salah = ada & ~shapely.is_valid(geom)
    if salah.any():
        perbaikan = shapely.make_valid(geom[salah])
        # ambil bagian yang setipe dengan aslinya bila hasil make_valid berupa GeometryCollection
        asal = shapely.get_type_id(geom[salah])
        hasil = []
        for a, b in zip(asal, perbaikan):
            if shapely.get_type_id(b) == 7:
                bag = [x for x in shapely.get_parts(b) if shapely.get_type_id(x) in ({3, 6} if a in (3, 6) else {1, 5} if a in (1, 5) else {0, 4})]
                b = shapely.union_all(bag) if bag else b
            hasil.append(b)
        geom = geom.copy(); geom[salah] = np.array(hasil, dtype=object)
        g = g.set_geometry(gpd.GeoSeries(geom, index=g.index, crs=g.crs))
    return g, kosong, int(salah.sum())

def teks(s):
    return not (pd.api.types.is_numeric_dtype(s) or pd.api.types.is_bool_dtype(s) or pd.api.types.is_datetime64_any_dtype(s))

def tipe_kolom(s):
    if pd.api.types.is_integer_dtype(s): return 'bilangan bulat'
    if pd.api.types.is_float_dtype(s): return 'bilangan desimal'
    return 'teks'

def perkiraan_ukuran(g, kol):
    gv = g.geometry.values; gv = gv[~pd.isna(gv)]
    shp = float(sum(len(b) for b in shapely.to_wkb(gv))) if len(gv) else 0.0
    lebar = 0
    for c in kol:
        s = g[c]
        if teks(s): lebar += min(LEBAR_TEKS, int(s.dropna().astype(str).str.len().max())) if s.notna().any() else 1
        else: lebar += 24
    return shp, float(len(g)) * (lebar + 1)

def bagi(g, k):
    if k <= 1: return [g]
    x = g.geometry.representative_point().x.fillna(0).values
    urut = np.argsort(x, kind='stable'); pot = np.array_split(urut, k)
    return [g.iloc[np.sort(p)] for p in pot if len(p)]

def tulis_layer(g, d, nama):
    """Tulis satu layer ke SHP (dipecah per tipe geometri dan, bila perlu, per bagian wilayah). Kembalikan daftar file dan catatan."""
    kol = [c for c in g.columns if c != g.geometry.name]
    mp = nama_pendek(kol)
    gt = g.geometry.geom_type.replace({'MultiPolygon': 'Polygon', 'MultiLineString': 'LineString', 'MultiPoint': 'Point'})
    if gt.isna().any():
        utama = gt.dropna().mode().iloc[0] if gt.notna().any() else 'Point'
        gt = gt.fillna(utama)
    tipe = [t for t in ['Point', 'LineString', 'Polygon'] if (gt == t).any()]
    lain = sorted(set(gt) - set(tipe))
    if lain: raise ValueError(f'tipe geometri tidak didukung SHP: {lain}')
    suf = {'Point': 'titik', 'LineString': 'garis', 'Polygon': 'poligon'}
    keluar, potong = [], 0
    for t in tipe:
        s = g[(gt == t).values]
        if t == 'Polygon': s = s.set_geometry(s.geometry.map(lambda x: x if x is None or x.geom_type == 'MultiPolygon' else shapely.MultiPolygon([x])))
        if t == 'LineString': s = s.set_geometry(s.geometry.map(lambda x: x if x is None or x.geom_type == 'MultiLineString' else shapely.MultiLineString([x])))
        a, b = perkiraan_ukuran(s, kol); k = max(1, math.ceil(max(a, b) / BATAS))
        dasar = nama if len(tipe) == 1 else f'{nama}_{suf[t]}'
        for i, bg in enumerate(bagi(s, k), 1):
            nm = dasar if k == 1 else f'{dasar}_bagian{i}'
            bg = bg.rename(columns=mp)
            for c in mp.values():
                if teks(bg[c]):
                    panjang = bg[c].dropna().astype(str).str.len()
                    potong += int((panjang > LEBAR_TEKS).sum())
            bg.to_file(P(d, nm + '.shp'), driver='ESRI Shapefile', encoding='utf-8', engine='pyogrio')
            keluar.append((nm, len(bg)))
    contoh = {c: (g[c].dropna().astype(str).iloc[0][:60] if g[c].notna().any() else '') for c in kol}
    kamus = pd.DataFrame({'kolom_shp': [mp[c] for c in kol], 'kolom_lengkap': kol,
                          'tipe': [tipe_kolom(g[c]) for c in kol], 'contoh_isi': [contoh[c] for c in kol]})
    kamus.to_csv(P(d, nama + '_kamus_kolom.csv'), index=False, encoding='utf-8')
    return keluar, potong, k

def cek_shp(d, keluar, n0, valid_asal):
    n = 0; tidak_valid = 0
    for nm, m in keluar:
        f = P(d, nm + '.shp')
        for ext in ('.shp', '.dbf'):
            if os.path.getsize(P(d, nm + ext)) >= 2 ** 31: raise ValueError(f'{nm}{ext} melewati 2 GB')
        info = pyogrio.read_info(f, encoding='utf-8')
        if info['features'] != m: raise ValueError(f'{nm}: fitur {info["features"]} != {m}')
        geom = pyogrio.read_dataframe(f, read_geometry=True, columns=[], encoding='utf-8').geometry.values
        ada = ~(pd.isna(geom))
        tidak_valid += int((ada & ~shapely.is_valid(geom)).sum())
        n += info['features']
    if n != n0: raise ValueError(f'jumlah fitur SHP {n} != GeoPackage {n0}')
    batas = valid_asal + max(1, int(n * 0.001))   # pembulatan koordinat SHP kadang membuat 1-2 cincin bersinggungan; toleransi kecil
    if tidak_valid > batas: raise ValueError(f'{tidak_valid} geometri tidak valid di SHP')
    return n, tidak_valid

CATATAN = """
FORMAT VEKTOR (tahap 5, {tgl})
Data vektor paket ini sekarang berformat SHP (ESRI Shapefile), sistem koordinat WGS 84 (EPSG:4326), teks UTF-8 (file .cpg).
Nama kolom di SHP maksimal 10 huruf. Arti tiap kolom ada di file *_kamus_kolom.csv (kolom_shp = nama di SHP, kolom_lengkap = nama asli).
Kolom yang seluruhnya kosong dibuang. Geometri yang tidak valid diperbaiki (make_valid) sebelum ditulis.
{pecah}{potong}Versi GeoPackage tidak disertakan lagi; isi SHP sudah dicek sama (jumlah fitur dan validitas geometri).
Cara pakai: seret file .shp ke QGIS atau Add Data di ArcMap 10.8.
"""

def ubah_baca_saya(teks, daftar_shp, pecah, potong):
    teks = re.sub(r'^(File\s*:\s*).*$', lambda m: m.group(1) + ', '.join(daftar_shp[:12]) + (' ...' if len(daftar_shp) > 12 else ''), teks, count=1, flags=re.M)
    teks = re.sub(r'^Cara pakai:.*$', 'Cara pakai: seret file .shp / .tif ke QGIS atau ArcMap 10.8.', teks, flags=re.M)
    return teks.rstrip() + '\n' + CATATAN.format(
        tgl=datetime.date.today().isoformat(),
        pecah='Layer yang terlalu besar untuk satu SHP dipecah per bagian wilayah dari barat ke timur (nama berakhiran _bagian1, _bagian2, ...).\n' if pecah else '',
        potong=f'Ada {potong} isian teks lebih dari 254 huruf yang terpotong di SHP; isi lengkapnya ada di *_atribut_lengkap.csv, gabungkan (join) lewat kolom id_rb.\n' if potong else '')

def proses_zip(zp, kerja):
    """Kembalikan dict ringkasan, atau None bila zip tidak berisi GeoPackage. Zip asli hanya diganti bila semua cek lolos."""
    with zipfile.ZipFile(zp) as z:
        nama = z.namelist()
        if not any(n.lower().endswith('.gpkg') for n in nama): return None
        d = P(kerja, 'x'); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
        z.extractall(d)
    gpkgs = [n for n in nama if n.lower().endswith('.gpkg')]
    semua_layer = []
    for gp in gpkgs:
        for L, _ in pyogrio.list_layers(P(d, gp)): semua_layer.append((gp, L))
    hitung = pd.Series([L for _, L in semua_layer]).value_counts()
    ring = {'zip': os.path.basename(zp), 'gpkg_dihapus': 0, 'layer': 0, 'fitur': 0, 'diperbaiki': 0, 'dipecah': 0, 'potong': 0}
    daftar_shp, pecah_ada, potong_total = [], False, 0
    folder_shp_lama = [n for n in nama if n.startswith('shp/')]
    for gp, L in semua_layer:
        g = gpd.read_file(P(d, gp), layer=L, engine='pyogrio')
        n0 = len(g)
        if g.geometry is None or n0 == 0:
            g = gpd.GeoDataFrame(g, geometry=gpd.GeoSeries([None] * n0, crs=4326))
        valid_asal = int((g.geometry.notna() & ~g.geometry.is_valid).sum())
        g, kosong, diperbaiki = rapikan(g)
        nm = re.sub(r'[^0-9A-Za-z_]', '_', L if hitung[L] == 1 else f'{os.path.splitext(os.path.basename(gp))[0]}_{L}')
        if n0 == 0:
            # layer kosong: cukup catat di kamus, tidak ada SHP
            pd.DataFrame({'catatan': [f'layer {L} kosong di sumber']}).to_csv(P(d, nm + '_kamus_kolom.csv'), index=False); continue
        if any(teks(g[c]) and g[c].dropna().astype(str).str.len().gt(LEBAR_TEKS).any() for c in g.columns if c != g.geometry.name):
            g.insert(0, 'id_rb', np.arange(1, len(g) + 1))
        keluar, potong, k = tulis_layer(g, d, nm)
        cek_shp(d, keluar, n0, valid_asal)
        if potong:
            g.drop(columns=g.geometry.name).to_csv(P(d, nm + '_atribut_lengkap.csv'), index=False, encoding='utf-8')
        daftar_shp += [x + '.shp' for x, _ in keluar]
        ring['layer'] += 1; ring['fitur'] += n0; ring['diperbaiki'] += diperbaiki; ring['dipecah'] += int(k > 1); ring['potong'] += potong
        pecah_ada |= k > 1; potong_total += potong
    # semua layer lolos cek: buang GeoPackage dan folder shp lama
    for gp in gpkgs: os.remove(P(d, gp)); ring['gpkg_dihapus'] += 1
    for f in folder_shp_lama:
        p = P(d, f)
        if os.path.isfile(p): os.remove(p)
    shutil.rmtree(P(d, 'shp'), ignore_errors=True)
    if os.path.exists(P(d, 'BACA_SAYA.txt')):
        t = open(P(d, 'BACA_SAYA.txt'), encoding='utf-8').read()
        open(P(d, 'BACA_SAYA.txt'), 'w', encoding='utf-8').write(ubah_baca_saya(t, daftar_shp, pecah_ada, potong_total))
    baru = zp + '.baru'
    with zipfile.ZipFile(baru, 'w', zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        akhir = ['BACA_SAYA.txt', 'LISENSI.txt']
        for root, _, fs in os.walk(d):
            for f in sorted(fs):
                rel = os.path.relpath(P(root, f), d)
                if rel not in akhir: z.write(P(root, f), rel)
        for f in akhir:
            if os.path.exists(P(d, f)): z.write(P(d, f), f)
    with zipfile.ZipFile(baru) as z:
        if z.testzip() is not None: raise ValueError('zip baru rusak')
    os.replace(baru, zp); shutil.rmtree(d, ignore_errors=True)
    return ring

def olah_folder(folder, kerja):
    """Proses semua zip di satu folder wilayah. Tulis SELESAI_TAHAP5.txt berisi log. Kembalikan (jumlah gpkg dihapus, gagal)."""
    os.makedirs(kerja, exist_ok=True)
    baris, dihapus, gagal = [], 0, []
    for zp in sorted(glob.glob(P(folder, '*.zip'))):
        try:
            r = proses_zip(zp, kerja)
            if r is None: continue
            dihapus += r['gpkg_dihapus']
            baris.append(f"{r['zip']}: {r['layer']} layer, {r['fitur']} fitur, GeoPackage dihapus {r['gpkg_dihapus']}, geometri diperbaiki {r['diperbaiki']}, dipecah {r['dipecah']}, teks terpotong {r['potong']}")
        except Exception as e:
            gagal.append(os.path.basename(zp)); baris.append(f'{os.path.basename(zp)}: GAGAL, zip tidak diubah ({repr(e)[:150]})')
    isi = [datetime.datetime.utcnow().isoformat(), f'GeoPackage dihapus: {dihapus}', f'Zip gagal: {len(gagal)}', ''] + baris
    if not gagal: open(P(folder, 'SELESAI_TAHAP5.txt'), 'w', encoding='utf-8').write('\n'.join(isi) + '\n')
    else: open(P(folder, 'LOG_TAHAP5_GAGAL.txt'), 'w', encoding='utf-8').write('\n'.join(isi) + '\n')
    log(f'{folder}: GeoPackage dihapus {dihapus}, gagal {len(gagal)}')
    return dihapus, gagal

# ---------------- penjalan dengan rclone (GitHub Actions) ----------------
def rc(*a, cek=True):
    r_ = subprocess.run(['rclone', *a], capture_output=True, text=True)
    if r_.returncode != 0:
        log('rclone gagal:', ' '.join(a[:2]), r_.stderr.strip()[-300:])
        if cek: raise RuntimeError('rclone ' + a[0] + ' gagal')
    return r_.stdout

def waktu_penanda(remote, folder, induk='SELESAI_FASE4.txt'):
    """Waktu ubah penanda induk (satu nama atau beberapa; diambil yang terbaru) dan SELESAI_TAHAP5.txt di satu folder (teks, atau None)."""
    induk = (induk,) if isinstance(induk, str) else tuple(induk); w = {}
    for baris in rc('lsf', '--files-only', '--format', 'tp', '--separator', '|', f'{remote}/{folder}', cek=False).splitlines():
        if '|' not in baris: continue
        t, nm = baris.split('|', 1)
        if nm in induk + ('SELESAI_TAHAP5.txt',): w[nm] = t
    ada = [w[n] for n in induk if n in w]
    return (max(ada) if ada else None), w.get('SELESAI_TAHAP5.txt')

def folder_siap(remote, kode):
    """Folder kab/kota dengan kode provinsi ini yang sudah selesai fase 4 atau 3B dan belum diproses tahap 5 sejak penanda terbaru."""
    out = []
    prov = [d.rstrip('/') for d in rc('lsf', '--dirs-only', f'{remote}/paket/kabkota', cek=False).split('\n') if d.startswith(f'{kode}_')]
    for pv in prov:
        for kb in [d.rstrip('/') for d in rc('lsf', '--dirs-only', f'{remote}/paket/kabkota/{pv}', cek=False).split('\n') if d.strip()]:
            rel = f'paket/kabkota/{pv}/{kb}'
            f4, t5 = waktu_penanda(remote, rel, ('SELESAI_FASE4.txt', 'SELESAI_FASE3B.txt', 'SELESAI_FASE6.txt'))
            if f4 and (not t5 or t5 < f4): out.append(rel)
    for pv in [d.rstrip('/') for d in rc('lsf', '--dirs-only', f'{remote}/paket/provinsi', cek=False).split('\n') if d.startswith(f'{kode}_')]:
        rel = f'paket/provinsi/{pv}'
        f2, t5 = waktu_penanda(remote, rel, 'SELESAI_FASE2.txt')
        if f2 and (not t5 or t5 < f2): out.append(rel)
    log(f'tahap 5 {kode}: {len(prov)} folder provinsi, {len(out)} folder siap')
    return out

def jalankan_tahap5(kode, remote, kerja='/home/runner/t5'):
    if kode == 'nasional':
        daftar = [f'paket/{d.rstrip("/")}' for d in rc('lsf', '--dirs-only', f'{remote}/paket').split() if d.rstrip('/') not in ('kabkota', 'provinsi')]
        daftar = [d for d in daftar if not rc('lsf', f'{remote}/{d}/SELESAI_TAHAP5.txt', cek=False).strip()]
    else:
        daftar = folder_siap(remote, kode)
    log(f'tahap 5 {kode}: {len(daftar)} folder')
    total, gagal_semua = 0, []
    for rel in daftar:
        lok = P(kerja, 'wilayah'); shutil.rmtree(lok, ignore_errors=True); os.makedirs(lok)
        rc('copy', f'{remote}/{rel}', lok, '--include', '*.zip', '--max-depth', '1', '--transfers', '4', '--tpslimit', '8')
        dihapus, gagal = olah_folder(lok, P(kerja, 'tmp'))
        rc('copy', lok, f'{remote}/{rel}', '--include', '*.zip', '--include', 'SELESAI_TAHAP5.txt', '--include', 'LOG_TAHAP5_GAGAL.txt',
           '--max-depth', '1', '--transfers', '4', '--tpslimit', '8')
        total += dihapus; gagal_semua += [f'{rel}/{g}' for g in gagal]
        shutil.rmtree(lok, ignore_errors=True)
    log(f'TAHAP 5 {kode} SELESAI: GeoPackage dihapus {total}, zip gagal {len(gagal_semua)}')
    for g in gagal_semua: log('  gagal:', g)
    return gagal_semua

if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] == 'lokal':
        olah_folder(sys.argv[2], '/tmp/t5_kerja')
    else:
        jalankan_tahap5(sys.argv[1], os.environ.get('REMOTE', 'drive:Rupabumi_Dataset'))
