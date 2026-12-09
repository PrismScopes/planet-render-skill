# -*- coding: utf-8 -*-
"""不重建场景，直接改地形起伏倍率。

用法:
    python tune_terrain.py                # 读 config.json 的 dem_exag / bump_strength
    python tune_terrain.py 300 0.85       # 直接给倍率和凹凸强度
"""
import json, os, sys

# 这段代码是在 Blender 的 execute_code 里跑的，没有 __file__，路径必须写死
# HERE 由 mcpx.py 注入（Blender 的 execute_code 命名空间里没有 __file__）
if "HERE" not in globals():
    raise RuntimeError("通过 python scripts/mcpx.py run scripts/tune_terrain.py 运行本脚本")

CFG = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))
UNIT_KM = float(CFG.get("unit_km", 1000.0))

dem_exag = float(sys.argv[1]) if len(sys.argv) > 1 else float(CFG.get("dem_exag", 150.0))
strength = float(sys.argv[2]) if len(sys.argv) > 2 else float(CFG.get("bump_strength", 0.70))
k = dem_exag * (1.0 / UNIT_KM) / 1000.0          # BU / 米

import bpy
mat = bpy.data.materials.get("地球·表面")
if mat is None:
    raise SystemExit("找不到材质「地球·表面」")
nt = mat.node_tree

bump = next((n for n in nt.nodes if n.type == "BUMP"), None)
if bump is None:
    raise SystemExit("找不到 Bump 节点")

knode = None
for n in nt.nodes:
    if n.type != "MATH" or n.operation != "MULTIPLY":
        continue
    b = n.inputs[1].default_value
    if 1e-7 < abs(b) < 1e-2 and n.inputs[0].links:
        knode = n
        break
if knode is None:
    raise SystemExit("找不到倍率节点（喂 Bump.Height 的那个 Multiply）")

old = knode.inputs[1].default_value
knode.inputs[1].default_value = k
bump.inputs["Strength"].default_value = strength
bpy.ops.wm.save_mainfile()

print(f"节点: {knode.name}   {old:.3e} -> {k:.3e} BU/米")
print(f"倍率 dem_exag = {dem_exag:g}   凹凸强度 = {strength:g}")
print(f"等效: 8848 m 的峰给 Bump 的振幅 = {8848 * k:.4f} BU"
      f"（{8848 * k / (6371 * (1.0/UNIT_KM)) * 100:.1f}% 半径；只是法线扰动幅度，不是真实位移）")
print("已保存 planet.blend")
