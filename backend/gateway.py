#!/usr/bin/env python3
"""机场管理面板 · 前端 + API 网关（含 JWT 鉴权的 conPass 端点）"""
import http.server, urllib.request, urllib.error, ssl, os, sqlite3, json, time, re, subprocess
from urllib.parse import urlsplit, parse_qs

BACKEND = "http://127.0.0.1:8081"
PANEL_TOKEN = os.environ.get("PANEL_TOKEN", "")
TLS_PORT = int(os.environ.get("TLS_PORT", "0"))
CRT = os.environ.get("CRT_PATH", "")
KEY = os.environ.get("KEY_PATH", "")
INDEX = os.environ.get("INDEX_PATH", "/opt/airport-panel/frontend/index.html")
DB = os.environ.get("PANEL_DB", "")
BUA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

# ---- JWT 校验：用后端同一个 JWT secret（从 DB 读），自己验 token ----
def get_jwt_secret():
    c = sqlite3.connect(DB)
    r = c.execute("select value from config where key='JWT_SECRET'").fetchone()
    c.close()
    return r[0] if r else ""

def verify_token(header):
    """返回 (account_id, username, is_admin) 或 None。用 HMAC-SHA256 校验后端 JWT。"""
    if not header or not header.startswith("Bearer "):
        return None
    tok = header[7:]
    secret = get_jwt_secret()
    if not secret:
        return None
    try:
        import base64, hmac, hashlib
        h, p, s = tok.split(".")
        def dec(x):
            return base64.urlsafe_b64decode(x + "=" * (-len(x) % 4))
        payload = json.loads(dec(p))
        sig = hmac.new(secret.encode(), (h + "." + p).encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(sig, dec(s)):
            return None
        if payload.get("exp", 0) < time.time():
            return None
        acc = payload.get("account", {})
        return (acc.get("id"), acc.get("username"), "admin" in (acc.get("roles") or []))
    except Exception:
        return None

def conpass_for(account_id, viewer_admin, viewer_id):
    """只有管理员可查；非管理员只能查自己。"""
    if not viewer_admin and account_id != viewer_id:
        return {"code": 50003, "message": "forbidden"}
    c = sqlite3.connect(DB)
    if account_id:
        r = c.execute("select id,username,con_pass from account where id=?", (account_id,)).fetchone()
    else:
        r = c.execute("select id,username,con_pass from account where id=?", (viewer_id,)).fetchone()
    c.close()
    if not r:
        return {"code": 50001, "message": "no such account"}
    return {"code": 20000, "data": {"id": r[0], "username": r[1], "conPass": r[2]}}

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

def read_logs(source, lines):
    """读取日志，仅管理员可用。返回清洗后的文本行。"""
    lines = max(1, min(int(lines or 100), 500))
    out = []
    if source == "node":
        path = os.environ.get("NODE_LOG", "/var/log/hysteria2.log")
        if os.path.exists(path):
            with open(path, "rb") as f:
                f.seek(0, 2)
                size = f.tell()
                f.seek(max(0, size - 200000))
                raw = f.read().decode("utf-8", "replace")
            for line in raw.splitlines()[-lines:]:
                try:
                    d = json.loads(line)
                    msg = d.get("msg", "")
                except Exception:
                    msg = line
                msg = ANSI_RE.sub("", msg)
                out.append(msg)
    elif source == "panel":
        try:
            r = subprocess.run(
                ["journalctl", "-u", os.environ.get("PANEL_SERVICE", "panel"), "-n", str(lines), "--no-pager", "-o", "cat"],
                capture_output=True, text=True, timeout=8,
            )
            out = [ANSI_RE.sub("", x) for x in r.stdout.splitlines()]
        except Exception as e:
            out = ["journalctl error: %s" % e]
    elif source == "gateway":
        try:
            r = subprocess.run(
                ["journalctl", "-u", os.environ.get("GATEWAY_SERVICE", "airport-panel"), "-n", str(lines), "--no-pager", "-o", "cat"],
                capture_output=True, text=True, timeout=8,
            )
            out = [ANSI_RE.sub("", x) for x in r.stdout.splitlines()]
        except Exception as e:
            out = ["journalctl error: %s" % e]
    else:
        out = ["unknown source"]
    return {"code": 20000, "data": {"source": source, "lines": out}}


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
        self.send_response(code); self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(data)))
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        self.end_headers()
        try: self.wfile.write(data)
        except Exception: pass
    def _proxy(self, path, api_mode):
        body = b""
        if self.command == "POST":
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        req = urllib.request.Request(BACKEND + path, data=body if body else None, method=self.command)
        # 先把请求头抄进来（跳过要覆盖的），最后强制设 UA / Host / Authorization
        for k, v in self.headers.items():
            if k.lower() not in ("host", "content-length", "connection", "user-agent", "authorization"):
                req.add_header(k, v)
        if api_mode:
            # h-ui 反爬：API 必须是浏览器 UA；后端在 127.0.0.1:8081
            req.add_header("User-Agent", BUA)
            req.add_header("Host", "127.0.0.1:8081")
            if PANEL_TOKEN and path != "/hui/auth/login":
                req.add_header("Authorization", "Bearer " + PANEL_TOKEN)
        else:
            # 订阅：保留客户端 UA（后端靠它识别格式），Host 必须是外部域名
            req.add_header("User-Agent", self.headers.get("User-Agent", "") or BUA)
            req.add_header("Host", self.headers.get("Host", PUBLIC_DOMAIN))
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                data = r.read(); code = r.status; ct = r.headers.get("Content-Type", "application/json")
                resp_headers = dict(r.headers)
        except urllib.error.HTTPError as e:
            data = e.read(); code = e.code; ct = e.headers.get("Content-Type", "application/json")
            resp_headers = dict(e.headers)
        except Exception as e:
            self._send(502, ('{"code":-1,"message":"%s"}' % e).encode(), "application/json"); return
        # 透传后端的自定义头（订阅客户端靠这些显示流量/更新时间）
        skip = {"content-type", "content-length", "transfer-encoding", "connection", "server", "date", "content-disposition"}
        extra = {k: v for k, v in resp_headers.items() if k.lower() not in skip}
        # 订阅文件名用品牌名，避免 Clash 把 conPass 当卡片名显示（密码泄露）
        if not api_mode and path.startswith("/hui/"):
            extra["Content-Disposition"] = 'attachment; filename="wudi-airport.yaml"'
        self._send(code, data, ct or "application/json", extra)
    def _conpass_endpoint(self):
        v = verify_token(self.headers.get("Authorization", ""))
        if not v:
            self._send(401, b'{"code":50001,"message":"login required"}', "application/json"); return
        vid, vname, vadmin = v
        aid = 0
        if self.path.startswith("/api/sub/"):
            try: aid = int(self.path.rsplit("/", 1)[-1])
            except Exception: aid = 0
        self._send(200, json.dumps(conpass_for(aid, vadmin, vid)).encode(), "application/json")
    def _route(self):
        path = urlsplit(self.path).path
        if path == "/api/logs":
            v = verify_token(self.headers.get("Authorization", ""))
            if not v or not v[2]:
                self._send(403, b'{"code":50003,"message":"admin only"}', "application/json"); return
            q = parse_qs(urlsplit(self.path).query)
            src = (q.get("source") or ["node"])[0]
            n = (q.get("lines") or ["100"])[0]
            self._send(200, json.dumps(read_logs(src, n)).encode(), "application/json")
        elif path == "/api/sysinfo":
            v = verify_token(self.headers.get("Authorization", ""))
            if not v:
                self._send(401, b'{"code":50001,"message":"login required"}', "application/json"); return
            self._send(200, json.dumps(system_metrics()).encode(), "application/json")
        elif path == "/api/me/sub" or path.startswith("/api/sub/"):
            self._conpass_endpoint()
        elif path.startswith("/api/"):
            q = urlsplit(self.path).query
            self._proxy("/" + path[len("/api/"):] + ("?" + q if q else ""), True)
        elif path.startswith("/hui/"):
            self._proxy(self.path, False)
        else:
            with open(INDEX, "rb") as f:
                self._send(200, f.read())
    def do_GET(self): self._route()
    def do_POST(self): self._route()
    do_PUT = do_POST
    do_DELETE = do_POST
    def log_message(self, *a): pass

class TimeoutHTTPServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    def get_request(self):
        sock, addr = super().get_request(); sock.settimeout(10); return sock, addr

def run_http(port): TimeoutHTTPServer(("0.0.0.0", port), Handler).serve_forever()
def run_https(port):
    srv = TimeoutHTTPServer(("0.0.0.0", port), Handler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(CRT, KEY)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    print("HTTPS on %d" % port, flush=True); srv.serve_forever()
if __name__ == "__main__":
    import threading
    if TLS_PORT and os.path.exists(CRT):
        threading.Thread(target=lambda: run_http(80), daemon=True).start(); run_https(TLS_PORT)
    else:
        run_http(80)
