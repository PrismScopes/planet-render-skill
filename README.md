# planet-render-skill

一套在 Blender 里用**真实地理数据**做写实地球/行星镜头的完整制作流程，以及它踩过的所有坑。

产出于一个真实项目：Cycles + NASA GIBS 24K 贴图 + 真实 DEM + 解析式大气 + 昼夜单轴控制，
在 RTX 3060 Ti 8 GB 上跑通 3840×2160 / 256 spp / 5 分 26 秒。

![planet](docs/preview.png)

## 这套东西能解决什么

- 从公开数据源（GIBS / Terrarium / solarsystemscope）拉到 8K～24K 的全球贴图
- 算清显存账，知道哪张图该多大、为什么
- 一个空物体控制昼夜，地球本体不动
- 做出**看起来有厚度**的云（以及为什么真正的体积云在路径追踪里做不了）
- 用**数值校验**代替"看着像不像"——太阳方向误差、旋转角、贴图尺寸都对得上

## 快速开始

```bash
# 1) 取贴图（约 250 MB）
python scripts/fetch_tex.py --w 24576 --layer day
python scripts/fetch_tex.py --w 24576 --layer night
python scripts/dl_proxy.py          # 8K 云图 / 高光
python scripts/fetch_dem.py 6       # 全球高程 16K
python scripts/derive_tex.py        # 按显存预算降采样
python scripts/bake_cloud_normal.py # 云法线烘焙

# 2) 改 config.example.json 为 config.json

# 3) 建场景（送进正在运行的 Blender）
python scripts/mcpx.py run scripts/build_planet.py

# 4) 渲染（自己触发）
blender -b planet.blend -o out/EARTH_#### -F PNG -f 1
```

## 硬件

| 目标 | 显存 | 结论 |
| --- | --- | --- |
| 现在这套（昼 24K / 夜 8K / 1080p） | 6.6 GB | 8 GB 卡已是**超配**，会崩 |
| 满配贴图 + 4K | 15.3 GB | 4080 16 GB 临界，4090 舒适 |
| 满配 + 8K 输出 | 19.2 GB | 只有 24 GB 卡 |

详见 [docs/hardware.md](docs/hardware.md)。

## 四个最贵教训

1. **行星尺度的体积云在 Cycles 里做不了**——不是慢，是体积步长按包围盒算，
   比例 1800:1，`max_steps` 上限 1024 永远不够。1080p/96spp 外推约 **11 小时/帧**。
2. **大气不能用 `dot(法线, Rᵀû)`**——那算的是"该点相对旋转轴转了多少"，
   会在球面上画出一条竖直亮带。正确的是 `dot(Rᵀû, SUN_DIR)`。
3. **多层同图云会重影**——同一张云图叠在不同半径上，眼睛读成同一图案复制三份。
4. **Bump 节点做云顶会变成雪山**——Height 是屏幕空间微分，在 8K 云图上被放大成地形质感。
   要从云图烘焙法线贴图。

细节与复现数据见 [skills/planet-render/references/gotchas.md](skills/planet-render/references/gotchas.md)。

## 数据来源与许可

| 数据 | 来源 | 许可 |
| --- | --- | --- |
| 昼面 / 城市灯光 / 海陆遮罩 | NASA GIBS (BlueMarble_NextGeneration / VIIRS_CityLights_2012 / OSM_Land_Mask) | 公有领域 |
| 高程 | AWS Terrarium (elevation-tiles-prod) | 开放数据 |
| 云图 / 高光 / 法线 | Solar System Scope | CC BY 4.0 |

**仓库里不包含任何贴图或 .blend**，全部由脚本按需下载。

## Skill

`skills/planet-render/SKILL.md` 是可复用的精简流程与决策依据，
可直接放进支持 SKILL.md 的 agent 技能目录。

## License

代码 MIT；文档 CC BY 4.0。