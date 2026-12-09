---
name: planet-render
description: Build photoreal planet/globe renders in Blender from real geodata (NASA GIBS imagery, Terrarium DEM), including texture sourcing at 8K–24K, VRAM budgeting, a single-axis day/night rig, analytic atmosphere, cloud layering, and the Cycles-vs-EEVEE volumetrics decision. Use when producing globe or planetary shots from GIS data, or when an existing planet render looks flat, banded, ghosted, grey, or "like a sticker".
---

# Planet Render

用真实地理数据在 Blender 里做写实地球。核心不是参数，是**三个决定**和**四个坑**。

## 三个决定（先做，再动手）

### 1. 引擎：Cycles 还是要体积云？

**行星尺度的体积云在 Cycles 里做不了**，这是算法限制不是配置问题：

Cycles 的体积步长按**体积对象的包围盒**推导。地球壳包围盒 ≈ 12.74 单位，
真实云层厚 7 km → 比例 **1800 : 1**，要分辨需要 ~10⁵ 步，而 `volume_max_steps` 上限 1024。

实测：320×180 / 16 spp 单壳体积云 **3 分钟没出帧**；按 5.2×10⁶ 采样/秒外推，
1080p / 96 spp ≈ **11 小时/帧**。加大 `volume_step_rate` 只会更慢，不会更清楚。

| 需求 | 选择 |
| --- | --- |
| 全盘/洲际镜头，要快 | **Cycles + 表面云**（alpha 壳 + 烘焙法线），6~10 s/帧 @1080p |
| 真要体积 | **EEVEE Next froxel**：`use_volume_custom_range` 把步进限制在云壳深度段，成本与光线深度无关 |
| 穿云特写 | 有限区域体积（盒子 200×200×20 km，包围盒与厚度同量级），Cycles 能跑；与全盘镜头分开渲染再合成 |

### 2. 显存：先算再拉图

Cycles 把任何位深的图都转成 **RGBA float32 = 16 字节/像素**：

    VRAM(GB) = W × H × 16 / 1e9

| 宽度 | 显存 |
| --- | --- |
| 8192 | 0.54 GB |
| 16384 | 2.15 GB |
| 24576 | **4.83 GB** |
| 32768 | 8.59 GB（8 GB 卡放不下单张） |

现实配置：**昼面 24K + 其余 ≤8K**（约 6.6 GB）。两 24K 就是 9.66 GB，直接爆。
完整算账见 `references/hardware.md`。

### 3. 尺度：1 BU = 1000 km

不要用"1 BU = 1 km"建场景。地球半径 6371 BU 会超过视口默认 `clip_end=1000`，
打开文件就是一片灰。用 `unit_km=1000`（半径 6.371 BU），所有长度字面量走 `L(km)=km/unit_km`。

保存前遍历 `bpy.data.screens` 的所有 3D 视图，把 `clip_start=R*0.002`、`clip_end=R*40`、
`region_3d.view_distance=R*3.2` 写死。

## 四个坑（都会让结果"看起来不对"，且都不像 bug）

### 坑 1：大气的点乘对象

想要"太阳方向"做昼夜遮罩，正确恒等式是：

    dot( normalize(TexCoord.Object(控制空物体)), SUN_DIR )
      = dot( Rᵀû , SUN_DIR ) = dot( û , R·SUN_DIR ) = dot( 法线 , 世界太阳方向 )

**不能**写成 `dot(法线, normalize(TexCoord.Object(...)))` = `û · Rᵀû`。
后者表示"该点相对旋转轴转了多少"，沿轴恒 +1、反向恒 −1 ——
会在球面上画出一条**竖直亮带**，两侧发暗，看起来像"昼夜控制坏了"。

### 坑 2：多层同图云 = 重影

同一张云图叠在 2~4 个不同半径上当视差，内容相关性 100%，
眼睛读成"同一图案复制多份"，边缘尤其难看。要么每层换完全不同的云图（成本×N），要么只做一层。

### 坑 3：Bump 节点做云顶 = 雪山

`ShaderNodeBump` 的 Height 是**屏幕空间微分**，在 8K 云图上被放大成地形质感。
正解是**从云图烘焙切线空间法线**（numpy：盒滤波去噪 → 梯度 → 归一化 → PNG），
用 `Normal Map` 节点驱动。烘焙时 cumsum 滑窗要前面补 0，
否则输出会比源图小 2×r 像素（曾得到 8189×4093 vs 8192×4096），二者缓慢错位。

### 坑 4：体积密度不能用环境贴图查表

`TexEnvironment` 接归一化位置去查云图，密度场渲染出来是一个**均匀圆盘**（没有结构）。
体积里要用位置算球面 UV：`u = atan2(y,x)/2π + 0.5`、`v = atan2(z, √(x²+y²))/π + 0.5`。

## 流程

1. **贴图**：`fetch_tex.py` 从 NASA GIBS 分块拉图（单次 WMS 上限 8192×4096，32768 直接报错）；
   `fetch_dem.py` 拼 Terrarium z6 高程；`derive_tex.py` 按预算降采样；
   `bake_cloud_normal.py` 烘云法线。
2. **UV**：`primitive_uv_sphere_add` 生成的 UV 恰好是等经纬
   `u=(lon+180)/360, v=(lat+90)/180`（实测拟合残差 0.0），贴图可直接用。
3. **地表**：Principled；海面 roughness 0.16 / 陆地 0.92；
   高程 → 米 → 只留陆地 → ×倍率 → Bump。`dem_exag` **150 左右**才看得出地形
   （14 完全看不出来，500 像沙雕）。
4. **大气**：解析式碰撞参数模型，别用体积。
   `b = r·√(1−dot(N,V)²)`，`L = 2√(max(Ra²−b²,0)) − 2√(max(R²−b²,0))`，
   `glow = (L/2Ra · exp(−max(b−R,0)/H) · k)^p · sunTerm`。
   材质 = `Mix(Transparent, Emission, fac=glow)`，且 `ob.visible_shadow = False`。
5. **云**：单层 alpha 壳 + SSS + 颜色随不透明度（`base + (white−base)·alpha`，薄处灰蓝厚处白）。
6. **昼夜**：一个空物体，`lock_rotation=(True,True,False)` 只放开 Z；
   太阳灯挂在它下面，局部位置 `SUN_DIR×200`、局部朝向 track 到 `SUN_DIR`。

## 验证：用数字，不要用眼看

渲染很贵，判断"对不对"要靠数值：

- **太阳点乘**：在若干采样方向比较 `dot(Rᵀû, SUN_DIR)` 与灯的真实方位，误差应为 0.000000
- **旋转**：`obj.matrix_world` 的欧拉角在各帧应等于空物体的 Z 角
- **贴图尺寸**：`img.size` 必须与源图一致（烘焙法线最容易差 1~2px）
- **显存**：先算 `W×H×16`，再决定文件名，不要等 OOM

把结果 dump 成 JSON 比对，比截图快两个数量级。

## 参考

- `references/gotchas.md` — 四个坑的完整复现数据与代码
- `references/hardware.md` — 显存与算力账单、显卡选择
- `references/sources.md` — 数据源端点、分辨率、许可
