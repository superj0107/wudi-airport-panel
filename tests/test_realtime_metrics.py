"""实时网络指标回归：bps->Mbps 换算、陈旧采样不冒充当前速率、套餐方向明确。"""
import os,sys,sqlite3,tempfile,unittest,time
sys.path.insert(0,os.path.join(os.path.dirname(__file__),'..','backend'))
import gateway

class RealtimeMetricTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.NamedTemporaryFile(suffix='.db',delete=False);self.tmp.close()
  c=sqlite3.connect(self.tmp.name)
  c.executescript('''create table users(id integer primary key, username text, pass_hash text, con_pass text, quota integer, download integer, upload integer, device_no integer, expire_time integer, enabled integer, role text, remark text, created_at integer, updated_at integer);
  create table settings(key text primary key,value text);
  create table user_speed(uid integer primary key,down real not null,up real not null,ts integer not null);
  insert into settings values('JWT_SECRET','test'); insert into settings values('HY2_UP','30'); insert into settings values('HY2_DOWN','45');
  insert into users values(1,'admin','x','x',1000,0,0,3,0,1,'admin','',0,0);''')
  c.commit();c.close();gateway.DB=self.tmp.name
 def tearDown(self):os.unlink(self.tmp.name)
 def test_sample_bps_converts_to_mbps(self):
  # 8,000,000 bit/s must display as 8.00 Mbps, not 0.01.
  self.assertAlmostEqual(gateway.speed_mbps(8_000_000),8.0,places=2)
 def test_recent_sample_is_current(self):
  self.assertTrue(gateway.speed_sample_fresh(int(time.time())-20,now=int(time.time())))
 def test_old_sample_is_stale(self):
  self.assertFalse(gateway.speed_sample_fresh(int(time.time())-600,now=int(time.time())))
 def test_missing_sample_is_not_current(self):
  self.assertFalse(gateway.speed_sample_fresh(0,now=int(time.time())))
 def test_plan_bandwidth_directions(self):
  self.assertEqual(gateway.plan_bandwidth(),{'up':30.0,'down':45.0})
if __name__=='__main__':unittest.main()
