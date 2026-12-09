# 数据源

## 影像 / 夜间灯光 / 遮罩 —— NASA GIBS

WMS 端点：

    https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi
      ?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&CRS=EPSG:4326
      &BBOX=-90,-180,90,180&WIDTH=8192&HEIGHT=4096&FORMAT=image/png&LAYERS=<layer>

| 用途 | 图层 | 许可 |
| --- | --- | --- |
| 昼面底色 | `BlueMarble_NextGeneration` | 公有领域 |
| 夜面灯光 | `VIIRS_CityLights_2012` | 公有领域 |
| 海陆遮罩 | `OSM_Land_Mask` | 公有领域 |
| 地形参考 | `ASTER_GDEM_Greyscale_Shaded_Relief` | 公有领域 |

**坑**：单次 WMS 最大 8192×4096。请求 32768 直接返回 ServiceException；
16384 会超时。要更大只能分块拼接（`fetch_tex.py` 按 8192 分块、多线程）。

## 高程 —— AWS Terrarium

    https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png

编码：`h = R*256 + G + B/256 − 32768`（米）

- 免密钥，全球覆盖
- **有效精度 z7~z8**（中纬 500~1000 m/px），再高是插值，见 gotchas.md 末表
- 墨卡托投影，需重投影到等经纬

更高精度的区域 DEM：Copernicus GLO-30（30 m 全球）、ALOS AW3D30、
SRTM/NASADEM（30 m）、USGS 3DEP（10 m，仅美国）、天地图/资源三号（5~10 m，中国需资质）。
全球 30 m 不可能是单张贴图：133 万 × 66.7 万像素。

## 云图 —— Solar System Scope

    https://www.solarsystemscope.com/textures/download/8k_earth_clouds.jpg
    https://www.solarsystemscope.com/textures/download/8k_earth_specular_map.tif
    https://www.solarsystemscope.com/textures/download/8k_earth_normal_map.tif

许可：**CC BY 4.0**，需署名。

**坑**：源站有 SiteGround 验证码，直连只拿到 211 字节的跳转页。
经 `https://wsrv.nl/?url=<host>/<path>` 图片代理可正常取到。

## 已知不可用

| 端点 | 问题 |
| --- | --- |
| `eoimages.gsfc.nasa.gov` | 本机 TLS 握手失败（UNEXPECTED_EOF） |
| `gibs` 的 32768 输出 | ServiceException |
| Terrarium z>10 | 基本都是插值放大 |

## 许可提醒

- GIBS / NASA 数据：公有领域，可商用，建议署名 NASA
- Solar System Scope：CC BY 4.0，必须署名并注明许可
- Copernicus / ALOS：多为免费但需注册或有署名要求，商用前查最新条款
