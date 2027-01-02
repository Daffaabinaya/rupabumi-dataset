"""Citra satelit peta dasar generator: komposit median Sentinel-2 L2A bebas awan (masker SCL) untuk satu kotak.
Sumber: Copernicus Sentinel-2 L2A lewat Microsoft Planetary Computer (STAC, tanpa akun).
Lisensi data Copernicus: bebas, termasuk komersial, wajib atribusi "Contains modified Copernicus Sentinel data".
Pakai: python generator_satelit.py minx miny maxx maxy out.jpg  -> cetak JSON {b, tahun, n}"""
import sys, json, math
import numpy as np
import pystac_client, planetary_computer
from odc.stac import load
from PIL import Image

def _cari(cat, bbox, tanggal, awan):
    it = list(cat.search(collections=["sentinel-2-l2a"], bbox=bbox, datetime=tanggal,
                         query={"eo:cloud_cover": {"lt": awan}}, max_items=400).items())
    # ambil yang paling sedikit awan PER petak MGRS, supaya petak lain di kotak tidak kosong
    per = {}
    for i in sorted(it, key=lambda i: i.properties["eo:cloud_cover"]):
        per.setdefault(i.properties.get("s2:mgrs_tile", "?"), []).append(i)
    return [i for v in per.values() for i in v[:12]]

def _median(items, bbox, res, scl_ok):
    ds = load(items, bands=["B04", "B03", "B02", "SCL"], bbox=bbox, crs="EPSG:4326",
              resolution=res / 111320.0, groupby="solar_day", chunks={"x": 2048, "y": 2048})
    ok = ds.SCL.isin(scl_ok)
    rgb = []
    for b in ["B04", "B03", "B02"]:
        v = ds[b].where(ok).astype("float32"); v = v.where(v > 0)
        rgb.append(v.median("time", skipna=True).compute().values)
    return np.stack(rgb, -1), ds

def buat(minx, miny, maxx, maxy, out, maks_px=1600):
    lebar_m = (maxx - minx) * 111320 * math.cos(math.radians((miny + maxy) / 2))
    tinggi_m = (maxy - miny) * 110574
    res = max(10.0, max(lebar_m, tinggi_m) / maks_px)
    bbox = [minx, miny, maxx, maxy]
    cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1", modifier=planetary_computer.sign_inplace)
    items = _cari(cat, bbox, "2024-01-01/2025-12-31", 60)
    if not items:
        return None
    a, ds = _median(items, bbox, res, [4, 5, 6, 7, 11])
    n = len(items); tahun = "2024-2025"
    kosong = np.isnan(a).any(-1)
    if kosong.mean() > 0.005:
        # tambal celah: rentang lebih panjang, awan lebih longgar
        it2 = _cari(cat, bbox, "2022-01-01/2025-12-31", 90)
        if it2:
            b, _ = _median(it2, bbox, res, [4, 5, 6, 7, 11])
            if b.shape == a.shape:
                a = np.where(kosong[..., None], b, a); n += len(it2); tahun = "2022-2025"
            kosong = np.isnan(a).any(-1)
    a = a - 1000.0
    a = np.clip(a / 2500.0, 0, 1) ** (1 / 1.6)
    a = np.nan_to_num(a, nan=0.0)
    rgb = (a * 255).astype("uint8")
    if kosong.mean() > 0.0005:
        # sisa celah jadi transparan, bukan kotak hitam
        alpha = np.where(kosong, 0, 255).astype("uint8")
        Image.fromarray(np.dstack([rgb, alpha]), "RGBA").save(out, "WEBP", quality=80, method=6)
        mime = "image/webp"
    else:
        Image.fromarray(rgb, "RGB").save(out, "JPEG", quality=82, optimize=True)
        mime = "image/jpeg"
    lat = ds.latitude.values; lon = ds.longitude.values
    return {"b": [float(lon.min()), float(lat.min()), float(lon.max()), float(lat.max())], "tahun": tahun, "n": n,
            "mime": mime, "celah": round(float(kosong.mean()), 4)}

if __name__ == "__main__":
    a = list(map(float, sys.argv[1:5]))
    print(json.dumps(buat(*a, sys.argv[5])))
