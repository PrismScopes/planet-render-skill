# Blender MCP 桥接要点

用 TCP JSON 驱动一个**正在运行的 Blender GUI**（后台模式 `-b` 下 addon 拒绝开服务）。

## 协议

    请求：一行 JSON + b"\n"
    {"type": "execute_code", "params": {"code": "import bpy\nprint(1+1)"}}

    响应：一个 JSON 对象，**末尾没有换行**，socket 不关闭
    {"status": "success", "result": {"executed": true, "result": "2"}}
    {"status": "error",   "message": "{...json 打包的异常...}"}

## 三条铁律

1. **按 JSON 边界取帧，不要按行读。** 响应没有结尾换行，`readline()` 会阻塞到超时，
   表现为"连得上永远不回"，而 Blender 早就答完了。用 `json.JSONDecoder().raw_decode`。
2. **一次一条命令，收到回包再发下一条。** 服务端把整个 buffer 交给 `json.loads`，
   两条挤进同一 buffer 会让解析永久失败，这条连接从此哑掉。
3. **长任务会阻塞主线程。** `execute_code` 由 `bpy.app.timers` 回调在主线程执行；
   在里面跑渲染/建百万面网格时，后续命令全部排队，`ping` 也可能不应答。
   用后台进程（`blender -b scene.blend -f 1`）渲染，别在 GUI 里跑。

## 诊断顺序

| 现象 | 判据 | 处置 |
| --- | --- | --- |
| 连不上 | `netstat -ano \| findstr :9876` 无监听 | 起 Blender / 启用 addon / 别用 `-b` |
| 连上不回 | `ping` 无应答 | 主线程被长任务占住，等它结束 |
| ping 通但命令失败 | 回包 `status: error` | 看 `message` 里的 traceback |
| 崩溃 | 连接 reset 后拒绝 | Blender 进程已死，重启；多半是大贴图内存压力 |

## 为什么用文件而不是内联代码

`python mcpx.py run x.py` 只传**文件路径**，代码内容走 socket。
绕过了 shell → argv 的多层引号转义（多行代码内联会得到
`SyntaxError: unexpected character after line continuation character`）。

## 注入 HERE

`execute_code` 的命名空间里没有 `__file__`，脚本里写 `os.path.dirname(__file__)` 会
`NameError`。`mcpx.py` 会在代码前面注入 `HERE = r'<脚本目录>'`，
脚本里直接 `HERE = HERE`（或 try/except 兜底）即可。
