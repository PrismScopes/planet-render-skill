# -*- coding: utf-8 -*-
"""经 wsrv.nl 代理取 solarsystemscope 8K 云图/高光/法线（源站有 SG 验证码，直连拿不到）。"""
import io, os, ssl, urllib.request
from PIL import Image
Image.MAX_IMAGE_PIXELS = None

HERE = os.path.dirname(os.path.abspath(__file__)); TEX = os.path.join(HERE, "tex")
CTX = ssl.create_default_context(); CTX.check_hostname=False; CTX.verify_mode=ssl.CERT_NONE
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126 Safari/537.36"
PX = "https://wsrv.nl/?url=www.solarsystemscope.com/textures/download/"

JOBS = [
    ("sss_clouds_8k.jpg",   PX + "8k_earth_clouds.jpg"),
    ("sss_specular_8k.tif", PX + "8k_earth_specular_map.tif"),
    ("sss_normal_8k.tif",   PX + "8k_earth_normal_map.tif"),
]
for name, url in JOBS:
    out = os.path.join(TEX, name)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=300, context=CTX) as r:
            data = r.read()
        open(out, "wb").write(data)
        try:
            im = Image.open(io.BytesIO(data)); print(f"{name:24s} {len(data)/1e6:7.2f} MB  {im.size} {im.mode} {im.format}")
        except Exception as e:
            print(f"{name:24s} {len(data)/1e6:7.2f} MB  decode-fail {e} head={data[:8]!r}")
    except Exception as e:
        print(f"{name:24s} FAIL {type(e).__name__}: {str(e)[:120]}")
