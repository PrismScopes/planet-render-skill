# planet-render-skill

## 1. 项目说明

本仓库提供一套完整的技术方案，用于在 Blender 中依据公开地理数据制作写实的地球与行星镜头。
该方案包含可执行脚本、参数配置、方法说明，以及本项目在实施过程中记录的四类关键缺陷及其复现数据。

本仓库面向需要依据真实地理数据制作行星尺度镜头的美术与技术人员、
以及需要在自动化流程中复现该渲染结果的工程人员。

本仓库不提供贴图与场景文件。全部素材由脚本按需从公开数据源下载，下载方法与来源许可见第 7 节。

## 2. 方案范围

本方案覆盖以下环节：

1. 从 NASA GIBS 与 AWS Terrarium 获取全球影像、夜间灯光、海陆遮罩与高程数据，
   并将数据拼接为等经纬投影贴图，宽度可选 8192 至 24576 像素。
2. 依据显卡显存容量计算贴图组合，确定昼面、夜面与高程贴图的分辨率。
3. 在 Blender 中构建球体、地表材质、地形凹凸、云层与三层解析式大气。
4. 由一个空物体控制昼夜循环，地球本体保持静止。
5. 以数值校验代替视觉判断，验证太阳方向、旋转角度与贴图尺寸的正确性。

本方案不覆盖以下环节：城市级或街区级细节、真实的体积云渲染（原因见第 6 节第 1 条）、
以及交互式地图浏览。

## 3. 运行环境

| 项目 | 要求 |
| --- | --- |
| Blender | 5.2 或更高版本。本方案使用到 `scene.compositing_node_group`、`Material.displacement_method` 等 Blender 5 接口，Blender 4.x 不适用。 |
| Blender 插件 | Blender MCP 插件（协议版本 18）用于在运行中的 Blender 界面内执行构建脚本。该插件在后台模式（`-b`）下拒绝启动服务。 |
| Python | 3.11 或更高版本，需要 `numpy` 与 `Pillow`。 |
| 网络 | 需要访问 `gibs.earthdata.nasa.gov`、`s3.amazonaws.com`、`wsrv.nl`。 |
| 磁盘 | 全部贴图约占用 250 MB。 |

## 4. 安装与执行

以下命令均在仓库根目录执行。

```bash
# 4.1 获取贴图（约 250 MB）
python scripts/fetch_tex.py --w 24576 --layer day
python scripts/fetch_tex.py --w 24576 --layer night
python scripts/dl_proxy.py            # 获取 8K 云图与高光贴图
python scripts/fetch_dem.py 6         # 拼接全球高程为 16384×8192
python scripts/derive_tex.py          # 按显存预算生成降采样版本
python scripts/bake_cloud_normal.py   # 从云图烘焙切线空间法线

# 4.2 复制配置文件并修改
cp config.example.json config.json

# 4.3 在运行中的 Blender 内构建场景
python scripts/mcpx.py run scripts/build_planet.py

# 4.4 渲染（由使用者自行触发）
blender -b planet.blend -o out/EARTH_#### -F PNG -f 1
```

脚本 `scripts/mcpx.py` 将本地 Python 文件的内容通过 TCP 发送至 Blender 插件执行。
该脚本会在被执行的代码前注入变量 `HERE`，因为 Blender 的执行上下文不提供 `__file__` 变量。
协议细节见 `docs/mcp-bridge.md`。

## 5. 硬件需求

Blender 的 Cycles 渲染器将任意位深的贴图转换为 32 位浮点 RGBA，每像素占用 16 字节。
因此一张贴图的显存占用可按 `宽 × 高 × 16` 字节计算。

| 目标配置 | 显存需求 | 可用显卡 |
| --- | --- | --- |
| 昼面 24576 像素、夜面 8192 像素、输出 1920×1080 | 6.6 GB | 8 GB 显卡已属超配，本项目的 8 GB 显卡曾因此崩溃 |
| 全部贴图达到最高分辨率、输出 3840×2160 | 15.3 GB | 16 GB 显卡临界，24 GB 显卡宽裕 |
| 全部贴图达到最高分辨率、输出 7680×4320 | 19.2 GB | 需要 24 GB 显存 |

