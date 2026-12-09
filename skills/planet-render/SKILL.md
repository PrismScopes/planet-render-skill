---
name: planet-render
description: Constructs photorealistic planet and globe renders in Blender from real geospatial data. The workflow covers texture acquisition at 8K-24K from NASA GIBS and AWS Terrarium, VRAM budgeting for the Cycles renderer, a single-axis day/night rig, an analytic atmosphere model, and soft-surface cloud layering. Apply it when an agent must build or repair a globe shot derived from GIS data, or when an existing planet render appears flat, banded, ghosted, grey, or sticker-like. It does not cover city-scale detail or interactive map browsing.
---

# Planet Render

本技能用于在 Blender 中依据真实地理数据构建行星尺度的写实镜头。
执行者应当先完成以下三项决策，再进入构建流程，因为这三项决策决定了后续所有参数。

## 一、两项前置决策

### 决策一：贴图分辨率与显存预算

Cycles 渲染器将任意位深的贴图转换为 32 位浮点 RGBA，每像素占用 16 字节，因此显存占用为：

    VRAM(GB) = 宽 × 高 × 16 / 1e9

| 贴图宽度 | 显存占用 |
| --- | --- |
| 8192 | 0.54 GB |
| 16384 | 2.15 GB |
| 24576 | 4.83 GB |
| 32768 | 8.59 GB，8 GB 显卡无法容纳单张贴图 |

本项目采用的组合为：昼面贴图 24576 像素，其余贴图不超过 8192 像素，合计约 6.6 GB。
两张 24576 像素的贴图合计占用 9.66 GB，会导致 8 GB 显卡显存耗尽。
完整计算过程见 `references/hardware.md`。

### 决策二：场景尺度

执行者不应采用“一个 Blender 单位等于一公里”的尺度。
若采用该尺度，地球半径将达到 6371 个场景单位，超过视口默认的 `clip_end` 值 1000，
使用者打开文件时会看到空白的灰色视口。

本项目采用一个 Blender 单位等于 1000 公里，地球半径为 6.371 个场景单位。
所有长度常量均通过 `L(km) = km / unit_km` 换算。
脚本在保存文件之前遍历 `bpy.data.screens` 中的全部三维视图，
将 `clip_start` 设为 `R * 0.002`、`clip_end` 设为 `R * 40`、`region_3d.view_distance` 设为 `R * 3.2`。

## 二、三个已知缺陷

以下四条缺陷均产生“结果看起来不对、但不像程序错误”的现象。

**缺陷一：昼夜遮罩使用了错误的点乘对象。**
正确的关系为 `dot(Rᵀû, SUN_DIR) = dot(û, R·SUN_DIR) = dot(法线, 世界太阳方向)`。
若执行者将着色点的空物体空间坐标归一化后与表面法线直接点乘，得到的是该点相对旋转轴的转角。
该值沿旋转轴恒为正一、在反方向恒为负一，因此会在球面上形成一条竖直亮带，两侧发暗。

**缺陷二：同一张云图被叠加于多个高度。**
若执行者将同一张云图放置于多个半径并施加微小的 UV 偏移，观者会将其识别为同一图案的多次复制。
若需真实的层间视差，每一层必须使用独立的云图，成本按层数线性增长。本项目采用单层云。

**缺陷三：云层顶部的起伏由 Bump 节点生成。**
`ShaderNodeBump` 节点的 Height 输入参与屏幕空间微分，在 8192 像素的云图上会产生地形质感的假立体。
正确做法是从云图烘焙切线空间法线贴图。烘焙时若以累积和实现滑动窗口均值，
必须在累积和序列前补一个零，否则输出尺寸会比源图少 2r 像素，导致法线与透明度缓慢错位。

## 三、执行流程

1. 获取贴图。脚本 `fetch_tex.py` 以 8192×4096 为分块单位向 NASA GIBS 请求并拼接；
   该服务单次请求的上限为 8192×4096，请求 32768 会返回错误。
   脚本 `fetch_dem.py` 拼接 AWS Terrarium 的全球高程；
   脚本 `bake_cloud_normal.py` 从云图烘焙法线。
2. 校验 UV。`bpy.ops.mesh.primitive_uv_sphere_add` 生成的 UV 已符合等经纬约定
   `u = (lon + 180) / 360`、`v = (lat + 90) / 180`，本项目实测拟合残差为零，贴图可直接使用。
3. 构建地表材质。地表使用 Principled BSDF，海面粗糙度设为 0.16，陆地粗糙度设为 0.92。
   高程数据经“转换为米、仅保留陆地、乘以夸张系数、接入 Bump”四步处理后驱动凹凸。
   夸张系数取 150 左右时地形可见；取 14 时不可见，取 500 时呈现沙雕质感。
4. 构建大气。大气应使用解析式碰撞参数模型。
   碰撞参数为 `b = r · sqrt(1 − dot(N, V)²)`，
   大气内弦长为 `L = 2·sqrt(max(Ra² − b², 0)) − 2·sqrt(max(R² − b², 0))`，
   发光强度为 `(L / 2Ra · exp(−max(b − R, 0) / H) · k)^p · sunTerm`。
   该材质应构造成 `Mix(Transparent, Emission, fac = glow)`，并且必须将对象的 `visible_shadow` 设为 False。
5. 构建云层。云层由 alpha 混合壳、次表面散射与颜色映射构成。
   颜色映射采用 `base + (white − base) · alpha`，使薄处呈灰蓝、厚处呈纯白。
6. 构建昼夜控制。天空侧由一个空物体控制，其 `lock_rotation` 设为 `(True, True, False)`，
   仅开放 Z 轴。太阳灯作为该空物体的子对象，局部位置为 `SUN_DIR × 200`，
   局部朝向通过 `SUN_DIR.to_track_quat("Z", "Y")` 设定。

## 四、校验方法

渲染成本较高，执行者应使用数值校验代替视觉判断。以下四项校验均可由脚本完成：

1. 太阳方向。在若干采样方向上比较 `dot(Rᵀû, SUN_DIR)` 与太阳灯的实际方位，误差应为零。
2. 旋转角度。逐帧比较 `obj.matrix_world` 的欧拉角与控制空物体的 Z 轴角度。
3. 贴图尺寸。比较 `bpy.data.images[name].size` 与源图尺寸，烘焙法线贴图最易出现一至三像素的偏差。
4. 显存占用。在下载贴图之前依据 `宽 × 高 × 16` 完成计算，不依赖显存耗尽后的报错。

执行者应将上述结果写入 JSON 文件后比对，该方式的耗时比截图比对低两个数量级。
仓库 `docs/` 目录下提供四张参考图，分别对应全盘成片、云区放大、边缘放大与地形凹凸，
可作为视觉层的对照基准。

## 五、参考文件

- `references/gotchas.md`：四个缺陷的完整复现数据与代码。
- `references/hardware.md`：显存与算力的计算过程、显卡选型建议。
- `references/sources.md`：数据源端点、分辨率、许可条件与已知不可用的端点。