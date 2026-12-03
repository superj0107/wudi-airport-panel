"""网关单测（标准库 unittest）。"""
import os
import sys
import time
import tempfile
import unittest
import base64
import hmac
import hashlib
import json

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
import gateway  # noqa: E402

SECRET = "test-jwt-secret"


class TestConpass(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        import sqlite3
        c = sqlite3.connect(self.tmp.name)
        c.execute("create table account (id integer primary key, username text, con_pass text, role text)")
        c.execute("insert into account values (1,'admin','admin.Secret123','admin')")
        c.execute("insert into account values (2,'member01','member01.Abc123','user')")
        c.execute("create table config (key text, value text)")
        c.execute("insert into config values ('JWT_SECRET',?)", (SECRET,))
        c.commit()
        c.close()
        gateway.DB = self.tmp.name

    def tearDown(self):
        os.unlink(self.tmp.name)

    def token(self, account_id, username, roles):
        h = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').decode().rstrip("=")
        p = base64.urlsafe_b64encode(json.dumps({
            "account": {"id": account_id, "username": username, "roles": roles},
            "exp": int(time.time()) + 3600,
        }).encode()).decode().rstrip("=")
        sig = hmac.new(SECRET.encode(), (h + "." + p).encode(), hashlib.sha256).digest()
        s = base64.urlsafe_b64encode(sig).decode().rstrip("=")
        return "Bearer " + h + "." + p + "." + s

    def test_verify_token_ok(self):
        v = gateway.verify_token(self.token(2, "member01", ["user"]))
        self.assertEqual(v[0], 2)
        self.assertFalse(v[2])

    def test_verify_token_bad_sig(self):
        self.assertIsNone(gateway.verify_token("Bearer a.b.c"))

    def test_conpass_admin(self):
        r = gateway.conpass_for(0, True, 1)
        self.assertEqual(r["code"], 20000)
        self.assertEqual(r["data"]["conPass"], "admin.Secret123")

    def test_conpass_member_self(self):
        r = gateway.conpass_for(2, False, 2)
        self.assertEqual(r["code"], 20000)
        self.assertEqual(r["data"]["conPass"], "member01.Abc123")

    def test_conpass_member_other_forbidden(self):
        r = gateway.conpass_for(1, False, 2)
        self.assertEqual(r["code"], 50003)


if __name__ == "__main__":
    unittest.main()
