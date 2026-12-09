# -*- coding: utf-8 -*-
"""星球场景构建器 v2 —— 解析式大气壳 + 表面 alpha 云层。
尺度 1 BU = 1 km；R=6371；太阳角直径 0.53°；大气可视化高度 ~80 km。
"""
import bpy, bmesh, json, math, os
import numpy as np
from mathutils import Vector

# HERE 由 mcpx.py 注入（Blender 的 execute_code 命名空间里没有 __file__）
if "HERE" not in globals():
    raise RuntimeError("通过 python scripts/mcpx.py run scripts/build_planet.py 运行本脚本")

TEX = os.path.join(HERE, "tex"); OUT = os.path.join(HERE, "out")
os.makedirs(OUT, exist_ok=True)
CFG = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))

# 全局单位：1 BU = unit_km 公里（默认 1000，即地球半径 6.371 BU，
# 这样视口默认 clip_end=1000 就能看全整颗球，不会再出现灰屏）
UNIT_KM = float(CFG.get("unit_km", 1000.0))
S = 1.0 / UNIT_KM
def L(km):
    return km * S

R = L(6371.0)
ATM_R = R + L(CFG.get("atm_height", 80.0))

def log(*a): print("[planet]", *a, flush=True)

def wipe():
    for ob in list(bpy.data.objects): bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras,
                 bpy.data.images, bpy.data.node_groups, bpy.data.worlds):
        for x in list(coll):
            try: coll.remove(x)
            except Exception: pass

wipe()
for c in bpy.data.collections:
    if c.name == "Collection":
        c.name = "地球场景"

def load_tex(fname, cs="sRGB", cn=None):
    img = bpy.data.images.load(os.path.join(TEX, fname), check_existing=True)
    img.colorspace_settings.name = cs
    if cn:
        img.name = cn
    w, h = img.size
    log(f"tex {fname} {w}x{h} {cs} VRAM~{w*h*16/1e9:.2f}GB")
    return img

DAY = load_tex(CFG["day_tex"], "sRGB", "贴图·地球昼面")
NIGHT = load_tex(CFG["night_tex"], "sRGB", "贴图·城市灯光")
SPEC = load_tex(CFG["spec_tex"], "Non-Color", "贴图·海陆遮罩")
HEIGHT = load_tex(CFG["height_tex"], "Non-Color", "贴图·高程")
CLOUD = load_tex(CFG["cloud_tex"], "Non-Color", "贴图·云图")
CLOUDNM = load_tex(CFG.get("cloud_normal_tex", "cloud_normal_8192.png"), "Non-Color", "贴图·云法线")

# ---------------------------------------------------------------- 工具
class NT:
    def __init__(self, mat): 
        self.nt = mat.node_tree; self.nt.nodes.clear(); self.x = -1800
    def node(self, t, loc, **kw):
        n = self.nt.nodes.new(t); n.location = loc
        for k, v in kw.items(): setattr(n, k, v)
        return n
    def math(self, op, loc, a=None, b=None):
        n = self.node("ShaderNodeMath", loc); n.operation = op
        if a is not None: n.inputs[0].default_value = a
        if b is not None: n.inputs[1].default_value = b
        return n
    def vmath(self, op, loc, b=None):
        n = self.node("ShaderNodeVectorMath", loc); n.operation = op
        if b is not None: n.inputs[1].default_value = b
        return n
    def link(self, a, b): self.nt.links.new(a, b)

def uv_sphere(name, radius, segs, rings):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segs, ring_count=rings, radius=radius)
    ob = bpy.context.active_object
    ob.name = name; ob.data.name = name
    ob.data.polygons.foreach_set("use_smooth", [True] * len(ob.data.polygons)); ob.data.update()
    return ob

def uv_chain(T, su, ou, sv, ov):
    tc = T.node("ShaderNodeTexCoord", (-1700, 0))
    sep = T.node("ShaderNodeSeparateXYZ", (-1520, 0)); T.link(tc.outputs["UV"], sep.inputs[0])
    mu = T.math("MULTIPLY", (-1330, 130), b=su); T.link(sep.outputs["X"], mu.inputs[0])
    au = T.math("ADD", (-1170, 130), b=ou); T.link(mu.outputs[0], au.inputs[0])
    mv = T.math("MULTIPLY", (-1330, -130), b=sv); T.link(sep.outputs["Y"], mv.inputs[0])
    av = T.math("ADD", (-1170, -130), b=ov); T.link(mv.outputs[0], av.inputs[0])
    cmb = T.node("ShaderNodeCombineXYZ", (-990, 0))
    T.link(au.outputs[0], cmb.inputs["X"]); T.link(av.outputs[0], cmb.inputs["Y"])
    return cmb.outputs[0]