系统内存方面，一张 24576×12288 的贴图在内存中另有一份浮点拷贝，占用约 4.8 GB。
因此系统内存不应低于 32 GB。完整的计算过程见 `skills/planet-render/references/hardware.md`。

## 6. 关键技术结论

以下四条结论均来自本项目的实测数据，完整复现过程见
`skills/planet-render/references/gotchas.md`。

**第一条：Cycles 渲染器无法在行星尺度上渲染体积云。**
Cycles 依据体积对象的包围盒推导采样步长。地球体积壳的包围盒直径约为 12.74 个场景单位，
而云层厚度约为 0.007 个场景单位，二者相差约 1800 倍。
渲染器需要在一条光线上完成约 10 万个采样步，而 `volume_max_steps` 参数的上限为 1024。
实测结果为：320×180 像素、16 采样的测试帧运行超过 180 秒仍未完成；
据此推算，1920×1080 像素、96 采样的单帧需要约 11 小时。
因此本方案在全盘镜头中使用表面云层，即由 alpha 混合壳与烘焙法线构成的云层。

**第二条：昼夜遮罩的方向计算必须使用正确的点乘对象。**
正确的恒等式为 `dot(Rᵀû, SUN_DIR) = dot(û, R·SUN_DIR) = dot(法线, 世界太阳方向)`。
若将着色点的空物体空间坐标归一化后与表面法线直接点乘，得到的是该点相对旋转轴的转角。
该值沿旋转轴恒为正一、在反方向恒为负一，因此会在球面上形成一条竖直亮带。
本项目的首版实现即存在该缺陷。

**第三条：同一张云图不可叠加于多个高度。**
本项目曾将同一张 8K 云图放置于 42、60、78 千米三个高度，并施加微小的 UV 偏移以模拟视差。
由于三层内容完全相关，观者会将结果识别为同一图案的三次复制，在轮廓处尤为明显。
若需真实的层间视差，每一层必须使用不同的云图。

**第四条：云层顶部的起伏不应由 Bump 节点生成。**
`ShaderNodeBump` 的 Height 输入参与屏幕空间微分，在 8192 像素的云图上会产生地形质感的假立体。
本方案改为从云图烘焙切线空间法线贴图，并以 `Normal Map` 节点驱动法线输入。

## 7. 数据来源与许可

| 数据 | 来源 | 许可 |
| --- | --- | --- |
| 昼面底色 | NASA GIBS，图层 `BlueMarble_NextGeneration` | 公有领域 |
| 夜间灯光 | NASA GIBS，图层 `VIIRS_CityLights_2012` | 公有领域 |
| 海陆遮罩 | NASA GIBS，图层 `OSM_Land_Mask` | 公有领域 |
| 高程 | AWS Terrarium，`elevation-tiles-prod` | 开放数据 |
| 云图、高光贴图、法线贴图 | Solar System Scope | CC BY 4.0，使用时必须署名 |

使用者若将本方案的输出用于公开发布，必须依据上表标注数据来源，
其中 Solar System Scope 的素材要求署名并注明许可。

## 8. 仓库内容说明

本仓库不包含贴图、渲染输出与 `.blend` 场景文件。
版本控制忽略以下内容：`tex/`、`out/`、`*.blend`、`config.json`。
使用者需要依照第 4 节的步骤自行生成上述内容。

## 9. 技能定义

`skills/planet-render/SKILL.md` 是面向智能体运行环境的技能定义文件，
其中包含决策依据、执行流程与校验方法。该文件可被直接放置于支持 `SKILL.md` 规范的技能目录。

## 10. 许可

本仓库中的源代码采用 MIT 许可，文档采用 CC BY 4.0 许可。
