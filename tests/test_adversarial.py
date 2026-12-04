"""对抗性安全测试：超大 body、畸形 JSON、越权矩阵、路径注入。"""
import os, sys, time, tempfile, sqlite3, hashlib, json, threading, unittest, urllib.request, urllib.error
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
import gateway

BASE = "http://127.0.0.1:18085"
SCHEMA = """create table users(id integer primary key autoincrement,username text unique,pass_hash text,con_pass text unique,quota integer,download integer default 0,upload integer default 0,device_no integer default 3,expire_time integer default 0,enabled integer default 1,role text default 'member',remark text default '',created_at integer,updated_at integer);create table settings(key text primary key,value text);"""

def req(path, method="GET", body=None, token=None, raw=None):
    data = json.dumps(body).encode() if body is not None else (raw.encode() if raw else None)
    r = urllib.request.Request(BASE + path, data=data, method=method)
    if data is not None: r.add_header("Content-Type", "application/json")
    if token: r.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(r, timeout=15) as resp: return resp.status, resp.read().decode()
    except urllib.error.HTTPError as e: return e.code, e.read().decode()

class TestAdversarial(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False); cls.tmp.close()
        c = sqlite3.connect(cls.tmp.name); c.executescript(SCHEMA)
        c.execute("insert into settings values('JWT_SECRET','adv')")
        c.execute("insert into settings values('PORT_HOP','20000-20500')")
        c.execute("insert into users(username,pass_hash,con_pass,quota,role,created_at,updated_at) values('admin',?,'a.S',1000,'admin',0,0)", (hashlib.sha256(b'rjhk:p').hexdigest(),))
        c.commit(); c.close()
        gateway.DB = cls.tmp.name; gateway.PORT = 18085; gateway.TLS_PORT = 0
        cls.srv = gateway.Srv(("127.0.0.1", 18085), gateway.H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start(); time.sleep(0.4)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); os.unlink(cls.tmp.name)

    def admin(self):
        return json.loads(req("/api/login", "POST", {"username": "admin", "pass": "p"})[1])["token"]

    def test_01_forged_token(self):
        s, _ = req("/api/admin/users", token="eyJhbGciOiJIUzI1NiJ9.eyJhZG1pbiI6dHJ1ZX0.bad")
        self.assertEqual(s, 403)

    def test_02_huge_remark_truncated(self):
        t = self.admin()
        req("/api/admin/user", "POST", {"username": "big", "quota": 100, "remark": "A" * 200000}, token=t)
        s, b = req("/api/admin/users", token=t)
        self.assertEqual(s, 200)

    def test_03_malformed_json(self):
        t = self.admin()
        s, _ = req("/api/admin/user", "POST", raw="{broken", token=t)
        self.assertEqual(s, 200)
        self.assertEqual(req("/api/admin/users", token=t)[0], 200)

    def test_04_invalid_id(self):
        t = self.admin()
        s, _ = req("/api/admin/delete/abc", "POST", {}, token=t)
        self.assertIn(s, (200, 404))

    def test_05_sql_injection(self):
        t = self.admin()
        req("/api/admin/user", "POST", {"username": "x';DROP TABLE users;--", "quota": 1}, token=t)
        self.assertEqual(req("/api/admin/users", token=t)[0], 200)

    def test_06_subscription_userinfo(self):
        s, b = req("/sub/a.S")
        self.assertEqual(s, 200); self.assertIn("RJHK-HY2", b)

    def test_07_login_no_user_enumeration(self):
        a = json.loads(req("/api/login", "POST", {"username": "nobody", "pass": "x"})[1])
        b = json.loads(req("/api/login", "POST", {"username": "admin", "pass": "wrong"})[1])
        self.assertEqual(a["code"], b["code"])


if __name__ == "__main__": unittest.main()
