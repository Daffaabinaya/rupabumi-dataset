"""Siapkan data.json untuk contoh peta generator (satu kab/kota).
Pakai: python3 -I prep.py <folder_unzip_kab> <folder_kalsel_batas> <folder_ne> <out_dir>
"""
import sys, json, io, base64, math, os
import numpy as np
import geopandas as gpd
import rasterio
from rasterio.features import geometry_mask
from shapely.geometry import mapping, box
from shapely.ops import unary_union
from PIL import Image

D, KS, NE, OUT = sys.argv[1:5]
SLUG = sys.argv[5] if len(sys.argv) > 5 else "banjarmasin"
P = lambda t, f: os.path.join(D, f"rupabumi_{SLUG}_{t}", f)

import glob, pandas as pd
COLS = ["nama", "kelas", "kelas_osm", "jenis", "kelompok", "kecamatan", "provinsi"]
def baca(folder, layer, columns=None):
    """Baca layer dari GeoPackage bila ada, kalau tidak dari SHP hasil tahap 5 (nama kolom maks 10 huruf, bisa dipecah)."""
    gp = glob.glob(os.path.join(folder, "*.gpkg"))
    for g in gp:
        try:
            if layer in [l for l, _ in pyogrio.list_layers(g)]:
                return gpd.read_file(g, layer=layer, columns=columns).to_crs(4326)
        except Exception:
            pass
    fs = sorted(glob.glob(os.path.join(folder, "**", layer + ".shp"), recursive=True) + glob.glob(os.path.join(folder, "**", layer + "_*.shp"), recursive=True))
    fs = [f for f in fs if os.path.basename(f)[len(layer):len(layer) + 1] in (".", "_") and not os.path.basename(f)[len(layer) + 1:].split(".")[0].startswith(("titik", "garis", "poligon")) or os.path.basename(f) == layer + ".shp"] or fs
    if not fs:
        return None
    df = pd.concat([gpd.read_file(f).to_crs(4326) for f in fs], ignore_index=True)
    ren = {}
    for c in df.columns:
        for full in COLS + ["population", "luas_m2", "elevasi_m"]:
            if c.lower() == full[:10].lower() and c != full:
                ren[c] = full
    return gpd.GeoDataFrame(df.rename(columns=ren), geometry=df.geometry.name, crs=4326)
def kosong():
    return gpd.GeoDataFrame({c: [] for c in COLS}, geometry=[], crs=4326)
def rd(t, f, layer):
    g = baca(os.path.dirname(P(t, f)), layer)
    if g is None:
        print("kosong:", t, layer); return kosong()
    for c in COLS:
        if c not in g.columns:
            g[c] = None
    return g

def enc(geom, tol=0.0, nd=5):
    """geometri -> list ring koordinat dibulatkan; polygon: [[ring...]...], line: [[pt..]..]"""
    if geom is None or geom.is_empty:
        return None
    if tol:
        geom = geom.simplify(tol, preserve_topology=True)
    if geom.geom_type == "GeometryCollection":
        from shapely.ops import unary_union
        pol = [g for g in geom.geoms if g.geom_type in ("Polygon", "MultiPolygon")]
        lin = [g for g in geom.geoms if g.geom_type in ("LineString", "MultiLineString")]
        geom = unary_union(pol) if pol else (unary_union(lin) if lin else None)
        if geom is None or geom.is_empty or geom.geom_type == "GeometryCollection":
            return None
    m = mapping(geom)
    t = m["type"]; c = m.get("coordinates")
    if c is None:
        return None
    r = lambda ring: [[round(x, nd), round(y, nd)] for x, y, *_ in ring]
    if t == "Polygon":
        return [[r(x) for x in c]]
    if t == "MultiPolygon":
        return [[r(x) for x in p] for p in c]
    if t == "LineString":
        return [r(c)]
    if t == "MultiLineString":
        return [r(x) for x in c]
    if t == "Point":
        return [round(c[0], nd), round(c[1], nd)]
    return None

