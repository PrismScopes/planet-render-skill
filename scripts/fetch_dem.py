# -*- coding: utf-8 -*-
"""全球高程：AWS Terrarium 瓦片 → Web Mercator 拼接 → 等经纬重投影 → 16bit PNG。

编码：px = clamp((h_m + 11000) / 20000, 0, 1) * 65535
还原：h_m = v * 20000 - 11000      （v 是 Blender 里 Non-Color 的 0..1 值）
"""
import io, math, os, ssl, sys, threading, time
import urllib.request
import numpy as np
from PIL import Image
Image.MAX_IMAGE_PIXELS = None

HERE = os.path.dirname(os.path.abspath(__file__)); TEX = os.path.join(HERE, "tex")
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126"
BASE = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium"

Z = int(sys.argv[1]) if len(sys.argv) > 1 else 5
N = 1 << Z
TS = 256
SIDE = N * TS
OUT_W = SIDE                     # 等经纬输出宽 = 墨卡托边长
OUT_H = SIDE // 2

def fetch(z, x, y, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(f"{BASE}/{z}/{x}/{y}.png", headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
                return r.read()
        except Exception:
            if i == tries - 1:
                return None
            time.sleep(1 + i)

def decode(data):
    im = Image.open(io.BytesIO(data)).convert("RGB")
    a = np.asarray(im, dtype=np.float32)
    return a[:, :, 0] * 256.0 + a[:, :, 1] + a[:, :, 2] / 256.0 - 32768.0

print(f"terrarium z{Z}: {N}x{N} = {N*N} tiles -> merc {SIDE}x{SIDE}", flush=True)
merc = np.full((SIDE, SIDE), np.nan, dtype=np.float32)
done = [0]; lock = threading.Lock(); missing = [0]

def work(x, y):
    d = fetch(Z, x, y)
    if d is None:
        with lock: missing[0] += 1
        return
    try:
        h = decode(d)
    except Exception:
        with lock: missing[0] += 1
        return
    merc[y*TS:(y+1)*TS, x*TS:(x+1)*TS] = h
    with lock:
        done[0] += 1
        if done[0] % 200 == 0:
            print(f"  {done[0]}/{N*N}", flush=True)

ths = []
for y in range(N):
    for x in range(N):
        t = threading.Thread(target=work, args=(x, y)); t.start(); ths.append(t)
        if len(ths) % 12 == 0:
            for tt in ths[-12:]: tt.join()
for t in ths: t.join()
print(f"tiles done, missing={missing[0]}", flush=True)

merc = np.nan_to_num(merc, nan=0.0)

# 墨卡托 -> 等经纬
xs = np.arange(OUT_W) + 0.5
lat = 90.0 - 180.0 * (np.arange(OUT_H) + 0.5) / OUT_H
lat_c = np.clip(lat, -85.0, 85.0)
merc_y = (1.0 - np.log(np.tan(np.radians(lat_c)) + 1.0 / np.cos(np.radians(lat_c))) / math.pi) / 2.0
rows = np.clip((merc_y * SIDE).astype(np.int64), 0, SIDE - 1)
cols = np.clip((xs / OUT_W * SIDE).astype(np.int64), 0, SIDE - 1)
equi = merc[np.ix_(rows, cols)]
equi[np.abs(lat) > 85.0] = 0.0

v = np.clip((equi + 11000.0) / 20000.0, 0.0, 1.0)
img = Image.fromarray((v * 65535.0 + 0.5).astype(np.uint16))
out = os.path.join(TEX, f"earth_height_{OUT_W}.png")
img.save(out)
print(f"saved {out}  {img.size}  {os.path.getsize(out)/1e6:.1f} MB  "
      f"h range {equi.min():.0f}..{equi.max():.0f} m", flush=True)