def fit_uv(ob):
    me = ob.data; uvl = me.uv_layers.active.data
    n = len(me.loops); step = max(1, n // 4000); pts = []
    for i in range(0, n, step):
        v = me.vertices[me.loops[i].vertex_index].co.normalized()
        lat = math.degrees(math.asin(max(-1.0, min(1.0, v.z))))
        if abs(lat) > 78: continue
        lon = math.degrees(math.atan2(v.y, v.x))
        pts.append(((lon + 180) / 360, (lat + 90) / 180, uvl[i].uv[0], uvl[i].uv[1]))
    p = np.array(pts); best = None
    for su in (1.0, -1.0):
        for sv in (1.0, -1.0):
            ou = float(np.median((p[:, 2] - su * p[:, 0] + 0.5) % 1.0 - 0.5))
            ov = float(np.median(p[:, 3] - sv * p[:, 1]))
            err = float(np.abs(((p[:, 2] - su * p[:, 0] - ou) + 0.5) % 1.0 - 0.5).mean()
                        + np.abs(p[:, 3] - sv * p[:, 1] - ov).mean())
            if best is None or err < best[0]: best = (err, su, ou, sv, ov)
    err, su, ou, sv, ov = best
    log(f"UV fit su={su:+.0f} ou={ou:+.4f} sv={sv:+.0f} ov={ov:+.4f} resid={err:.5f}")
    return su, ou, sv, ov

def mkmat(name):
    m = bpy.data.materials.new(name); m.use_nodes = True; return m

SUN_DIR = Vector((math.cos(math.radians(CFG["sun_lat"])) * math.cos(math.radians(CFG["sun_lon"])),
                  math.cos(math.radians(CFG["sun_lat"])) * math.sin(math.radians(CFG["sun_lon"])),
                  math.sin(math.radians(CFG["sun_lat"])))).normalized()
CAM_DIR = Vector((math.cos(math.radians(CFG["cam_lat"])) * math.cos(math.radians(CFG["cam_lon"])),
                  math.cos(math.radians(CFG["cam_lat"])) * math.sin(math.radians(CFG["cam_lon"])),
                  math.sin(math.radians(CFG["cam_lat"])))).normalized()
log("phase", round(math.degrees(CAM_DIR.angle(SUN_DIR)), 2), "deg")

# ---- 昼夜总控空物体：旋转它 = 太阳绕地球转，材质里的昼夜遮罩同步跟随 ----
# 约定：空物体局部 +Z 指向太阳。着色器里 dot(normalize(TexCoord.Object(ctrl)), Z)
# 恰好等于 dot(表面法线, 世界太阳方向)，所以不需要把方向烘成常量。
# 昼夜总控：地球不动，太阳绕地球转。
# 空物体初值归零，只放开 Z 轴（绕世界极轴转 = 当地时间推进），X/Y 锁死。
ctrl = bpy.data.objects.new("昼夜控制", None)
ctrl.empty_display_type = "CIRCLE"
ctrl.empty_display_size = R * 0.5
ctrl.rotation_mode = "XYZ"
ctrl.rotation_euler = (0.0, 0.0, 0.0)
ctrl.lock_rotation = (True, True, False)
bpy.context.collection.objects.link(ctrl)
log("昼夜控制：仅 Z 轴可转（其余已锁）")

def sun_dot(T, loc):
    """标量 dot(方位单位向量, 世界太阳方向)，由空物体旋转实时算出。

    关键（之前的 bug 就在这）：TexCoord.Object(ctrl) 给出 P_e = Rᵀ·P，
    归一化得 Rᵀû。要的是 dot(û, R·SUN_DIR)，所以必须把它跟【常量 SUN_DIR】
    点乘，而不是跟法线点乘。
        dot(Rᵀû, SUN_DIR) = dot(û, R·SUN_DIR) = dot(法线, 世界太阳方向)
    """
    tc = T.node("ShaderNodeTexCoord", loc); tc.object = ctrl
    nz = T.vmath("NORMALIZE", (loc[0] + 220, loc[1] - 60))
    T.link(tc.outputs["Object"], nz.inputs[0])
    sv = T.node("ShaderNodeCombineXYZ", (loc[0] + 220, loc[1] + 110))
    sv.inputs[0].default_value = SUN_DIR.x
    sv.inputs[1].default_value = SUN_DIR.y
    sv.inputs[2].default_value = SUN_DIR.z
    dp = T.vmath("DOT_PRODUCT", (loc[0] + 430, loc[1]))
    T.link(nz.outputs[0], dp.inputs[0])
    T.link(sv.outputs[0], dp.inputs[1])
    return dp.outputs["Value"]

# ================================================== 地表
earth = uv_sphere("地球", R, CFG["segs"], CFG["rings"])
UVF = fit_uv(earth)
mat = mkmat("地球·表面"); T = NT(mat)
VEC = uv_chain(T, *UVF)

def tex(T, img, loc):
    n = T.node("ShaderNodeTexImage", loc); n.image = img; n.extension = "REPEAT"; n.interpolation = "Linear"
    T.link(VEC, n.inputs["Vector"]); return n

t_day, t_night, t_spec = tex(T, DAY, (-700, 460)), tex(T, NIGHT, (-700, 120)), tex(T, SPEC, (-700, -220))
bsdf = T.node("ShaderNodeBsdfPrincipled", (350, 250))
outn = T.node("ShaderNodeOutputMaterial", (700, 250))
T.link(bsdf.outputs[0], outn.inputs["Surface"])
hs = T.node("ShaderNodeHueSaturation", (-420, 460))
hs.inputs["Saturation"].default_value = CFG.get("day_sat", 0.94)
T.link(t_day.outputs["Color"], hs.inputs["Color"])
T.link(hs.outputs["Color"], bsdf.inputs["Base Color"])
for k, v in (("Specular IOR Level", 0.55), ("IOR", 1.45)):
    if k in bsdf.inputs: bsdf.inputs[k].default_value = v

# 海陆粗糙度
bw = T.node("ShaderNodeRGBToBW", (-450, -220)); T.link(t_spec.outputs["Color"], bw.inputs[0])
rm = T.math("MULTIPLY", (-250, -260), b=CFG["ocean_rough"] - CFG["land_rough"]); T.link(bw.outputs[0], rm.inputs[0])
ra = T.math("ADD", (-70, -260), b=CFG["land_rough"]); T.link(rm.outputs[0], ra.inputs[0])
T.link(ra.outputs[0], bsdf.inputs["Roughness"])

# 夜面城市灯光
geo = T.node("ShaderNodeNewGeometry", (-700, 120))
DOTV = sun_dot(T, (-1300, 380))
mr = T.node("ShaderNodeMapRange", (-300, 120)); mr.clamp = True
mr.inputs["From Min"].default_value = 0.10; mr.inputs["From Max"].default_value = -0.12
mr.inputs["To Min"].default_value = 0.0;    mr.inputs["To Max"].default_value = 1.0
T.link(DOTV, mr.inputs["Value"])
es = T.math("MULTIPLY", (-80, 60), b=CFG["night_strength"]); T.link(mr.outputs["Result"], es.inputs[0])
T.link(t_night.outputs["Color"], bsdf.inputs["Emission Color"])
T.link(es.outputs[0], bsdf.inputs["Emission Strength"])
# 暮线（终止线）暖色散射
tw = T.math("MULTIPLY", (-300, -560)); T.link(DOTV, tw.inputs[0]); T.link(DOTV, tw.inputs[1])
twm = T.math("MULTIPLY", (-140, -560), b=-1.0 / (CFG.get("twilight_w", 0.35) ** 2)); T.link(tw.outputs[0], twm.inputs[0])
twe = T.math("POWER", (20, -560), a=2.718281828459045); T.link(twm.outputs[0], twe.inputs[1])
twk = T.math("MULTIPLY", (180, -560), b=CFG.get("twilight_k", 0.0)); T.link(twe.outputs[0], twk.inputs[0])
twc = T.node("ShaderNodeVectorMath", (340, -560)); twc.operation = "SCALE"
T.link(twk.outputs[0], twc.inputs["Scale"])
twc.inputs[0].default_value = (1.0, 0.42, 0.18)
# ---- 地形起伏：真实高程 -> 凹凸法线（只作用于陆地）
t_h = tex(T, HEIGHT, (-700, -880))
h0 = T.math("MULTIPLY", (-450, -880), b=20000.0); T.link(t_h.outputs["Color"], h0.inputs[0])
h1 = T.math("SUBTRACT", (-290, -880), a=None); T.link(h0.outputs[0], h1.inputs[0]); h1.inputs[1].default_value = 11000.0
h2 = T.math("MAXIMUM", (-130, -880), b=0.0); T.link(h1.outputs[0], h2.inputs[0])
land = T.math("SUBTRACT", (-290, -700), a=1.0); T.link(bw.outputs[0], land.inputs[1])
h3 = T.math("MULTIPLY", (30, -880)); T.link(h2.outputs[0], h3.inputs[0]); T.link(land.outputs[0], h3.inputs[1])
K_BU_PER_M = CFG.get("dem_exag", 14.0) * S / 1000.0
h4 = T.math("MULTIPLY", (190, -880), b=K_BU_PER_M); T.link(h3.outputs[0], h4.inputs[0])
bump = T.node("ShaderNodeBump", (190, -620))
if "Distance" in bump.inputs: bump.inputs["Distance"].default_value = 1.0
bump.inputs["Strength"].default_value = CFG.get("bump_strength", 0.45)
T.link(h4.outputs[0], bump.inputs["Height"])
T.link(bump.outputs["Normal"], bsdf.inputs["Normal"])
log(f"terrain bump: dem_exag={CFG.get('dem_exag', 14.0)} k={K_BU_PER_M:.3e} BU/m strength={CFG.get('bump_strength', 0.45)}")

earth.data.materials.append(mat)
log("earth faces", len(earth.data.polygons))

# ================================================== 云层（表面 alpha，双层视差）
def cloud_layer(name, radius, segs, rings, uvoff, strength, rough, tint, use_normal=False, disp_km=0.0):
    """云面：alpha 壳 + SSS + 【真实位移】+ 凹凸。
    位移让边缘轮廓真的起伏（读成厚度），凹凸只负责表面明暗。"""
    ob = uv_sphere(name, radius, segs, rings)
    f = fit_uv(ob)
    m = mkmat(name + "·材质"); TT = NT(m)
    tc = TT.node("ShaderNodeTexCoord", (-1700, 0))
    sep = TT.node("ShaderNodeSeparateXYZ", (-1520, 0)); TT.link(tc.outputs["UV"], sep.inputs[0])
    mu = TT.math("MULTIPLY", (-1330, 130), b=f[0]); TT.link(sep.outputs["X"], mu.inputs[0])
    au = TT.math("ADD", (-1170, 130), b=f[1] + uvoff[0]); TT.link(mu.outputs[0], au.inputs[0])
    mv = TT.math("MULTIPLY", (-1330, -130), b=f[2]); TT.link(sep.outputs["Y"], mv.inputs[0])
    av = TT.math("ADD", (-1170, -130), b=f[3] + uvoff[1]); TT.link(mv.outputs[0], av.inputs[0])
    cmb = TT.node("ShaderNodeCombineXYZ", (-990, 0))
    TT.link(au.outputs[0], cmb.inputs["X"]); TT.link(av.outputs[0], cmb.inputs["Y"])

    tn = TT.node("ShaderNodeTexImage", (-760, 200)); tn.image = CLOUD
    tn.extension = "REPEAT"; tn.interpolation = "Linear"
    TT.link(cmb.outputs[0], tn.inputs["Vector"])
    g = TT.node("ShaderNodeRGBToBW", (-520, 200)); TT.link(tn.outputs["Color"], g.inputs[0])

    TH = CFG.get("cloud_thresh", 0.12)
    a1 = TT.math("SUBTRACT", (-340, 200), b=TH); TT.link(g.outputs[0], a1.inputs[0])
    a2 = TT.math("MAXIMUM", (-180, 200), b=0.0); TT.link(a1.outputs[0], a2.inputs[0])
    a3 = TT.math("DIVIDE", (-20, 200), b=max(1e-3, 0.92 - TH)); TT.link(a2.outputs[0], a3.inputs[0])
    a4 = TT.math("POWER", (140, 200), b=CFG.get("cloud_soft", 0.72)); TT.link(a3.outputs[0], a4.inputs[0])
    a5 = TT.math("MINIMUM", (300, 200), b=1.0); TT.link(a4.outputs[0], a5.inputs[0])
    am = TT.math("MULTIPLY", (460, 200), b=strength); TT.link(a5.outputs[0], am.inputs[0])

    base = TT.node("ShaderNodeCombineXYZ", (300, -260))
    for i, c in enumerate(tint): base.inputs[i].default_value = c
    diff = TT.node("ShaderNodeCombineXYZ", (300, -420))
    for i, c in enumerate((1.0 - tint[0], 1.0 - tint[1], 1.0 - tint[2])):
        diff.inputs[i].default_value = c
    boost = TT.node("ShaderNodeVectorMath", (480, -420)); boost.operation = "SCALE"
    TT.link(am.outputs[0], boost.inputs["Scale"]); TT.link(diff.outputs[0], boost.inputs[0])
    col = TT.node("ShaderNodeVectorMath", (660, -340)); col.operation = "ADD"
    TT.link(base.outputs[0], col.inputs[0]); TT.link(boost.outputs[0], col.inputs[1])

    sss = TT.node("ShaderNodeSubsurfaceScattering", (900, 300))
    sss.inputs["Radius"].default_value = (1.0, 1.0, 1.0)
    sss.inputs["Scale"].default_value = CFG.get("cloud_sss_scale", 0.35)
    sss.inputs["Roughness"].default_value = rough
    try: sss.inputs["Weight"].default_value = 1.0
    except Exception: pass
    TT.link(col.outputs[0], sss.inputs["Color"])

    if use_normal:
        nmt = TT.node("ShaderNodeTexImage", (-760, -420)); nmt.image = CLOUDNM
        nmt.extension = "REPEAT"; nmt.interpolation = "Linear"
        TT.link(cmb.outputs[0], nmt.inputs["Vector"])
        nm = TT.node("ShaderNodeNormalMap", (700, -420)); nm.space = "TANGENT"
        nm.inputs["Strength"].default_value = CFG.get("cloud_normal_strength", 1.0)
        TT.link(nmt.outputs["Color"], nm.inputs["Color"])
        TT.link(nm.outputs["Normal"], sss.inputs["Normal"])
    else:
        bump = TT.node("ShaderNodeBump", (700, -300))
        bump.inputs["Strength"].default_value = CFG.get("cloud_bump_strength", 0.35)
        try: bump.inputs["Distance"].default_value = L(CFG.get("cloud_bump_km", 6.0))
        except Exception: pass
        TT.link(am.outputs[0], bump.inputs["Height"])
        TT.link(bump.outputs["Normal"], sss.inputs["Normal"])

    tr = TT.node("ShaderNodeBsdfTransparent", (900, 40))
    mix = TT.node("ShaderNodeMixShader", (1140, 200))
    TT.link(am.outputs[0], mix.inputs["Fac"])
    TT.link(tr.outputs[0], mix.inputs[1])
    TT.link(sss.outputs[0], mix.inputs[2])
    o = TT.node("ShaderNodeOutputMaterial", (1360, 200)); TT.link(mix.outputs[0], o.inputs["Surface"])

    if disp_km > 0:
        dsp = TT.node("ShaderNodeDisplacement", (1140, -260))
        dsp.inputs["Midlevel"].default_value = CFG.get("cloud_disp_mid", 0.30)
        dsp.inputs["Scale"].default_value = L(disp_km)
        TT.link(am.outputs[0], dsp.inputs["Height"])
        TT.link(dsp.outputs[0], o.inputs["Displacement"])
        # Blender 5：位移方式挂在 Material 上（不再是 m.cycles）
        m.displacement_method = "BOTH"
        try:
            m.max_vertex_displacement = L(max(8.0, disp_km * 3.0))
        except Exception as ex:
            log("max_vertex_displacement 跳过:", type(ex).__name__)
    m.blend_method = "BLEND"
    ob.data.materials.append(m)
    return ob

# 三层：高度夸大 + 逐层位移 —— 叠起来在边缘形成有起伏的云带
_LAYERS = CFG.get("cloud_layers", [
    [78.0, 0.92, (0.86, 0.90, 0.96), False, 16.0],
    [60.0, 0.70, (0.74, 0.79, 0.88), False, 12.0],
    [42.0, 0.45, (0.58, 0.64, 0.75), False, 8.0],
])
_clouds = []
for idx, ent in enumerate(_LAYERS):
    alt, alp, tint, usen, dkm = ent
    _clouds.append(cloud_layer(
        f"云层{idx+1}", R + L(alt), 1024, 512,
        (0.0006 * idx, 0.0004 * idx), alp, 0.88, tuple(tint), usen, dkm))
log("clouds built")

# ================================================== 大气（解析式发光壳）
def airmass_chain(A, R_atm, H_scale, loc0):
    """按碰撞参数算穿出大气的弦长：L = 2*sqrt(Ra^2-b^2) - 2*sqrt(R^2-b^2)，再乘标高密度。"""
    g = A.node("ShaderNodeNewGeometry", (loc0[0], loc0[1]))
    rl = A.vmath("LENGTH", (loc0[0] + 180, loc0[1]))
    A.link(g.outputs["Position"], rl.inputs[0])
    dd = A.vmath("DOT_PRODUCT", (loc0[0] + 180, loc0[1] - 200))
    A.link(g.outputs["Normal"], dd.inputs[0]); A.link(g.outputs["Incoming"], dd.inputs[1])
    muc = A.math("MAXIMUM", (loc0[0] + 360, loc0[1] - 200), b=0.0); A.link(dd.outputs["Value"], muc.inputs[0])
    m2 = A.math("MULTIPLY", (loc0[0] + 520, loc0[1] - 200)); A.link(muc.outputs[0], m2.inputs[0]); A.link(muc.outputs[0], m2.inputs[1])
    s2 = A.math("SUBTRACT", (loc0[0] + 680, loc0[1] - 200), a=1.0); A.link(m2.outputs[0], s2.inputs[1])
    s2c = A.math("MAXIMUM", (loc0[0] + 840, loc0[1] - 200), b=0.0); A.link(s2.outputs[0], s2c.inputs[0])
    rr = A.math("MULTIPLY", (loc0[0] + 360, loc0[1])); A.link(rl.outputs["Value"], rr.inputs[0]); A.link(rl.outputs["Value"], rr.inputs[1])
    b2 = A.math("MULTIPLY", (loc0[0] + 1000, loc0[1] - 100)); A.link(rr.outputs[0], b2.inputs[0]); A.link(s2c.outputs[0], b2.inputs[1])
    b = A.math("SQRT", (loc0[0] + 1160, loc0[1] - 100)); A.link(b2.outputs[0], b.inputs[0])
    # term1 = 2*sqrt(max(Ra^2-b2,0))
    t1a = A.math("SUBTRACT", (loc0[0] + 1160, loc0[1] + 60), a=R_atm * R_atm); A.link(b2.outputs[0], t1a.inputs[1])
    t1b = A.math("MAXIMUM", (loc0[0] + 1320, loc0[1] + 60), b=0.0); A.link(t1a.outputs[0], t1b.inputs[0])
    t1c = A.math("SQRT", (loc0[0] + 1480, loc0[1] + 60)); A.link(t1b.outputs[0], t1c.inputs[0])
    t1 = A.math("MULTIPLY", (loc0[0] + 1640, loc0[1] + 60), b=2.0); A.link(t1c.outputs[0], t1.inputs[0])
    t2a = A.math("SUBTRACT", (loc0[0] + 1160, loc0[1] + 220), a=R * R); A.link(b2.outputs[0], t2a.inputs[1])
    t2b = A.math("MAXIMUM", (loc0[0] + 1320, loc0[1] + 220), b=0.0); A.link(t2a.outputs[0], t2b.inputs[0])
    t2c = A.math("SQRT", (loc0[0] + 1480, loc0[1] + 220)); A.link(t2b.outputs[0], t2c.inputs[0])
    t2 = A.math("MULTIPLY", (loc0[0] + 1640, loc0[1] + 220), b=2.0); A.link(t2c.outputs[0], t2.inputs[0])
    Lr = A.math("SUBTRACT", (loc0[0] + 1800, loc0[1] + 140)); A.link(t1.outputs[0], Lr.inputs[0]); A.link(t2.outputs[0], Lr.inputs[1])
    Lc = A.math("MAXIMUM", (loc0[0] + 1960, loc0[1] + 140), b=0.0); A.link(Lr.outputs[0], Lc.inputs[0])
    Ln = A.math("DIVIDE", (loc0[0] + 2120, loc0[1] + 140), b=2.0 * R_atm); A.link(Lc.outputs[0], Ln.inputs[0])
    # 密度：exp(-max(b-R,0)/H)
    hs = A.math("SUBTRACT", (loc0[0] + 1320, loc0[1] - 100), a=0.0)
    A.link(b.outputs[0], hs.inputs[0]); hs.inputs[1].default_value = R
    hc = A.math("MAXIMUM", (loc0[0] + 1480, loc0[1] - 100), b=0.0); A.link(hs.outputs[0], hc.inputs[0])
    hd = A.math("DIVIDE", (loc0[0] + 1640, loc0[1] - 100), b=H_scale); A.link(hc.outputs[0], hd.inputs[0])
    hn = A.math("MULTIPLY", (loc0[0] + 1800, loc0[1] - 100), b=-1.0); A.link(hd.outputs[0], hn.inputs[0])
    de = A.math("POWER", (loc0[0] + 1960, loc0[1] - 100), a=2.718281828459045); A.link(hn.outputs[0], de.inputs[1])
    w = A.math("MULTIPLY", (loc0[0] + 2280, loc0[1]), a=None) if False else A.math("MULTIPLY", (loc0[0] + 2280, loc0[1]))
    A.link(Ln.outputs[0], w.inputs[0]); A.link(de.outputs[0], w.inputs[1])
    return w.outputs[0], g

def atmos_layer(name, R_atm, k, power, H_scale, tint, sunlo, sunhi, gain, band=None, bandk=1.0):
    ob = uv_sphere(name, R_atm, 256, 128)
    m = mkmat(name + "·材质"); A = NT(m)
    w, g = airmass_chain(A, R_atm, H_scale, (-2600, 200))
    wp = A.math("POWER", (-200, 200), b=power); A.link(w, wp.inputs[0])
    wk = A.math("MULTIPLY", (-40, 200), b=k); A.link(wp.outputs[0], wk.inputs[0])
    DSV = sun_dot(A, (-1250, -560))
    sm = A.node("ShaderNodeMapRange", (-220, -420)); sm.clamp = True
    sm.inputs["From Min"].default_value = sunlo
    sm.inputs["From Max"].default_value = sunhi
    sm.inputs["To Min"].default_value = 0.0
    sm.inputs["To Max"].default_value = 1.0
    A.link(DSV, sm.inputs["Value"])
    src = wk
    if band is not None:
        c, sg = band
        b1 = A.math("SUBTRACT", (-220, -640)); A.link(DSV, b1.inputs[0]); b1.inputs[1].default_value = c
        b2 = A.math("DIVIDE", (-60, -640), b=sg); A.link(b1.outputs[0], b2.inputs[0])
        b3 = A.math("MULTIPLY", (100, -640)); A.link(b2.outputs[0], b3.inputs[0]); A.link(b2.outputs[0], b3.inputs[1])
        b4 = A.math("MULTIPLY", (260, -640), b=-1.0); A.link(b3.outputs[0], b4.inputs[0])
        b5 = A.math("POWER", (420, -640), a=2.718281828459045); A.link(b4.outputs[0], b5.inputs[1])
        b6 = A.math("MULTIPLY", (580, -640), b=bandk); A.link(b5.outputs[0], b6.inputs[0])
        b7 = A.math("MULTIPLY", (740, 200)); A.link(wk.outputs[0], b7.inputs[0]); A.link(b6.outputs[0], b7.inputs[1])
        src = b7
    lit = A.math("MULTIPLY", (120, 200)); A.link(src.outputs[0], lit.inputs[0]); A.link(sm.outputs["Result"], lit.inputs[1])
    fc = A.math("MINIMUM", (280, 200), b=1.0); A.link(lit.outputs[0], fc.inputs[0])
    fmax = A.math("MAXIMUM", (280, 60), b=0.0); A.link(fc.outputs[0], fmax.inputs[0])
    tr = A.node("ShaderNodeBsdfTransparent", (440, 320))
    em = A.node("ShaderNodeEmission", (440, 80))
    em.inputs["Color"].default_value = (tint[0], tint[1], tint[2], 1.0)
    em.inputs["Strength"].default_value = gain
    mix = A.node("ShaderNodeMixShader", (660, 200))
    A.link(fmax.outputs[0], mix.inputs["Fac"])
    A.link(tr.outputs[0], mix.inputs[1])
    A.link(em.outputs[0], mix.inputs[2])
    o = A.node("ShaderNodeOutputMaterial", (860, 200))
    A.link(mix.outputs[0], o.inputs["Surface"])
    m.blend_method = "BLEND"
    ob.data.materials.append(m)
    ob.visible_shadow = False
    return ob

ATMH = L(CFG.get("atm_height", 250.0))
a1 = atmos_layer("大气·宽晕", R + ATMH, CFG["atm_k1"], CFG.get("atm_pow1", 1.5), L(CFG.get("atm_H", 30.0)), (0.26, 0.50, 1.0), -0.02, 0.30, 1.0)
a2 = atmos_layer("大气·亮芯", R + ATMH * 0.40, CFG["atm_k2"], CFG.get("atm_pow2", 4.0), L(CFG.get("atm_H", 30.0)) * 0.55, (0.80, 0.90, 1.0), -0.05, 0.24, 1.0)
a3 = atmos_layer("大气·暮线", R + ATMH * 0.70, CFG.get("tw_k", 1.0), 1.2, L(CFG.get("atm_H", 30.0)) * 0.9,
                 (1.0, 0.40, 0.14), -1.2, -0.95,
                 CFG.get("tw_gain", 1.0), band=(CFG.get("tw_center", 0.02), CFG.get("tw_width", 0.20)))
log("atmosphere built")

# ================================================== 光与相机
sd = bpy.data.lights.new("太阳·光", "SUN"); sd.energy = CFG["sun_energy"]; sd.angle = math.radians(0.53)
sun = bpy.data.objects.new("太阳", sd); bpy.context.collection.objects.link(sun)
sun.parent = ctrl
sun.location = SUN_DIR * L(200000.0)                       # 空物体局部坐标
sun.rotation_euler = SUN_DIR.to_track_quat("Z", "Y").to_euler()   # 灯 -Z 指回地心

cd = bpy.data.cameras.new("相机·数据"); cd.lens = 50.0; cd.sensor_width = 36.0
cd.clip_start = L(10.0); cd.clip_end = L(2000000.0)
cam = bpy.data.objects.new("相机", cd); bpy.context.collection.objects.link(cam)
aspect = CFG["res_x"] / CFG["res_y"]
vfov = 2 * math.atan((cd.sensor_width / aspect) / (2 * cd.lens))
half = math.atan(CFG["cam_dist_frac"] * math.tan(vfov / 2))
dist = R / math.sin(half)
cam.location = CAM_DIR * dist
cam.rotation_euler = (-CAM_DIR).to_track_quat("-Z", "Y").to_euler()
bpy.context.scene.camera = cam
log(f"camera dist={dist/S/1000:.1f}e3 km   R={R:.3f} BU")

# ================================================== 星空
def make_stars(w=8192, h=4096, n=42000, seed=7):
    rng = np.random.default_rng(seed)
    img = np.zeros((h, w, 3), np.float32)
    yy, xx = np.mgrid[0:h, 0:w]
    lat = (yy / h - 0.5) * math.pi; lon = (xx / w - 0.5) * 2 * math.pi
    band = np.exp(-((np.sin(lat) * 0.9 - np.cos(lat) * np.sin(lon) * 0.35 - 0.05) ** 2) / (2 * 0.16 ** 2))
    clump = 0.5 + 0.5 * np.sin(lon * 7.0 + 1.3) * np.sin(lat * 11.0)
    img += (band * (0.35 + 0.65 * clump))[..., None] * np.array([0.016, 0.018, 0.026], np.float32)
    ys = rng.integers(0, h, n); xs = rng.integers(0, w, n)
    mag = rng.power(3.4, n) + 0.02
    tp = rng.normal(0, 1, n)
    col = np.stack([1.0 + 0.10 * tp, 1.0 + 0.02 * tp, 1.0 - 0.12 * tp], 1).clip(0.55, 1.3)
    for i in range(n):
        y, x = int(ys[i]), int(xs[i]); c = col[i] * mag[i]
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                img[(y + dy) % h, (x + dx) % w] += c * (1.0 if dy == dx == 0 else 0.30)
    return np.clip(img, 0, 1)

if CFG.get("stars", True):
    sp = os.path.join(OUT, "stars.png")
    arr = make_stars()
    im = bpy.data.images.new("贴图·星空", 8192, 4096, alpha=False)
    rgba = np.ones((4096, 8192, 4), np.float32); rgba[..., :3] = arr
    im.pixels.foreach_set(rgba.ravel())
    im.filepath_raw = sp; im.file_format = "PNG"; im.save()
    bpy.data.images.remove(im)
    env = bpy.data.images.load(sp, check_existing=True); env.colorspace_settings.name = "sRGB"
    env.name = "贴图·星空"
    world = bpy.data.worlds.new("深空"); bpy.context.scene.world = world
    world.use_nodes = True; wn = world.node_tree; wn.nodes.clear()
    et = wn.nodes.new("ShaderNodeTexEnvironment"); et.image = env; et.location = (-400, 0)
    bg = wn.nodes.new("ShaderNodeBackground"); bg.location = (-120, 0); bg.inputs["Strength"].default_value = 1.0
    wo = wn.nodes.new("ShaderNodeOutputWorld"); wo.location = (120, 0)
    wn.links.new(et.outputs["Color"], bg.inputs["Color"]); wn.links.new(bg.outputs[0], wo.inputs["Surface"])

# ================================================== 渲染
sc = bpy.context.scene
sc.render.engine = "CYCLES"
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "OPTIX"; prefs.get_devices()
for d in prefs.devices: d.use = (d.type == "OPTIX")
sc.cycles.device = "GPU"
sc.cycles.samples = CFG["samples"]
sc.cycles.use_adaptive_sampling = True
sc.cycles.adaptive_threshold = 0.01
sc.cycles.use_denoising = True
sc.cycles.denoiser = "OPENIMAGEDENOISE"
sc.cycles.max_bounces = 12
sc.cycles.transmission_bounces = 6
sc.cycles.transparent_max_bounces = 32
sc.cycles.sample_clamp_indirect = 8.0
sc.render.resolution_x = CFG["res_x"]; sc.render.resolution_y = CFG["res_y"]
sc.view_settings.view_transform = "AgX"
for look in ("AgX - Punchy", "Punchy", "None"):
    try: sc.view_settings.look = look; break
    except Exception: pass
sc.view_settings.exposure = CFG.get("exposure", 0.0)

# ------------------------------------------------ 合成链（参考流程：降噪→S曲线→对比→雾光→幽灵→畸变→调色）
def cnode(cg, t, loc, label=""):
    try:
        n = cg.nodes.new(t); n.location = loc; n.label = label
        return n
    except Exception as ex:
        log("  compositor missing:", t, type(ex).__name__)
        return None

def setin(n, name, val):
    if n is None: return
    for i in n.inputs:
        if i.name == name:
            try: i.default_value = val
            except Exception: pass
            return

try:
    cg = bpy.data.node_groups.new("合成·地球", "CompositorNodeTree")
    cg.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    chain = []
    rl = cnode(cg, "CompositorNodeRLayers", (-900, 0), "渲染层"); chain.append(rl)
    dn = cnode(cg, "CompositorNodeDenoise", (-700, 0), "降噪")
    if dn is not None:
        for s in ("Normal", "Albedo"):
            try: cg.links.new(rl.outputs[s], dn.inputs[s])
            except Exception: pass
        chain.append(dn)
    cv = cnode(cg, "CompositorNodeCurveRGB", (-520, 0), "电影S曲线")
    if cv is not None:
        try:
            cu = cv.mapping.curves[3]
            cu.points.new(0.25, 0.20); cu.points.new(0.75, 0.82)
            cv.mapping.update()
        except Exception as ex:
            log("  curve tweak skip", ex)
        chain.append(cv)
    ct = cnode(cg, "CompositorNodeBrightContrast", (-340, 0), "对比度")
    setin(ct, "Contrast", CFG.get("grade_contrast", 18.0))
    setin(ct, "Bright", CFG.get("grade_bright", 0.0))
    if ct is not None: chain.append(ct)

    gl1 = cnode(cg, "CompositorNodeGlare", (-150, 0), "雾光")
    setin(gl1, "Type", "Fog Glow"); setin(gl1, "Quality", "High")
    setin(gl1, "Threshold", CFG.get("glare_threshold", 0.55))
    setin(gl1, "Size", CFG.get("glare_size", 0.62))
    setin(gl1, "Strength", CFG.get("glare_strength", 0.55))
    if gl1 is not None: chain.append(gl1)

    gl2 = cnode(cg, "CompositorNodeGlare", (40, 0), "幽灵")
    setin(gl2, "Type", "Ghosts"); setin(gl2, "Quality", "High")
    setin(gl2, "Threshold", CFG.get("ghost_threshold", 0.75))
    setin(gl2, "Size", CFG.get("ghost_size", 0.35))
    setin(gl2, "Strength", CFG.get("ghost_strength", 0.18))
    setin(gl2, "Iterations", 4)
    if gl2 is not None: chain.append(gl2)

    ld = cnode(cg, "CompositorNodeLensdist", (230, 0), "镜头畸变")
    setin(ld, "Distortion", CFG.get("lens_distortion", -0.02))
    setin(ld, "Dispersion", CFG.get("lens_dispersion", 0.012))
    if ld is not None: chain.append(ld)

    cb = cnode(cg, "CompositorNodeColorBalance", (420, 0), "调色")
    setin(cb, "Factor", 1.0)
    if cb is not None: chain.append(cb)

    go = cnode(cg, "NodeGroupOutput", (640, 0))
    prev = None
    for n in chain:
        if n is None: continue
        if prev is not None:
            try: cg.links.new(prev.outputs["Image"], n.inputs["Image"])
            except Exception as ex: log("  link skip", n.label, ex)
        prev = n
    if prev is not None and go is not None:
        cg.links.new(prev.outputs["Image"], go.inputs[0])
    sc.use_nodes = True
    sc.compositing_node_group = cg
    log("compositor chain:", [n.label for n in chain if n is not None])
except Exception as ex:
    log("compositor skipped:", type(ex).__name__, ex)

# ------------------------------------------------ 昼夜旋转关键帧（旋转「昼夜控制」空物体即可）
CYCLE = int(CFG.get("day_cycle_frames", 0) or 0)
if CYCLE > 1:
    sc_fr = bpy.context.scene
    try:
        bpy.context.preferences.edit.keyframe_new_interpolation_type = "LINEAR"
    except Exception:
        pass
    z0 = 0.0
    ctrl.rotation_euler.z = z0
    ctrl.keyframe_insert(data_path="rotation_euler", index=2, frame=1)
    ctrl.rotation_euler.z = z0 + 2 * math.pi
    ctrl.keyframe_insert(data_path="rotation_euler", index=2, frame=CYCLE)
    ctrl.rotation_euler.z = z0
    # Blender 5 的 fcurve 在 action.layers[].strips[].channelbag(slot) 里
    try:
        ad = ctrl.animation_data
        act = ad.action
        slot = getattr(ad, "action_slot", None)
        n = 0
        for layer in act.layers:
            for strip in layer.strips:
                cb = strip.channelbag(slot) if slot else None
                if cb is None:
                    continue
                for fc in cb.fcurves:
                    for kp in fc.keyframe_points:
                        kp.interpolation = "LINEAR"
                        n += 1
        log(f"关键帧插值 -> LINEAR ({n} 个)")
    except Exception as ex:
        log("插值设置跳过:", type(ex).__name__, ex)
    sc_fr.frame_start, sc_fr.frame_end = 1, CYCLE
    log(f"昼夜循环关键帧: 1..{CYCLE} 帧，转满 360°（线性）")

# ------------------------------------------------ 视口可用性（防止打开就是灰屏）
try:
    fixed_views = 0
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            for space in area.spaces:
                if space.type != "VIEW_3D":
                    continue
                space.clip_start = max(R * 0.002, 1e-4)
                space.clip_end = R * 40.0
                r3d = space.region_3d
                if r3d is not None:
                    r3d.view_location = (0.0, 0.0, 0.0)
                    r3d.view_distance = R * 3.2
                fixed_views += 1
    log(f"viewport clip fixed on {fixed_views} 3D views: start={R*0.002:.4f} end={R*40:.1f}")
except Exception as ex:
    log("viewport fix skipped:", type(ex).__name__, ex)

bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "planet.blend"))
log("saved planet.blend  objects", len(bpy.data.objects))