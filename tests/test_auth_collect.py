# -*- coding: utf-8 -*-
"""auth 采集逻辑测试：直接跑 apply_traffic_stats，防止 SQL/单位错误。"""
import os, sys, tempfile, sqlite3, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))
import auth

SCHEMA = """create table users(id integer primary key autoincrement, username text unique,
  download integer default 0, upload integer default 0, updated_at integer default 0);
create table user_speed(uid integer primary key, down real default 0, up real default 0, ts integer default 0);"""

class TestTrafficCollect(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
        self.tmp.close()
        self.c = sqlite3.connect(self.tmp.name)
        self.c.row_factory = sqlite3.Row
        self.c.executescript(SCHEMA)
        self.c.execute("insert into users(id,username) values(1,'alice'),(2,'bob')")
        self.c.commit()

    def tearDown(self):
        self.c.close()
        os.unlink(self.tmp.name)

    def test_apply_stats_writes_speed(self):
        # alice 30s 下载 30MB -> 8 Mbps；bob 无流量 -> 0
        stats = {'alice': {'tx': 30_000_000, 'rx': 0}}
        auth.apply_traffic_stats(self.c, stats, 1700000000)
        self.c.commit()
        a = self.c.execute('select * from user_speed where uid=1').fetchone()
        b = self.c.execute('select * from user_speed where uid=2').fetchone()
        self.assertIsNotNone(a, 'user_speed 必须写入，SQL 语法错会在此暴露')
        self.assertEqual(a['down'], 8_000_000.0)   # 30e6*8/30
        self.assertEqual(a['up'], 0.0)
        self.assertEqual(a['ts'], 1700000000)
        self.assertIsNotNone(b, '无流量用户也要写 0')
        self.assertEqual(b['down'], 0.0)

    def test_apply_stats_accumulates(self):
        self.c.execute("insert into user_speed values(1, 5.0, 1.0, 1)")
        self.c.commit()
        auth.apply_traffic_stats(self.c, {'alice': {'tx': 0, 'rx': 15_000_000}}, 1700000060)
        self.c.commit()
        a = self.c.execute('select * from user_speed where uid=1').fetchone()
        self.assertEqual(a['up'], 4_000_000.0)   # 15e6*8/30，覆盖旧值
        self.assertEqual(a['down'], 0.0)         # 无流量归零
        u = self.c.execute('select upload from users where id=1').fetchone()
        self.assertEqual(u['upload'], 15_000_000)

if __name__ == '__main__':
    unittest.main()
