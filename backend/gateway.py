#!/usr/bin/env python3
"""
机场管理面板 · API 网关
================================================================
轻量反向代理网关，介于「用户浏览器」与「代理面板后端」之间：
  - 托管品牌前端（静态 HTML）
  - 反代后端 API，自动注入管理员凭据（前端不接触 token）
  - 透传订阅请求，保持客户端 UA（后端靠 UA 识别客户端类型）
  - 提供 conPass 查询端点（后端账号 API 默认不返回该字段）
  - 支持 HTTPS（证书路径可配置）

设计目标：Python 标准库、无第三方依赖、低内存（<30MB），
适配小内存 VPS（如 512MB 实例）。

配置全部来自环境变量（见 .env.example），无任何硬编码敏感信息。
"""
import http.server
import urllib.request
import urllib.error
import ssl
import os
import sqlite3
import json
from urllib.parse import urlsplit

# ---------------------------------------------------------------- 配置
BACKEND = os.environ.get("BACKEND_URL", "http://127.0.0.1:8081")
PANEL_TOKEN = os.environ.get("PANEL_TOKEN", "")
TLS_PORT = int(os.environ.get("TLS_PORT", "0"))          # 0 = 只开 HTTP
HTTP_PORT = int(os.environ.get("HTTP_PORT", "80"))
CRT = os.environ.get("CRT_PATH", "")
KEY = os.environ.get("KEY_PATH", "")
INDEX = os.environ.get("INDEX_PATH", "/opt/airport-panel/frontend/index.html")
DB = os.environ.get("PANEL_DB", "")
PUBLIC_DOMAIN = os.environ.get("PUBLIC_DOMAIN", "panel.example.com")
BRAND_NAME = os.environ.get("BRAND_NAME", "My Airport")

# 后端反爬：API 请求需浏览器 UA
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def get_conpass(account_id=0):
    """从本地数据库读取连接密码。

    后端账号 API 出于安全不返回 conPass，但前端需要它来生成订阅链接。
    本端点只在网关本地读库，不对外暴露其它字段。
    account_id=0 表示取管理员账号。
    """
    if not DB or not os.path.exists(DB):
        return {"code": 50001, "message": "database not configured"}
    try:
        conn = sqlite3.connect(DB)
        if account_id:
            row = conn.execute(
                "select id,username,con_pass from account where id=?", (account_id,)
            ).fetchone()
        else:
            row = conn.execute(
                "select id,username,con_pass from account where role='admin' limit 1"
            ).fetchone()
        conn.close()
    except Exception as e:
        return {"code": 50001, "message": "db error: %s" % e}
    if not row:
        return {"code": 50001, "message": "no such account"}
    return {
        "code": 20000,
        "data": {"id": row[0], "username": row[1], "conPass": row[2]},
    }


def public_config():
    """返回前端需要的公开配置（无敏感信息）。"""
    return {
        "code": 20000,
        "data": {
            "brand": BRAND_NAME,
            "domain": PUBLIC_DOMAIN,
        },
    }


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, code, data, ct="text/html; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except Exception:
            pass

    def _proxy(self, path, api_mode):
        body = b""
        if self.command == "POST":
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))

        req = urllib.request.Request(
            BACKEND + path, data=body if body else None, method=self.command
        )

        if api_mode:
            req.add_header("User-Agent", BROWSER_UA)
            if PANEL_TOKEN and path != "/hui/auth/login":
                req.add_header("Authorization", "Bearer " + PANEL_TOKEN)
            req.add_header("Host", urlsplit(BACKEND).netloc)
        else:
            # 订阅透传：外部 Host 必须传给后端，否则生成的 server 地址会是 127.0.0.1
            req.add_header("User-Agent", self.headers.get("User-Agent", "") or BROWSER_UA)
            req.add_header("Host", self.headers.get("Host", PUBLIC_DOMAIN))

        for k, v in self.headers.items():
            if k.lower() not in (
                "host", "content-length", "connection", "user-agent", "authorization"
            ):
                req.add_header(k, v)

        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                data = r.read()
                code = r.status
                ct = r.headers.get("Content-Type", "application/json")
        except urllib.error.HTTPError as e:
            data = e.read()
            code = e.code
            ct = e.headers.get("Content-Type", "application/json")
        except Exception as e:
            self._send(
                502, ("{\"code\":-1,\"message\":\"%s\"}" % e).encode(), "application/json"
            )
            return
        self._send(code, data, ct or "application/json")

    def _route(self):
        path = urlsplit(self.path).path

        if path == "/api/config":
            self._send(200, json.dumps(public_config()).encode(), "application/json")
        elif path == "/api/me/sub" or path.startswith("/api/sub/"):
            aid = 0
            if path.startswith("/api/sub/"):
                try:
                    aid = int(path.rsplit("/", 1)[-1])
                except Exception:
                    aid = 0
            self._send(200, json.dumps(get_conpass(aid)).encode(), "application/json")
        elif path.startswith("/api/"):
            q = urlsplit(self.path).query
            self._proxy("/" + path[len("/api/"):] + ("?" + q if q else ""), True)
        elif path.startswith("/hui/"):
            self._proxy(self.path, False)
        else:
            try:
                with open(INDEX, "rb") as f:
                    self._send(200, f.read())
            except Exception:
                self._send(500, b"frontend not found", "text/plain")

    def do_GET(self):
        self._route()

    def do_POST(self):
        self._route()

    do_PUT = do_POST
    do_DELETE = do_POST

    def log_message(self, *args):
        pass


class TimeoutHTTPServer(http.server.ThreadingHTTPServer):
    """带握手超时的服务器：防止半开连接（只 connect 不发 TLS 握手）堵死 accept 线程。"""
    daemon_threads = True
    allow_reuse_address = True

    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(10)
        return sock, addr


def run_http(port):
    TimeoutHTTPServer(("0.0.0.0", port), Handler).serve_forever()


def run_https(port):
    srv = TimeoutHTTPServer(("0.0.0.0", port), Handler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(CRT, KEY)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    print("HTTPS listening on %d" % port, flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    import threading

    if TLS_PORT and CRT and KEY and os.path.exists(CRT) and os.path.exists(KEY):
        threading.Thread(target=lambda: run_http(HTTP_PORT), daemon=True).start()
        run_https(TLS_PORT)
    else:
        run_http(HTTP_PORT)
