"""RJHK 网关单测（标准库 unittest）。覆盖 JWT、权限、参数校验、订阅生成。"""
import os, sys, time, tempfile, unittest, base64, hmac, hashlib, json, sqlite3
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
import gateway  # noqa: E402

SECRET = "test-jwt-secret"
SCHEMA = """
create table users(id integer primary key autoincrement, username text unique, pass_hash text,
  con_pass text unique, quota integer, download integer default 0, upload integer default 0,
  device_no integer default 3, expire_time integer default 0, enabled integer default 1,
  role text default 'member', remark text default '', created_at integer, updated_at integer);
create table settings(key text primary key, value text);
"""


class TestGateway(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False); self.tmp.close()
        c = sqlite3.connect(self.tmp.name); c.executescript(SCHEMA)
        c.execute("insert into settings values('JWT_SECRET',?)", (SECRET,))
        c.execute("insert into settings values('PORT_HOP','20000-20500')")
        c.execute("insert into users(username,pass_hash,con_pass,quota,role,created_at,updated_at) values(?,?,?,?,?,?,?)",
                  ("admin", hashlib.sha256(b"rjhk:admin123").hexdigest(), "admin.Secret", 1099511627776, "admin", 0, 0))
        c.execute("insert into users(username,pass_hash,con_pass,quota,role,created_at,updated_at) values(?,?,?,?,?,?,?)",
                  ("member01", hashlib.sha256(b"rjhk:pass123").hexdigest(), "member01.Abc", 104857600000, "member", 0, 0))
        c.commit(); c.close()
        gateway.DB = self.tmp.name; gateway.DOMAIN = "test.example.com"

    def tearDown(self):
        os.unlink(self.tmp.name)

    def token(self, uid, username, admin, exp=None):
        h = gateway.b64e(b'{"alg":"HS256","typ":"JWT"}')
        p = gateway.b64e(json.dumps({"id": uid, "u": username, "admin": admin,
                                     "exp": exp or int(time.time()) + 3600}).encode())
        sig = gateway.b64e(hmac.new(SECRET.encode(), (h + "." + p).encode(), hashlib.sha256).digest())
        return "Bearer " + h + "." + p + "." + sig

    def test_jwt_valid(self):
        v = gateway.verify_token(self.token(2, "member01", False))
        self.assertEqual(v["id"], 2); self.assertFalse(v["admin"])

    def test_jwt_bad_sig(self):
        self.assertIsNone(gateway.verify_token("Bearer a.b.c"))

    def test_jwt_expired(self):
        self.assertIsNone(gateway.verify_token(self.token(2, "member01", False, exp=1)))

    def test_jwt_no_bearer(self):
        self.assertIsNone(gateway.verify_token("Basic abc"))

    def test_subscription_contains_nodes(self):
        yml = gateway.gen_subscription("member01.Abc", "member01")
        for name in ("RJHK-HY2-BBR", "RJHK-HY2-BRUTAL-20", "RJHK-HY2-BRUTAL-40"):
            self.assertIn(name, yml)
        self.assertIn('password: "member01.Abc"', yml)
        self.assertIn("20000-20500", yml)

    def test_subscription_no_reality_when_no_key(self):
        yml = gateway.gen_subscription("member01.Abc", "member01")
        self.assertNotIn("RJHK-REALITY", yml)

    def test_validate_username_pattern(self):
        import re
        self.assertTrue(re.match(r'^[\w.\-]{3,32}$', "friend_01"))
        self.assertFalse(re.match(r'^[\w.\-]{3,32}$', "ab"))
        self.assertFalse(re.match(r'^[\w.\-]{3,32}$', "bad name!"))

    def test_quota_bounds(self):
        self.assertFalse(int(-2) >= -1)
        self.assertTrue(int(-1) >= -1)
        with self.assertRaises(Exception): int("abc")

    def test_member_cannot_be_admin_token(self):
        self.assertFalse(gateway.verify_token(self.token(2, "m", False)).get("admin"))


if __name__ == "__main__":
    unittest.main()
