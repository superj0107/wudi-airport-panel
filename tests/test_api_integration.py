"""API 集成测试：真实 HTTP 打完整管理流程（用生产同版本 gateway）。"""
import os, sys, time, tempfile, sqlite3, hashlib, json, threading, unittest, urllib.request, urllib.error
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
import gateway

BASE = "http://127.0.0.1:18083"
SCHEMA = """create table users(id integer primary key autoincrement,username text unique,pass_hash text,con_pass text unique,quota integer,download integer default 0,upload integer default 0,device_no integer default 3,expire_time integer default 0,enabled integer default 1,role text default 'member',remark text default '',created_at integer,updated_at integer);create table settings(key text primary key,value text);"""

def req(path, method="GET", body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method)
    if data is not None: r.add_header("Content-Type", "application/json")
    if token: r.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read().decode())
        except Exception: return e.code, {}

class TestAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False); cls.tmp.close()
        c = sqlite3.connect(cls.tmp.name); c.executescript(SCHEMA)
        c.execute("insert into settings values('JWT_SECRET','itest')")
        c.execute("insert into settings values('PORT_HOP','20000-20500')")
        c.execute("insert into users(username,pass_hash,con_pass,quota,role,created_at,updated_at) values('admin',?,'a.S',1000,'admin',0,0)", (hashlib.sha256(b'rjhk:p').hexdigest(),))
        c.execute("insert into users(username,pass_hash,con_pass,quota,role,enabled,created_at,updated_at) values('m1',?,'m1.S',1000,'member',1,0,0)", (hashlib.sha256(b'rjhk:p').hexdigest(),))
        c.commit(); c.close()
        gateway.DB = cls.tmp.name; gateway.DOMAIN = "test"
        gateway.PORT = 18083; gateway.TLS_PORT = 0
        cls.srv = gateway.Srv(("127.0.0.1", 18083), gateway.H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start(); time.sleep(0.4)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); os.unlink(cls.tmp.name)

    def admin(self):
        return req("/api/login", "POST", {"username": "admin", "pass": "p"})[1]["token"]

    def test_01_login(self):
        s, j = req("/api/login", "POST", {"username": "admin", "pass": "p"})
        self.assertEqual(j["code"], 0); self.assertTrue(j["admin"])
        s, j = req("/api/login", "POST", {"username": "admin", "pass": "wrong"})
        self.assertEqual(j["code"], 1)

    def test_02_create_edit_toggle_reset_delete(self):
        t = self.admin()
        s, j = req("/api/admin/user", "POST", {"username": "friend01", "quota": 1000, "device_no": 3, "pass": "FP"}, token=t)
        self.assertEqual(j["code"], 0)
        s, j = req("/api/admin/users", token=t)
        uid = [u["id"] for u in j["data"] if u["username"] == "friend01"][0]
        req(f"/api/admin/user/{uid}", "POST", {"quota": 500, "device_no": 5, "remark": "e"}, token=t)
        req(f"/api/admin/toggle/{uid}", "POST", {"enabled": 0}, token=t)
        req(f"/api/admin/reset-traffic/{uid}", "POST", {}, token=t)
        s, j = req("/api/admin/users", token=t)
        u = [x for x in j["data"] if x["id"] == uid][0]
        self.assertEqual(u["quota"], 500); self.assertEqual(u["device_no"], 5)
        self.assertEqual(u["enabled"], 0); self.assertEqual(u["download"], 0)
        s, j = req(f"/api/admin/delete/{uid}", "POST", {}, token=t)
        self.assertEqual(j["code"], 0)

    def test_10_member_cannot_admin(self):
        _, j = req("/api/login", "POST", {"username": "m1", "pass": "p"})
        s, _ = req("/api/admin/users", token=j["token"])
        self.assertEqual(s, 403)

    def test_11_no_token(self):
        s, _ = req("/api/admin/users"); self.assertEqual(s, 403)

    def test_12_cannot_delete_self(self):
        t = self.admin(); j = req("/api/admin/delete/1", "POST", {}, token=t)[1]
        self.assertNotEqual(j["code"], 0)

    def test_13_invalid_username(self):
        t = self.admin()
        for u in ("ab", "bad name!", "x';DROP TABLE users;--"):
            j = req("/api/admin/user", "POST", {"username": u, "quota": 1}, token=t)[1]
            self.assertNotEqual(j["code"], 0)
        self.assertEqual(req("/api/admin/users", token=t)[1]["code"], 0)

    def test_14_negative_quota(self):
        t = self.admin()
        j = req("/api/admin/user", "POST", {"username": "badq", "quota": -5}, token=t)[1]
        self.assertNotEqual(j["code"], 0)

    def test_15_forged_token(self):
        s, _ = req("/api/admin/users", token="a.b.c"); self.assertEqual(s, 403)

    def test_16_subscription(self):
        # 订阅返回 YAML，用原始 urllib 读取，不走 json 解析
        r = urllib.request.Request(BASE + "/sub/m1.S")
        with urllib.request.urlopen(r, timeout=10) as resp:
            body = resp.read().decode()
            self.assertEqual(resp.status, 200)
        self.assertIn("RJHK-HY2", body)


if __name__ == "__main__": unittest.main()
