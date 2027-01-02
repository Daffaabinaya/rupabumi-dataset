"""Citra satelit peta dasar generator: komposit median Sentinel-2 L2A bebas awan (masker SCL) untuk satu kotak.
Sumber: Copernicus Sentinel-2 L2A lewat Microsoft Planetary Computer (STAC, tanpa akun).
Lisensi data Copernicus: bebas, termasuk komersial, wajib atribusi "Contains modified Copernicus Sentinel data".
Pakai: python generator_satelit.py minx miny maxx maxy out.jpg  -> cetak JSON {b, tahun, n}"""
import sys, json, math
import numpy as np
import pystac_client, planetary_computer
from odc.stac import load
from PIL import Image

def buat(minx, miny, maxx, maxy, out, maks_px=1600):
    lebar_m = (maxx - minx) * 111320 * math.cos(math.radians((miny + maxy) / 2))
    tinggi_m = (maxy - miny) * 110574
    res = max(10.0, max(lebar_m, tinggi_m) / maks_px)
    cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1", modifier=planetary_computer.sign_inplace)
    items = list(cat.search(collections=["sentinel-2-l2a"], bbox=[minx, miny, maxx, maxy], datetime="2024-01-01/2025-12-31",
                            query={"eo:cloud_cover": {"lt": 60}}, max_items=200).items())
    items = sorted(items, key=lambda i: i.properties["eo:cloud_cover"])[:30]
    if not items:
        return None
    ds = load(items, bands=["B04", "B03", "B02", "SCL"], bbox=[minx, miny, maxx, maxy], crs="EPSG:4326",
              resolution=res / 111320.0, groupby="solar_day", chunks={"x": 2048, "y": 2048})
    ok = ds.SCL.isin([4, 5, 6, 7, 11])
    rgb = []
    for b in ["B04", "B03", "B02"]:
        v = ds[b].where(ok).astype("float32"); v = v.where(v > 0)
        rgb.append(v.median("time", skipna=True).compute().values)
    a = np.stack(rgb, -1) - 1000.0
    a = np.clip(a / 2500.0, 0, 1) ** (1 / 1.6)
    a = np.nan_to_num(a, nan=0.0)
    Image.fromarray((a * 255).astype("uint8"), "RGB").save(out, quality=82, optimize=True)
    lat = ds.latitude.values; lon = ds.longitude.values
    return {"b": [float(lon.min()), float(lat.min()), float(lon.max()), float(lat.max())], "tahun": "2024-2025", "n": len(items)}

if __name__ == "__main__":
    a = list(map(float, sys.argv[1:5]))
    print(json.dumps(buat(*a, sys.argv[5])))
