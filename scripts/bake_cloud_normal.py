# -*- coding: utf-8 -*-
"""从云图烘焙切线空间法线贴图：云顶起伏由真实梯度决定。"""
import numpy as np, os
from PIL import Image
Image.MAX_IMAGE_PIXELS = None
HERE = os.path.dirname(os.path.abspath(__file__))
TEX = os.path.join(HERE, "tex")

src = Image.open(os.path.join(TEX, "sss_clouds_8k.jpg")).convert("L")
W, H = src.size
print("src", src.size)
h = np.asarray(src, dtype=np.float32) / 255.0

def _blur1d(a, r, axis):
    # 累计和前面补一个 0，窗口 [i, i+2r] 的和 = csp[i+2r+1] - csp[i]，长度严格不变
    shape = [1, 1]; shape[axis] = -1
    pad_width = [(0, 0), (0, 0)]; pad_width[axis] = (r, r)
    pad = np.pad(a, pad_width, mode="edge")
    z = np.zeros([1, 1] if axis == 0 else [1, a.shape[1]], dtype=np.float64)
    cs = np.cumsum(pad, axis=axis, dtype=np.float64)
    csp = np.concatenate([np.zeros_like(np.take(cs, [0], axis=axis)), cs], axis=axis)
    n = a.shape[axis]
    lo = np.take(csp, np.arange(0, n), axis=axis)
    hi = np.take(csp, np.arange(2*r+1, 2*r+1+n), axis=axis)
    return ((hi - lo) / (2*r+1)).astype(np.float32)

def box_blur(a, r, iters=3):
    for _ in range(iters):
        a = _blur1d(a, r, 1)
        a = _blur1d(a, r, 0)
    return a

hb = box_blur(h, 3)                      # 压掉像素噪点
gy, gx = np.gradient(hb)
strength = 26.0
nx = -gx * strength
ny = -gy * strength
nz = np.ones_like(nx)
ln = np.sqrt(nx*nx + ny*ny + nz*nz)
n = np.stack([nx/ln, ny/ln, nz/ln], -1)
out = ((n * 0.5 + 0.5) * 255.0 + 0.5).clip(0, 255).astype(np.uint8)
p = os.path.join(TEX, f"cloud_normal_{W}.png")
Image.fromarray(out).save(p)
print("saved", p, os.path.getsize(p)//1024, "KB",
      "nz range", float(n[...,2].min()), float(n[...,2].max()))
