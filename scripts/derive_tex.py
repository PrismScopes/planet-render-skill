# -*- coding: utf-8 -*-
"""生成多分辨率派生贴图（VRAM 预算控制用）。"""
import os
from PIL import Image
Image.MAX_IMAGE_PIXELS = None
TEX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tex")

def derive(src, targets):
    sp = os.path.join(TEX, src)
    if not os.path.exists(sp):
        print("missing", src); return
    im = Image.open(sp).convert("RGB")
    for w in targets:
        h = w // 2
        out = os.path.join(TEX, f"{os.path.splitext(src)[0]}_{w}.jpg")
        if os.path.exists(out):
            print("have", os.path.basename(out)); continue
        im.resize((w, h), Image.LANCZOS).save(out, "JPEG", quality=95, subsampling=0)
        print("made", os.path.basename(out), os.path.getsize(out)//1024, "KB")

derive("earth_night_24576.jpg", [8192, 16384])
derive("earth_day_24576.jpg", [16384])
derive("sss_clouds_8k.jpg", [4096])
derive("sss_specular_8k.tif", [4096])
derive("sss_normal_8k.tif", [4096])