# ---------- batas
bw = P("batas_wilayah", "batas_wilayah.gpkg")
import pyogrio
BWD = os.path.dirname(bw)
kab = baca(BWD, "kabkota")
KAB = kab.geometry.iloc[0]
kec = baca(BWD, "kecamatan_sebagian")
if kec is None: kec = baca(BWD, "kecamatan")
kel = baca(BWD, "desa_kelurahan_poligon_sebagian")
if kel is None: kel = baca(BWD, "desa_kelurahan_poligon")
kec = kec if kec is not None else kosong(); kel = kel if kel is not None else kosong()
kel["geometry"] = kel.geometry.intersection(KAB)
kec["geometry"] = kec.geometry.intersection(KAB)
minx, miny, maxx, maxy = KAB.bounds
lat0 = (miny + maxy) / 2
M_PER_DEG_LAT = 110574.0
M_PER_DEG_LON = 111320.0 * math.cos(math.radians(lat0))
def area_ha(g):
    # luas kira-kira (ha) di proyeksi lokal
    return gpd.GeoSeries([g], crs=4326).to_crs(32750).area.iloc[0] / 1e4

DIAG = math.hypot((maxx - minx) * math.cos(math.radians((miny + maxy) / 2)), maxy - miny)
F = max(1.0, DIAG / 0.15)  # faktor penyederhanaan relatif Banjarmasin
NAMA = os.environ.get("NAMA_TAMPIL") or kab.nama.iloc[0]
data = {"meta": {"nama": NAMA, "prov": os.environ.get("PROV_TAMPIL") or (kab.provinsi.iloc[0] if "provinsi" in kab else ""), "bbox": [minx, miny, maxx, maxy],
                  "lat0": lat0, "luas_ha": round(area_ha(KAB), 1)}}
data["kab"] = enc(KAB, 0.00003)
data["kec"] = [{"n": getattr(r, "nama", ""), "g": enc(r.geometry, 0.00003)} for r in kec.itertuples() if not r.geometry.is_empty]
def _a(r, *ns):
    for n in ns:
        v = getattr(r, n, None)
        if v is not None and str(v) not in ("", "nan", "None"):
            return str(v)
    return ""
data["kel"] = [{"n": _a(r, "nama", "desa", "nama_desa", "kelurahan"), "k": _a(r, "kecamatan", "nama_kec", "kec"), "g": enc(r.geometry, 0.00003)} for r in kel.itertuples() if not r.geometry.is_empty]

# kab sekitar (Kalsel) untuk konteks + inset
rows = []
for k in sorted(os.listdir(KS)):
    g = baca(os.path.join(KS, k), "kabkota")
    if g is not None and len(g): rows.append((g.nama.iloc[0], g.geometry.iloc[0]))
data["sekitar"] = [{"n": n, "g": enc(g, 0.0002, 4), "in": g.representative_point().within(KAB.buffer(1e-6)) and abs(g.area - KAB.area) < 0.05 * KAB.area} for n, g in rows
                   if g.intersects(box(minx - .25, miny - .25, maxx + .25, maxy + .25))]
data["kalsel"] = [{"n": n, "g": enc(g, 0.004, 3), "in": abs(g.area - KAB.area) < 0.05 * KAB.area and g.representative_point().within(KAB.buffer(1e-6))} for n, g in rows]
prov = unary_union([g for _, g in rows])
# Indonesia + tetangga untuk inset 2
ne = gpd.read_file(os.path.join(NE, "ne_10m_admin_0_countries", "ne_10m_admin_0_countries.shp")).to_crs(4326)
ne = ne[ne.ADMIN.isin(["Indonesia", "Malaysia", "Brunei", "East Timor", "Papua New Guinea", "Singapore", "Philippines"])]
clip = box(94.5, -11.5, 141.5, 7.5)
data["indo"] = [{"n": r.ADMIN, "g": enc(r.geometry.intersection(clip), 0.03, 2)} for r in ne.itertuples()
                if not r.geometry.intersection(clip).is_empty]
data["prov_outline"] = enc(prov, 0.01, 3)

