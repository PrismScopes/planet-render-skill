# -*- coding: utf-8 -*-
"""Minimal client for the Blender MCP addon (JSON over TCP, default 127.0.0.1:9876).

Protocol facts that matter (verified against addon v2.2 / protocol 18):
  request  : one line of JSON + b"\n"
  response : one JSON object, **no trailing newline**, socket stays open

So any client that reads by lines blocks forever. This one decodes by JSON
boundary (raw_decode) and is newline-agnostic.
"""
from __future__ import annotations

import json
import socket

_WS = b" \t\r\n"


class BridgeError(RuntimeError):
    pass


class MCPClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 9876, timeout: float = 120.0):
        self.host, self.port, self.timeout = host, int(port), float(timeout)
        self.sock: socket.socket | None = None
        self._buf = b""
        self._dec = json.JSONDecoder()

    def connect(self) -> "MCPClient":
        if self.sock is not None:
            return self
        try:
            s = socket.create_connection((self.host, self.port), timeout=self.timeout)
        except OSError as exc:
            raise BridgeError(
                f"cannot connect {self.host}:{self.port} ({exc}). "
                "Blender running? addon enabled? not started with -b (background mode refuses to serve)."
            ) from exc
        s.settimeout(self.timeout)
        try:
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        self.sock, self._buf = s, b""
        return self

    def close(self) -> None:
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock, self._buf = None, b""

    def __enter__(self) -> "MCPClient":
        return self.connect()

    def __exit__(self, *exc) -> None:
        self.close()

    def _take_frame(self):
        s = self._buf.lstrip(_WS)
        self._buf = s
        if not s:
            return None
        try:
            obj, end = self._dec.raw_decode(s.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None                      # incomplete, wait for more bytes
        self._buf = s[end:]
        return obj

    def request(self, kind: str, params: dict | None = None):
        if self.sock is None:
            self.connect()
        payload = json.dumps({"type": kind, "params": params or {}}).encode("utf-8") + b"\n"
        self.sock.sendall(payload)
        while True:
            frame = self._take_frame()
            if frame is not None:
                if frame.get("status") == "error":
                    raise BridgeError(str(frame.get("message"))[:2000])
                return frame.get("result")
            chunk = self.sock.recv(1 << 16)
            if not chunk:
                raise BridgeError("connection closed by Blender")
            self._buf += chunk

    # ---- convenience ----
    def ping(self) -> bool:
        try:
            return bool(self.request("ping").get("pong"))
        except BridgeError:
            return False

    def handshake(self) -> dict:
        return self.request("get_addon_info")

    def execute_code(self, code: str) -> dict:
        return self.request("execute_code", {"code": code})

    def eval_expr(self, expr: str):
        res = self.execute_code(f"print(__import__('json').dumps({expr}))")
        out = (res or {}).get("result", "")
        try:
            return json.loads(out.splitlines()[-1])
        except Exception:
            return out
