"""Bangun data peta generator Rupabumi untuk satu provinsi (dijalankan GitHub Actions).
Ambil zip kab/kota dari Drive lewat rclone, buat satu JSON per kab/kota (generator_prep.py),
tambah citra satelit Sentinel-2 (generator_satelit.py), simpan ke OUT_GEN/<kode_prov>/<slug>.json.
Pakai: python generator_bangun.py <kode_prov> [slug_kab ...]"""
import os, sys, json, glob, base64, shutil, zipfile, subprocess, datetime
REMOTE = os.environ.get("REMOTE", "drive:Rupabumi_Dataset")
OUT = os.environ.get("OUT_GEN", "/home/runner/out_gen")
TMP = "/home/runner/gen_tmp"
HERE = os.path.dirname(os.path.abspath(__file__))
TEMA = ["batas_wilayah", "jalan_dan_rel", "sungai_dan_perairan", "penggunaan_lahan_osm", "fasum_dan_poi",
        "tutupan_lahan_esa_worldcover_2021", "dem_copernicus_glo30", "kemiringan_lereng_derajat_persen",
        "penduduk_meta_hrsl_30m", "hillshade", "bangunan"]

ULANG = set(os.environ.get("ULANG", "").split())
PERIKSA = os.environ.get("PERIKSA", "") == "ya"
def perlu_ulang(p, k):
    """bangun ulang bila diminta, file terlalu besar, citra satelit tidak ada, atau citra berlubang hitam"""
    if k in ULANG:
        return True
    if not PERIKSA:
        return False
    if os.path.getsize(p) > 5.2e6:
        return True
    try:
        D = json.load(open(p)); r = D.get("r_sat")
        if not r:
            return True
        import io
        from PIL import Image
        import numpy as np
        im = Image.open(io.BytesIO(base64.b64decode(r["png"].split(",", 1)[1])))
        if im.mode == "RGBA":
            return False
        a = np.asarray(im.convert("RGB")).astype("int16").sum(-1)
        return (a < 6).mean() > 0.01
    except Exception:
        return True

def log(*a): print(datetime.datetime.utcnow().strftime("%H:%M:%S"), *a, flush=True)
def sh(*c): return subprocess.run(c, capture_output=True, text=True)
def lsd(path): return [x.strip("/") for x in sh("rclone", "lsf", path, "--dirs-only").stdout.split() if x.strip("/")]

def ambil(remote_dir, slug, dst, temas):
    os.makedirs(dst, exist_ok=True)
    args = ["rclone", "copy", remote_dir, dst, "--transfers", "6", "--tpslimit", "8"]
    for t in temas: args += ["--include", f"rupabumi_{slug}_{t}.zip"]
    subprocess.run(args)
    for z in glob.glob(os.path.join(dst, "*.zip")):
        d = os.path.join(dst, os.path.basename(z)[:-4])
        with zipfile.ZipFile(z) as f: f.extractall(d)
        os.remove(z)

def main():
    kode = sys.argv[1]; hanya = set(sys.argv[2:])
    prov = next((p for p in lsd(f"{REMOTE}/paket/kabkota") if p.startswith(kode + "_")), None)
    if not prov: log("provinsi tidak ada:", kode); return
    kabs = lsd(f"{REMOTE}/paket/kabkota/{prov}")
    if hanya: kabs = [k for k in kabs if k in hanya]
    log(prov, len(kabs), "kab/kota")
    ks = os.path.join(TMP, "batas_prov"); ne = os.path.join(TMP, "ne")
    if not os.path.isdir(ks):
        for k in lsd(f"{REMOTE}/paket/kabkota/{prov}"):
            ambil(f"{REMOTE}/paket/kabkota/{prov}/{k}", k, os.path.join(ks, k), ["batas_wilayah"])
            # baca() mencari file di folder kab, jadi naikkan isi zip satu tingkat
            for d in glob.glob(os.path.join(ks, k, "rupabumi_*")):
                for f in os.listdir(d): shutil.move(os.path.join(d, f), os.path.join(ks, k, f))
                shutil.rmtree(d, ignore_errors=True)
    if not os.path.isdir(ne):
        os.makedirs(ne); subprocess.run(["rclone", "copy", f"{REMOTE}/paket/global", ne, "--include", "rupabumi_dunia_natural_earth_10m.zip"])
        for z in glob.glob(os.path.join(ne, "*.zip")):
            with zipfile.ZipFile(z) as f: f.extractall(ne)
    od = os.path.join(OUT, kode); os.makedirs(od, exist_ok=True)
    gagal = []
    for k in kabs:
        if os.path.exists(os.path.join(od, k + ".json")) and not perlu_ulang(os.path.join(od, k + ".json"), k): continue
        src = os.path.join(TMP, "kab", k)
        try:
            ambil(f"{REMOTE}/paket/kabkota/{prov}/{k}", k, src, TEMA)
            r = subprocess.run([sys.executable, "-u", os.path.join(HERE, "generator_prep.py"), src, ks, ne, od, k], capture_output=True, text=True, timeout=3600)
            if r.returncode: raise RuntimeError(r.stderr[-1500:])
            p = os.path.join(od, k + ".json"); D = json.load(open(p))
            try:
                sys.path.insert(0, HERE); import generator_satelit as S
                x0, y0, x1, y1 = D["meta"]["bbox"]; dx, dy = (x1 - x0) * .2 + .01, (y1 - y0) * .2 + .01
                jpg = os.path.join(TMP, k + "_sat.jpg")
                info = S.buat(x0 - dx, y0 - dy, x1 + dx, y1 + dy, jpg)
                if info:
                    info["png"] = "data:" + info.pop("mime", "image/jpeg") + ";base64," + base64.b64encode(open(jpg, "rb").read()).decode()
                    D["r_sat"] = info
            except Exception as e:
                log("satelit gagal", k, str(e)[-400:].replace("\n", " | "))
            json.dump(D, open(p, "w"), separators=(",", ":"), ensure_ascii=False)
            log("ok", k, round(os.path.getsize(p) / 1e6, 2), "MB", "|".join(D["meta"].get("ringkas", [])), "celah_satelit=%s" % (D.get("r_sat") or {}).get("celah", "-"))
        except Exception as e:
            gagal.append(k); log("GAGAL", k, str(e)[-1200:].replace("\n", " | "))
        finally:
            shutil.rmtree(src, ignore_errors=True)
    json.dump({"prov": prov, "kab": sorted(os.path.basename(f)[:-5] for f in glob.glob(os.path.join(od, "*.json")) if not f.endswith("_indeks.json")), "gagal": gagal},
              open(os.path.join(od, "_indeks.json"), "w"))
    log("selesai", prov, "gagal:", gagal)

if __name__ == "__main__":
    main()