# ---------- jalan
j = rd("jalan_dan_rel", "jalan_dan_rel.gpkg", "jalan")
grp = {"trunk": "arteri", "primary": "arteri", "secondary": "kolektor", "tertiary": "lokal", "unclassified": "lokal",
       "residential": "lingkungan", "living_street": "lingkungan", "service": "lingkungan", "unknown": "lingkungan"}
j["kl"] = j.kelas_osm.map(grp).fillna("setapak")
j = j.to_crs(32750)
data["jalan"] = {}
st_j = []
for kl in ["arteri", "kolektor", "lokal", "lingkungan", "setapak"]:
    s = j[j.kl == kl]
    u = s.geometry.to_crs(4326)
    data["jalan"][kl] = [enc(g, 0.00004 * F) for g in u] if (kl not in ("lingkungan", "setapak") or F < 4) else []
    st_j.append([kl, round(s.length.sum() / 1000, 1)])
data["st_jalan"] = st_j

# ---------- perairan
wg = rd("sungai_dan_perairan", "sungai_dan_perairan.gpkg", "perairan_garis")
wp = rd("sungai_dan_perairan", "sungai_dan_perairan.gpkg", "perairan_poligon")
wg["kl"] = wg.jenis.map({"sungai": "sungai", "anak sungai/kali": "anak", "kanal/saluran": "kanal",
                         "drainase": "drainase", "parit/saluran irigasi": "drainase"}).fillna("drainase")
data["sungai"] = {k: [enc(g, 0.00004 * F) for g in wg[wg.kl == k].geometry] for k in ["sungai", "anak", "kanal", "drainase"]}
data["sungai_nama"] = []
big = wg[(wg.kl == "sungai") & wg.nama.notna()].copy()
big = big.to_crs(32750); big["L"] = big.length
for nm, g in big.groupby("nama"):
    if g.L.sum() > 1500:
        line = g.sort_values("L").geometry.iloc[-1].to_crs if False else g.to_crs(4326).sort_values("L").geometry.iloc[-1]
        pt = line.interpolate(0.5, normalized=True)
        data["sungai_nama"].append([nm, round(pt.x, 5), round(pt.y, 5), round(g.L.sum())])
data["sungai_nama"].sort(key=lambda x: -x[3])
data["air"] = [enc(g, 0.00003 * F) for g in wp.geometry]
st_s = wg.to_crs(32750); st_s["L"] = st_s.length
data["st_sungai"] = [[k, round(st_s[st_s.kl == k].L.sum() / 1000, 1)] for k in ["sungai", "anak", "kanal", "drainase"]]

# ---------- penggunaan lahan OSM
lu = rd("penggunaan_lahan_osm", "penggunaan_lahan_osm.gpkg", "penggunaan_lahan")
lum = {"residential": "permukiman", "commercial": "perdagangan", "retail": "perdagangan", "industrial": "industri",
       "school": "pendidikan", "kindergarten": "pendidikan", "university": "pendidikan", "college": "pendidikan", "education": "pendidikan",
       "cemetery": "makam", "grave_yard": "makam", "pitch": "olahraga", "stadium": "olahraga", "track": "olahraga", "golf_course": "olahraga",
       "park": "taman", "grass": "taman", "garden": "taman", "playground": "taman", "recreation_ground": "taman",
       "aquaculture": "tambak", "farmland": "pertanian", "plant_nursery": "pertanian", "greenfield": "lahan_kosong", "construction": "lahan_kosong",
       "hospital": "kesehatan", "clinic": "kesehatan", "doctors": "kesehatan", "religious": "ibadah", "military": "militer", "landfill": "tpa"}
lu["kl"] = lu.kelas.map(lum).fillna("lainnya")
lu["geometry"] = lu.geometry.intersection(KAB)
lu = lu[~lu.geometry.is_empty]
lu_u = lu.dissolve("kl") if len(lu) else gpd.GeoDataFrame({"kl": []}, geometry=[], crs=4326).set_index("kl")
lu_u["ha"] = lu_u.to_crs(32750).area / 1e4
data["lahan"] = {k: g for k, r in lu_u.iterrows() if (g := enc(r.geometry, 0.00002 * F))}
data["st_lahan"] = sorted([[k, round(r.ha, 1)] for k, r in lu_u.iterrows()], key=lambda x: -x[1])

