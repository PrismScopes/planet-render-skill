# -*- coding: utf-8 -*-
"""NASA GIBS 分块取图 + 拼接：任意 W x H（8192 的整数倍），默认 24576x12288。

用法:
    python fetch_tex.py                 # 24576x12288 全层
    python fetch_tex.py --w 16384       # 16384x8192
    python fetch_tex.py --layer day     # 只取一层
"""
import argparse, io, math, os, ssl, sys, threading, time
import urllib.request, urllib.parse
import numpy as np
from PIL import Image
Image.MAX_IMAGE_PIXELS = None

HERE = os.path.dirname(os.path.abspath(__file__))
TEX = os.path.join(HERE, "tex")
os.makedirs(TEX, exist_ok=True)

CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
WMS = "https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi"

BW, BH = 8192, 4096          # 单块请求尺寸


def block_url(layer, lon0, lon1, lat0, lat1, fmt="image/png"):
    q = {"SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetMap", "CRS": "EPSG:4326",
         "BBOX": f"{lat0},{lon0},{lat1},{lon1}", "WIDTH": str(BW), "HEIGHT": str(BH),
         "FORMAT": fmt, "LAYERS": layer}
    return WMS + "?" + urllib.parse.urlencode(q)


def fetch(url, tries=3, timeout=600):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
                return r.read()
        except Exception as e:
            last = e
            time.sleep(2 + 3 * i)
    raise last


def build(layer, W, H, outname, fmt="image/png", save_ext="jpg", quality=95):
    cols, rows = W // BW, H // BH
    print(f"[{layer}] {W}x{H}  {cols}x{rows} blocks", flush=True)
    canvas = np.zeros((H, W, 3), dtype=np.uint8)
    done = [0]
    lock = threading.Lock()
    errs = []

    def work(ri, ci):
        lat1 = 90.0 - ri * (180.0 / rows)
        lat0 = 90.0 - (ri + 1) * (180.0 / rows)
        lon0 = -180.0 + ci * (360.0 / cols)
        lon1 = -180.0 + (ci + 1) * (360.0 / cols)
        url = block_url(layer, lon0, lon1, lat0, lat1, fmt)
        t0 = time.time()
        try:
            data = fetch(url)
            im = Image.open(io.BytesIO(data)).convert("RGB")
            if im.size != (BW, BH):
                im = im.resize((BW, BH), Image.LANCZOS)
            canvas[ri * BH:(ri + 1) * BH, ci * BW:(ci + 1) * BW] = np.asarray(im)
            with lock:
                done[0] += 1
                print(f"   block r{ri}c{ci} ok {time.time()-t0:5.1f}s  ({done[0]}/{cols*rows})", flush=True)
        except Exception as e:
            with lock:
                errs.append((ri, ci, str(e)[:120]))
                print(f"   block r{ri}c{ci} FAIL {e}", flush=True)

    ths = []
    for ri in range(rows):
        for ci in range(cols):
            t = threading.Thread(target=work, args=(ri, ci)); t.start(); ths.append(t)
            if len(ths) % 6 == 0:
                for tt in ths[-6:]: tt.join()
    for t in ths: t.join()

    if errs:
        print(f"[{layer}] {len(errs)} blocks failed -> 不落盘: {errs[:3]}", flush=True)
        return None

    out = os.path.join(TEX, outname)
    img = Image.fromarray(canvas, "RGB")
    if save_ext == "png":
        img.save(out, "PNG", compress_level=6)
    else:
        img.save(out, "JPEG", quality=quality, subsampling=0, optimize=True)
    print(f"[{layer}] saved {outname}  {img.size}  {os.path.getsize(out)/1e6:.1f} MB", flush=True)
    return out


LAYERS = {
    "day":    ("BlueMarble_NextGeneration",        "earth_day_{w}.jpg",    "jpg"),
    "night":  ("VIIRS_CityLights_2012",            "earth_night_{w}.jpg",  "jpg"),
    "relief": ("ASTER_GDEM_Greyscale_Shaded_Relief","earth_relief_{w}.jpg","jpg"),
    "mask":   ("OSM_Land_Mask",                    "earth_land_{w}.png",   "png"),
    "cloud":  ("MODIS_Terra_Cloud_Fraction_Day",   "earth_cloud_{w}.png",  "png"),
}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--w", type=int, default=24576)
    ap.add_argument("--layer", default="all")
    a = ap.parse_args()
    W = a.w; H = W // 2
    keys = list(LAYERS) if a.layer == "all" else [a.layer]
    for k in keys:
        layer, name, ext = LAYERS[k]
        build(layer, W, H, name.format(w=W), save_ext=ext)
