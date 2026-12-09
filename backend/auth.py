#!/usr/bin/env python3
"""RJHK auth 服务：自有 HY2 认证 + 流量统计回写。Python 标准库，零依赖。

- POST /auth   : HY2 HTTP auth，收 {"addr","auth","tx"} -> {"ok":true,"id":"username"}
- GET  /health : 健康检查
- 后台线程每 30s 调 HY2 trafficStats API 拉流量，按 id 累加写回 users 表（clear=1）
"""
import http.server, sqlite3, json, os, threading, time, urllib.request, hashlib, re, subprocess

DB = os.environ.get('RJHK_DB', '/opt/rjhk/airport.db')
PORT = int(os.environ.get('AUTH_PORT', '8082'))
STATS_URL = os.environ.get('STATS_URL', 'http://127.0.0.1:9999')
STATS_SECRET = os.environ.get('STATS_SECRET', '')

def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

def check_auth(conpass):
    """返回 (ok, username)。检查 con_pass 有效、账号启用、未过期。"""
    if not conpass:
        return False, ''
    c = db()
    r = c.execute('select username,enabled,expire_time from users where con_pass=?', (conpass,)).fetchone()
    c.close()
    if not r:
        return False, ''
    if not r['enabled']:
        return False, ''
    exp = r['expire_time'] or 0
    # 毫秒时间戳或秒；0 表示永不过期
    if exp > 253402300000000:
        exp = 0
    if exp:
        if exp > 1e12:
            exp = exp / 1000
        if exp < time.time():
            return False, ''
    return True, r['username']

class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def _json(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        try: self.wfile.write(data)
        except Exception: pass
    def do_POST(self):
        path = self.path.split('?')[0]
        if path != '/auth':
            self._json(404, {'ok': False}); return
        try:
            n = int(self.headers.get('Content-Length', 0))
            body = json.loads(self.rfile.read(n) or b'{}')
            auth = body.get('auth', '')
            ok, uid = check_auth(auth)
            if ok:
                self._json(200, {'ok': True, 'id': uid})
            else:
                self._json(200, {'ok': False})
        except Exception:
            self._json(200, {'ok': False})
    def do_GET(self):
        path = self.path.split('?')[0]
        if path == '/health':
            self._json(200, {'ok': True, 'service': 'rjhk-auth'})
        else:
            self._json(404, {'ok': False})
    def log_message(self, *a): pass

def traffic_loop():
    """每 30s 拉 HY2 trafficStats，按 auth id 累加写回，并算每用户实时速度。"""
    while True:
        time.sleep(30)
        try:
            req = urllib.request.Request(STATS_URL.rstrip('/') + '/traffic?clear=1')
            if STATS_SECRET:
                req.add_header('Authorization', STATS_SECRET)
            with urllib.request.urlopen(req, timeout=10) as r:
                stats = json.loads(r.read().decode())
            c = db()
            now = int(time.time())
            for uid, v in stats.items():
                tx = int(v.get('tx', 0))   # 服务器发送 = 用户下载
                rx = int(v.get('rx', 0))   # 服务器接收 = 用户上传
                if tx or rx:
                    c.execute('update users set download=download+?, upload=upload+?, updated_at=? where username=?',
                              (tx, rx, now, uid))
                # 实时速度 = 本周期字节 / 采样间隔(30s)，bps
                row = c.execute('select id from users where username=?', (uid,)).fetchone()
                if row:
                    c.execute('''insert into user_speed(uid,down,up,ts) values(?,?,?,?)
                                 on conflict(uid) do update set down=excluded.down,up=excluded.up,ts=excluded.ts''',
                              (row['id'], round(tx*8/30, 1), round(rx*8/30, 1), now))
            c.commit()
            c.close()
        except Exception as e:
            print('traffic_loop error:', e, flush=True)

def _set_setting(key, value):
    c = db()
    c.execute('insert into settings(key,value) values(?,?) on conflict(key) do update set value=excluded.value',
              (key, str(value)))
    c.commit(); c.close()

def server_probe_loop():
    """每 30s 测服务器出口带宽与到公网的延迟，写 settings 供面板展示。"""
    while True:
        time.sleep(30)
        # 延迟：ping 1.1.1.1 与 223.5.5.5 取可用均值
        try:
            vals = []
            for host in ('1.1.1.1', '223.5.5.5'):
                out = subprocess.run(['ping', '-c', '3', '-W', '1', '-q', host],
                                     capture_output=True, text=True, timeout=8).stdout
                m = re.search(r'= [\d.]+/[\d.]+/([\d.]+)/', out)
                if m: vals.append(float(m.group(1)))
            if vals: _set_setting('SRV_LATENCY', round(sum(vals)/len(vals), 1))
        except Exception as e:
            print('probe latency error:', e, flush=True)
        # 出口带宽：下载固定测速端点 1.5s 的吞吐
        try:
            speed_url = os.environ.get('SPEEDTEST_URL', '')
            if speed_url:
                t0 = time.time(); n = 0
                req = urllib.request.Request(speed_url, headers={'User-Agent':'Mozilla/5.0'})
                with urllib.request.urlopen(req, timeout=8) as r:
                    while time.time() - t0 < 1.5:
                        b = r.read(65536)
                        if not b: break
                        n += len(b)
                dt = time.time() - t0
                if dt > 0: _set_setting('SRV_BANDWIDTH', round(n*8/dt/1e6, 2))
        except Exception as e:
            print('probe bandwidth error:', e, flush=True)

if __name__ == '__main__':
    threading.Thread(target=traffic_loop, daemon=True).start()
    threading.Thread(target=server_probe_loop, daemon=True).start()
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    print('rjhk-auth on 127.0.0.1:%d db=%s' % (PORT, DB), flush=True)
    srv.serve_forever()