# ---------- POI
poi = rd("fasum_dan_poi", "fasum_dan_poi.gpkg", "poi")
keep = ["pendidikan", "kesehatan", "ibadah", "pemerintahan_layanan_publik", "keuangan", "transportasi"]
poi = poi[poi.kelompok.isin(keep) & poi.within(KAB)]
data["poi"] = {k: [[round(p.x, 5), round(p.y, 5)] for p in poi[poi.kelompok == k].geometry] for k in keep}
data["st_poi"] = [[k, int((poi.kelompok == k).sum())] for k in keep]

# ---------- rasters
def raster_png(path, classify, colors, band=1, nod0=False):
    try:
        return _raster_png(path, classify, colors, band, nod0)
    except Exception as e:
        print("raster dilewati:", os.path.basename(str(path)), str(e)[:160]); return None
def _raster_png(path, classify, colors, band=1, nod0=False):
    r = rasterio.open(path)
    from rasterio.enums import Resampling
    k = max(1, math.ceil(max(r.width, r.height) / 1400))
    shp = (r.height // k, r.width // k)
    a = r.read(band, out_shape=shp, resampling=Resampling.nearest).astype("float64")
    tr = r.transform * r.transform.scale(r.width / shp[1], r.height / shp[0])
    nod = r.nodata
    mask_out = geometry_mask([mapping(KAB)], out_shape=a.shape, transform=tr, invert=False)
    cls = classify(a)
    if nod is not None and not nod0:
        cls[a == nod] = -1
    if nod0 and nod is not None:
        cls[a == nod] = 0
    cls[mask_out] = -1
    h, w = cls.shape
    rgba = np.zeros((h, w, 4), np.uint8)
    for i, c in enumerate(colors):
        c = c.lstrip("#")
        rgba[cls == i] = [int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), 255]
    im = Image.fromarray(rgba, "RGBA")
    buf = io.BytesIO(); im.save(buf, "PNG", optimize=True)
    # luas per kelas
    px_ha = abs(r.res[0] * k * M_PER_DEG_LON * r.res[1] * k * M_PER_DEG_LAT) / 1e4
    st = [round(float((cls == i).sum() * px_ha), 1) for i in range(len(colors))]
    b = r.bounds
    return {"png": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
            "b": [b.left, b.bottom, b.right, b.top], "ha": st}

def cut(bins):
    return lambda a: np.digitize(a, bins) - 0

# WorldCover
wc_codes = [10, 20, 30, 40, 50, 60, 80, 90, 95]
wc_cols = ["#006400", "#ffbb22", "#ffff4c", "#f096ff", "#fa0000", "#b4b4b4", "#0064c8", "#0096a0", "#00cf75"]
def wc(a):
    o = np.full(a.shape, -1)
    for i, c in enumerate(wc_codes):
        o[a == c] = i
    return o
data["r_wc"] = raster_png(P("tutupan_lahan_esa_worldcover_2021", "tutupan_lahan_esa_worldcover_2021.tif"), wc, wc_cols)
if data["r_wc"]: data["r_wc"]["kode"] = wc_codes

