#!/usr/bin/env python3
"""
机场管理面板 · API 网关（带 JWT 鉴权的 conPass 端点）
================================================================
安全设计要点：
  - /api/me/sub 与 /api/sub/<id> 必须携带有效 JWT（用后端同款 secret 校验）
  - 普通成员只能查自己；管理员可查任意账号
  - API 反代强制浏览器 UA（绕过后端反爬）；订阅透传保留客户端 UA
  - HTTPS socket 10 秒握手超时，防半开连接堵死服务
"""
import http.server
import urllib.request
import urllib.error
import ssl
import os
import sqlite3
import json
import time
import base64
import hmac
import hashlib
from urllib.parse import urlsplit

BACKEND = os.environ.get("BACKEND_URL", "http://127.0.0.1:8081")
PANEL_TOKEN = os.environ.get("PANEL_TOKEN", "")
TLS_PORT = int(os.environ.get("TLS_PORT", "0"))
HTTP_PORT = int(os.environ.get("HTTP_PORT", "80"))
CRT = os.environ.get("CRT_PATH", "")
KEY = os.environ.get("KEY_PATH", "")
INDEX = os.environ.get("INDEX_PATH", "/opt/airport-panel/frontend/index.html")
DB = os.environ.get("PANEL_DB", "")
PUBLIC_DOMAIN = os.environ.get("PUBLIC_DOMAIN", "panel.example.com")
BRAND_NAME = os.environ.get("BRAND_NAME", "My Airport")
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _db():
    if not DB or not os.path.exists(DB):
        return None
    return sqlite3.connect(DB)


def get_jwt_secret():
    c = _db()
    if not c:
        return ""
    try:
        r = c.execute("select value from config where key='JWT_SECRET'").fetchone()
        return r[0] if r else ""
    finally:
        c.close()


def verify_token(header):
    """校验后端签发的 JWT，返回 (id, username, is_admin) 或 None。"""
    if not header or not header.startswith("Bearer "):
        return None
    tok = header[7:].strip()
    secret = get_jwt_secret()
    if not secret:
        return None
    try:
        h, p, s = tok.split(".")
        dec = lambda x: base64.urlsafe_b64decode(x + "=" * (-len(x) % 4))
        payload = json.loads(dec(p))
        sig = hmac.new(secret.encode(), (h + "." + p).encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(sig, dec(s)):
            return None
        if payload.get("exp", 0) < time.time():
            return None
        acc = payload.get("account", {})
        roles = acc.get("roles") or []
        return (acc.get("id"), acc.get("username"), "admin" in roles)
    except Exception:
        return None


def conpass_for(account_id, viewer_admin, viewer_id):
    """只有管理员可查任意账号；普通成员只能查自己。"""
    if not viewer_admin and account_id not in (0, viewer_id):
        return {"code": 50003, "message": "forbidden"}
    c = _db()
    if not c:
        return {"code": 50001, "message": "database not configured"}
    try:
        if account_id:
            r = c.execute(
                "select id,username,con_pass from account where id=?", (account_id,)
            ).fetchone()
        else:
            r = c.execute(
                "select id,username,con_pass from account where id=?", (viewer_id,)
            ).fetchone()
    finally:
        c.close()
    if not r:
        return {"code": 50001, "message": "no such account"}
    return {"code": 20000, "data": {"id": r[0], "username": r[1], "conPass": r[2]}}


def public_config():
    return {"code": 20000, "data": {"brand": BRAND_NAME, "domain": PUBLIC_DOMAIN}}


def system_metrics():
    """准确的系统指标：直接读 /proc 与 df（h-ui 的 diskPercent 有 bug 恒为 0）。"""
    cpu = 0.0
    try:
        def sample():
            with open("/proc/stat") as f:
                p = [int(x) for x in f.readline().split()[1:]]
            return p[3], sum(p)          # idle, total
        i1, t1 = sample()
        time.sleep(0.2)
        i2, t2 = sample()
        dt = t2 - t1
        cpu = round((1 - (i2 - i1) / dt) * 100, 1) if dt else 0.0
    except Exception:
        pass
    mem_pct = 0.0
    try:
        vals = {}
        for line in open("/proc/meminfo"):
            k, _, v = line.partition(":")
            vals[k] = int(v.strip().split()[0])
        total, avail = vals.get("MemTotal", 0), vals.get("MemAvailable", 0)
        if total:
            mem_pct = round((total - avail) / total * 100, 1)
    except Exception:
        pass
    disk_pct = 0.0
    try:
        import subprocess
        out = subprocess.check_output(["df", "-P", "/"], text=True, timeout=5)
        disk_pct = float(out.strip().splitlines()[-1].split()[4].rstrip("%"))
    except Exception:
        pass
    return {"code": 20000, "data": {"cpuPercent": cpu, "memPercent": mem_pct, "diskPercent": disk_pct}}


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, code, data, ct="text/html; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(data)))
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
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
        for k, v in self.headers.items():
            if k.lower() not in (
                "host", "content-length", "connection", "user-agent", "authorization"
            ):
                req.add_header(k, v)
        if api_mode:
            # 顺序很重要：add_header 同名会追加，必须最后强制覆盖
            req.add_header("User-Agent", BROWSER_UA)
            req.add_header("Host", urlsplit(BACKEND).netloc)
            if PANEL_TOKEN and path != "/hui/auth/login":
                req.add_header("Authorization", "Bearer " + PANEL_TOKEN)
        else:
            req.add_header("User-Agent", self.headers.get("User-Agent", "") or BROWSER_UA)
            req.add_header("Host", self.headers.get("Host", PUBLIC_DOMAIN))
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                data = r.read()
                code = r.status
                ct = r.headers.get("Content-Type", "application/json")
                resp_headers = dict(r.headers)
        except urllib.error.HTTPError as e:
            data = e.read()
            code = e.code
            ct = e.headers.get("Content-Type", "application/json")
            resp_headers = dict(e.headers)
        except Exception as e:
            self._send(502, ("{\"code\":-1,\"message\":\"%s\"}" % e).encode(), "application/json")
            return
        # 透传后端自定义头（订阅客户端据此显示流量和更新时间）
        skip = {"content-type", "content-length", "transfer-encoding",
                "connection", "server", "date", "content-disposition"}
        extra = {k: v for k, v in resp_headers.items() if k.lower() not in skip}
        if not api_mode and path.startswith("/hui/"):
            extra["Content-Disposition"] = 'attachment; filename="airport.yaml"'
        self._send(code, data, ct or "application/json", extra)

    def _conpass_endpoint(self):
        viewer = verify_token(self.headers.get("Authorization", ""))
        if not viewer:
            self._send(401, b'{"code":50001,"message":"login required"}', "application/json")
            return
        vid, vname, vadmin = viewer
        aid = 0
        if self.path.startswith("/api/sub/"):
            try:
                aid = int(self.path.rsplit("/", 1)[-1])
            except Exception:
                aid = 0
        self._send(200, json.dumps(conpass_for(aid, vadmin, vid)).encode(), "application/json")

    def _route(self):
        path = urlsplit(self.path).path
        if path == "/api/sysinfo":
            v = verify_token(self.headers.get("Authorization", ""))
            if not v:
                self._send(401, b'{"code":50001,"message":"login required"}', "application/json"); return
            self._send(200, json.dumps(system_metrics()).encode(), "application/json")
        elif path == "/api/config":
            self._send(200, json.dumps(public_config()).encode(), "application/json")
        elif path == "/api/me/sub" or path.startswith("/api/sub/"):
            self._conpass_endpoint()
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
