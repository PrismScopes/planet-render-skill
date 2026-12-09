# -*- coding: utf-8 -*-
"""Run a local .py file inside a running Blender via the MCP addon.

Why a file instead of inline code: passing multi-line Python through a shell
into an argv string gets mangled by quoting layers (SyntaxError on line 1).

Usage:
    python mcpx.py run build_planet.py
    python mcpx.py run build_planet.py --timeout 1800
    python mcpx.py eval "len(bpy.data.objects)"
    python mcpx.py shot out/viewport.png
    python mcpx.py ping

The executed code gets a prelude defining HERE (absolute path of the .py file's
directory), because Blender's execute_code namespace has no __file__.
"""
from __future__ import annotations

import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blender_mcp_client import MCPClient, BridgeError  # noqa: E402


def split_flags(argv):
    timeout, rest, i = 120.0, [], 0
    while i < len(argv):
        if argv[i] == "--timeout":
            timeout = float(argv[i + 1]); i += 2; continue
        rest.append(argv[i]); i += 1
    return rest, timeout


def main() -> int:
    argv, timeout = split_flags(sys.argv[1:])
    if not argv:
        print(__doc__); return 2
    cmd = argv[0]

    if cmd == "ping":
        with MCPClient(timeout=10) as c:
            print("ping:", c.ping()); return 0

    if cmd == "eval":
        with MCPClient(timeout=timeout) as c:
            print(c.eval_expr(argv[1])); return 0

    if cmd == "shot":
        with MCPClient(timeout=timeout) as c:
            print(c.request("get_viewport_screenshot", {"filepath": os.path.abspath(argv[1])}))
            return 0

    if cmd == "run":
        path = argv[1] if os.path.isabs(argv[1]) else os.path.abspath(argv[1])
        code = io.open(path, encoding="utf-8").read()
        here = os.path.dirname(path).replace("\\", "\\")
        prelude = f"HERE = r'{here}'\n"
        with MCPClient(timeout=timeout) as c:
            try:
                res = c.execute_code(prelude + code)
            except BridgeError as exc:
                print("=== BLENDER ERROR ===")
                print(exc)
                return 1
            out = (res or {}).get("result") or ""
            print(out.strip() or "(no stdout)")
            return 0

    print("unknown command:", cmd); return 2


if __name__ == "__main__":
    raise SystemExit(main())