# DEM kelas ketinggian (Banjarmasin rendah: kelas rinci)
try:
    _d = rasterio.open(P("dem_copernicus_glo30", "dem_copernicus_glo30.tif")); _k = max(1, math.ceil(max(_d.width, _d.height) / 1400))
    _v = _d.read(1, out_shape=(_d.height // _k, _d.width // _k)); _v = _v[(_v != _d.nodata) & np.isfinite(_v)]
except Exception:
    _v = np.array([])
_mx = float(np.percentile(_v, 99)) if _v.size else 10
if _mx <= 15:
    dem_bins = [0, 2, 4, 6, 8, 10]; dem_lbl = ["< 0 m", "0 - 2 m", "2 - 4 m", "4 - 6 m", "6 - 8 m", "8 - 10 m", "> 10 m"]
elif _mx <= 150:
    dem_bins = [0, 10, 25, 50, 75, 100]; dem_lbl = ["< 0 m", "0 - 10 m", "10 - 25 m", "25 - 50 m", "50 - 75 m", "75 - 100 m", "> 100 m"]
else:
    dem_bins = [0, 100, 250, 500, 1000, 2000]; dem_lbl = ["< 0 m", "0 - 100 m", "100 - 250 m", "250 - 500 m", "500 - 1.000 m", "1.000 - 2.000 m", "> 2.000 m"]
dem_cols = ["#2b83ba", "#80bfab", "#c7e8ad", "#ffffbf", "#fdc980", "#f07c4a", "#d7191c"]
data["r_dem"] = raster_png(P("dem_copernicus_glo30", "dem_copernicus_glo30.tif"), lambda a: np.digitize(a, dem_bins), dem_cols)
if data["r_dem"]: data["r_dem"]["kelas"] = dem_lbl

# lereng (band 2 = persen)
sl_bins = [8, 15, 25, 40]
sl_cols = ["#1a9641", "#a6d96a", "#ffffbf", "#fdae61", "#d7191c"]
data["r_lereng"] = raster_png(P("kemiringan_lereng_derajat_persen", "kemiringan_lereng_derajat_persen.tif"),
                              lambda a: np.digitize(a, sl_bins), sl_cols, band=2)
if data["r_lereng"]: data["r_lereng"]["kelas"] = ["0 - 8 % (datar)", "8 - 15 % (landai)", "15 - 25 % (agak curam)", "25 - 40 % (curam)", "> 40 % (sangat curam)"]

# penduduk HRSL: orang per piksel 30 m -> jiwa/km2
px_km2 = (0.0002777777777780012 * M_PER_DEG_LON) * (0.0002777777777780012 * M_PER_DEG_LAT) / 1e6
pd_bins = [1, 2500, 5000, 7500, 10000]
pd_cols = ["#f7f7f7", "#fee5d9", "#fcae91", "#fb6a4a", "#de2d26", "#a50f15"]
def pdc(a):
    # ratakan per blok 9x9 piksel (~250 m) supaya kepadatan bermakna
    a = np.where(a > 0, a, 0); h, w = a.shape; B = 9
    H2, W2 = -(-h // B) * B, -(-w // B) * B
    pad = np.zeros((H2, W2)); pad[:h, :w] = a
    blk = pad.reshape(H2 // B, B, W2 // B, B).sum(axis=(1, 3)) / (B * B * px_km2)
    d = np.kron(blk, np.ones((B, B)))[:h, :w]
    if (blk > 0).any(): print("pend persentil", np.percentile(blk[blk > 0], [10, 30, 50, 70, 90]))
    return np.digitize(d, pd_bins)
rp = raster_png(P("penduduk_meta_hrsl_30m", "penduduk_meta_hrsl_30m.tif"), pdc, pd_cols, nod0=True)
if rp: rp['catatan'] = 'dirata-rata per sel 250 m'
if rp: rp["kelas"] = ["Tidak berpenghuni", "< 2.500 jiwa/km²", "2.500 - 5.000", "5.000 - 7.500", "7.500 - 10.000", "> 10.000 jiwa/km²"]
data["r_pend"] = rp

# hillshade abu-abu untuk peta dasar relief (seluruh kotak, tidak dipotong)
try:
    _r = rasterio.open(P("hillshade", "hillshade.tif")); _k = max(1, math.ceil(max(_r.width, _r.height) / 1400)); _a = _r.read(1, out_shape=(_r.height // _k, _r.width // _k)).astype("float32")
    _al = np.where(_a > 0, 255, 0).astype("uint8"); _g = np.clip(_a, 0, 255).astype("uint8")
    _im = Image.fromarray(np.dstack([_g, _g, _g, _al]), "RGBA"); _buf = io.BytesIO(); _im.save(_buf, "PNG", optimize=True)
    _b = _r.bounds
    data["r_hs"] = {"png": "data:image/png;base64," + base64.b64encode(_buf.getvalue()).decode(), "b": [_b.left, _b.bottom, _b.right, _b.top]}
except Exception as e:
    print("hillshade dilewati:", str(e)[:160]); data["r_hs"] = None

# ---------- kepadatan bangunan (grid 250 m)
bg = baca(os.path.dirname(P("bangunan", "bangunan.gpkg")), "bangunan", columns=["luas_m2"])
if bg is None: bg = kosong()
cen = bg.geometry.to_crs(32750).centroid
kab_u = gpd.GeoSeries([KAB], crs=4326).to_crs(32750).iloc[0]
S = 250 * max(1, round(F))
x0, y0, x1, y1 = kab_u.bounds
ix = ((cen.x - x0) // S).astype(int); iy = ((cen.y - y0) // S).astype(int)
cnt = {}
for a, b in zip(ix, iy):
    cnt[(a, b)] = cnt.get((a, b), 0) + 1
cells = []
for (a, b), n in cnt.items():
    c = box(x0 + a * S, y0 + b * S, x0 + (a + 1) * S, y0 + (b + 1) * S).intersection(kab_u)
    if c.is_empty:
        continue
    cells.append((c, n / (c.area / 1e6 if c.area > 0 else 1)))
cg = gpd.GeoDataFrame({"d": [d for _, d in cells]}, geometry=[c for c, _ in cells], crs=32750).to_crs(4326)
bd_bins = [500, 1000, 2000, 3000]
cg["k"] = np.digitize(cg.d, bd_bins)
data["bangunan"] = [[int(r.k), enc(r.geometry, 0.00001)] for r in cg.itertuples()]
cg["ha"] = cg.to_crs(32750).area / 1e4
data["st_bangunan"] = [round(float(cg[cg.k == i].ha.sum()), 1) for i in range(5)]
data["n_bangunan"] = int(len(bg))

os.makedirs(OUT, exist_ok=True)
# ---------- batas ukuran: file besar lambat dibuka di HP (Sleman 8,5 MB ~74 dtk)
BATAS = float(os.environ.get("BATAS_MB", "3.8")) * 1e6
def _uk():
    return len(json.dumps(data, separators=(",", ":"), ensure_ascii=False))
def _bulat(o, nd):
    # bulatkan koordinat bersarang, buang titik kembar berurutan
    if isinstance(o, list) and len(o) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in o):
        return [round(o[0], nd), round(o[1], nd)]
    if isinstance(o, list):
        r = [_bulat(x, nd) for x in o]
        if len(r) > 2 and all(isinstance(x, list) and len(x) == 2 and all(isinstance(y, (int, float)) for y in x) for x in r[:3]):
            q = [r[0]] + [b for a, b in zip(r, r[1:]) if a != b]
            return q
        return r
    if isinstance(o, dict):
        return {k: (_bulat(v, nd) if k in ("g",) or isinstance(v, list) else v) for k, v in o.items()}
    return o
VEK = ["kab", "kec", "kel", "sekitar", "jalan", "sungai", "air", "lahan", "bangunan", "kalsel", "indo", "prov_outline"]
langkah = []
if _uk() > BATAS:
    data["jalan"]["setapak"] = []; langkah.append("tanpa jalan setapak")
if _uk() > BATAS:
    data["jalan"]["lingkungan"] = []; langkah.append("tanpa jalan lingkungan")
for nd in (4,):
    if _uk() > BATAS:
        for k in VEK:
            if k in data and k not in ("indo", "kalsel"):
                data[k] = _bulat(data[k], nd)
        langkah.append("koordinat %d desimal" % nd)
if langkah:
    data["meta"]["ringkas"] = langkah
    print("dipangkas:", ", ".join(langkah))
s = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
open(os.path.join(OUT, SLUG + ".json"), "w").write(s)
print("ukuran", len(s) / 1e6, "MB")
for k, v in data.items():
    print(k, len(json.dumps(v)) // 1000, "KB")
