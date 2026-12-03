"""网关基础单测（仅标准库 unittest）。"""
import os
import tempfile
import unittest
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
import gateway  # noqa: E402


class TestConpass(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        import sqlite3
        c = sqlite3.connect(self.tmp.name)
        c.execute(
            "create table account (id integer primary key, username text, "
            "con_pass text, role text)"
        )
        c.execute(
            "insert into account values (1,'admin','admin.Secret123','admin')"
        )
        c.execute(
            "insert into account values (2,'member01','member01.Abc123','user')"
        )
        c.commit()
        c.close()
        gateway.DB = self.tmp.name

    def tearDown(self):
        os.unlink(self.tmp.name)

    def test_admin(self):
        r = gateway.get_conpass(0)
        self.assertEqual(r["code"], 20000)
        self.assertEqual(r["data"]["conPass"], "admin.Secret123")

    def test_by_id(self):
        r = gateway.get_conpass(2)
        self.assertEqual(r["code"], 20000)
        self.assertEqual(r["data"]["conPass"], "member01.Abc123")

    def test_not_found(self):
        r = gateway.get_conpass(999)
        self.assertEqual(r["code"], 50001)


if __name__ == "__main__":
    unittest.main()
