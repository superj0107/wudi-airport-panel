"""API 全端点矩阵：逐端点测成功/鉴权/错误/边界。"""
import os, sys, time, tempfile, sqlite3, hashlib, json, threading, unittest, urllib.request, urllib.error
sys.path.insert(0, r'F:\renjing\机场项目\backend')
import gateway

BASE='http://127.0.0.1:18091'
SCHEMA="""create table users(id integer primary key autoincrement,username text unique,pass_hash text,con_pass text unique,quota integer,download integer default 0,upload integer default 0,device_no integer default 3,expire_time integer default 0,enabled integer default 1,role text default 'member',remark text default '',created_at integer,updated_at integer);create table settings(key text primary key,value text);create table user_speed(uid integer primary key,down real default 0,up real default 0,ts integer default 0);"""

def raw(path,method='GET',body=None,token=None,data=None):
    if data is None: data=json.dumps(body).encode() if body is not None else None
    r=urllib.request.Request(BASE+path,data=data,method=method)
    if data is not None:r.add_header('Content-Type','application/json')
    if token:r.add_header('Authorization','Bearer '+token)
    try:
        with urllib.request.urlopen(r,timeout=10) as resp:return resp.status,resp.read().decode(),dict(resp.headers)
    except urllib.error.HTTPError as e:return e.code,e.read().decode(),dict(e.headers)

def j(path,method='GET',body=None,token=None,data=None):
    s,b,h=raw(path,method,body,token,data)
    try:return s,json.loads(b),h
    except:return s,{},h

class TestMatrix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.NamedTemporaryFile(suffix='.db',delete=False);cls.tmp.close()
        c=sqlite3.connect(cls.tmp.name);c.executescript(SCHEMA)
        c.execute("insert into settings values('JWT_SECRET','matrix')")
        c.execute("insert into settings values('PORT_HOP','20000-20500')")
        c.execute("insert into settings values('HY2_UP','30')")
        c.execute("insert into settings values('HY2_DOWN','45')")
        c.execute("insert into settings values('SRV_LATENCY','38.2')")
        import time as _t
        c.execute("insert into user_speed values(2,2500000,300000,?)",(int(_t.time()),))
        c.execute("insert into users(username,pass_hash,con_pass,quota,download,upload,role,created_at,updated_at) values('admin',?,'a.S',1000,10,20,'admin',0,0)",(hashlib.sha256(b'rjhk:p').hexdigest(),))
        c.execute("insert into users(username,pass_hash,con_pass,quota,download,upload,role,enabled,created_at,updated_at) values('m1',?,'m1.S',500,100,200,'member',1,0,0)",(hashlib.sha256(b'rjhk:p').hexdigest(),))
        c.commit();c.close()
        gateway.DB=cls.tmp.name;gateway.DOMAIN='test.example';gateway.PORT=18091;gateway.TLS_PORT=0
        gateway.INDEX=r'F:\renjing\机场项目\frontend\index.html'
        cls.srv=gateway.Srv(('127.0.0.1',18091),gateway.H)
        threading.Thread(target=cls.srv.serve_forever,daemon=True).start();time.sleep(0.4)
    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown();os.unlink(cls.tmp.name)
    def admin(self):return j('/api/login','POST',{'username':'admin','pass':'p'})[1]['token']
    def member(self):return j('/api/login','POST',{'username':'m1','pass':'p'})[1]['token']

    # 登录矩阵
    def test_01_login_ok(self):
        s,b,_=j('/api/login','POST',{'username':'admin','pass':'p'});self.assertEqual((s,b['code'],b['admin']),(200,0,True))
    def test_02_login_wrong_pass(self):
        s,b,_=j('/api/login','POST',{'username':'admin','pass':'x'});self.assertEqual(b['code'],1)
    def test_03_login_no_user(self):
        s,b,_=j('/api/login','POST',{'username':'nobody','pass':'x'});self.assertEqual(b['code'],1)
    def test_04_login_conpass(self):
        s,b,_=j('/api/login','POST',{'username':'m1','pass':'m1.S'});self.assertEqual(b['code'],0)

    # 鉴权矩阵
    for ep in ['/api/me','/api/sub','/api/nodes','/api/traffic','/api/sysinfo','/api/admin/users']:
        pass
    def test_10_all_user_apis_no_token(self):
        for ep in ['/api/me','/api/sub','/api/nodes','/api/traffic','/api/sysinfo','/api/realtime']:
            s,_,_=j(ep);self.assertEqual(s,401,ep)
    def test_11_admin_apis_no_token(self):
        for ep in ['/api/admin/users']:
            s,_,_=j(ep);self.assertEqual(s,403,ep)
    def test_12_user_apis_with_token(self):
        t=self.member()
        for ep in ['/api/me','/api/sub','/api/nodes','/api/traffic','/api/sysinfo','/api/realtime']:
            s,b,_=j(ep,token=t);self.assertEqual((s,b['code']),(200,0),ep)

    def test_13_realtime_values(self):
        t=self.member()
        s,b,_=j('/api/realtime',token=t)
        d=b['data']
        self.assertEqual(s,200);self.assertEqual(b['code'],0)
        self.assertEqual(d['speed_down'],2.5)   # 2500000 bps -> 2.5 Mbps
        self.assertEqual(d['speed_up'],0.3)
        self.assertIn('bandwidth',d);self.assertIn('bandwidth_up',d);self.assertIn('latency_label',d)
        self.assertEqual(d['latency'],38.2)
        self.assertGreater(d['updated_at'],1700000000)  # 当前采样时间戳
        self.assertFalse(d['speed_stale'])
        self.assertIsNotNone(d['sample_age_seconds'])

    # 管理端点矩阵
    def test_20_admin_list(self):
        s,b,_=j('/api/admin/users',token=self.admin());self.assertEqual(len(b['data']),2)
    def test_21_create_boundaries(self):
        t=self.admin()
        cases=[({'username':'ab','quota':1},'short'),({'username':'okname','quota':-2},'negquota'),
               ({'username':'okname','quota':1,'device_no':0},'dev0'),({'username':'okname','quota':1,'device_no':101},'dev101')]
        for body,label in cases:
            s,b,_=j('/api/admin/user','POST',body,token=t);self.assertNotEqual(b['code'],0,label)
    def test_22_create_duplicate(self):
        t=self.admin();s,b,_=j('/api/admin/user','POST',{'username':'m1','quota':1},token=t);self.assertNotEqual(b['code'],0)
    def test_23_edit_nonexistent(self):
        t=self.admin();s,b,_=j('/api/admin/user/9999','POST',{'quota':1},token=t);self.assertEqual(s,404)
    def test_24_toggle_self(self):
        t=self.admin();s,b,_=j('/api/admin/toggle/1','POST',{'enabled':0},token=t);self.assertNotEqual(b['code'],0)
    def test_25_delete_admin(self):
        t=self.admin();s,b,_=j('/api/admin/delete/1','POST',{},token=t);self.assertNotEqual(b['code'],0)
    def test_26_reset_nonexistent(self):
        t=self.admin();s,b,_=j('/api/admin/reset-traffic/9999','POST',{},token=t);self.assertEqual((s,b['code']),(200,0))

    # 订阅端点
    def test_30_sub_yaml(self):
        s,b,h=raw('/sub/m1.S');self.assertEqual(s,200);self.assertIn('RJHK-HY2',b);self.assertIn('Subscription-Userinfo',h)
    def test_31_sub_wrong(self):
        s,_,_=raw('/sub/wrong');self.assertEqual(s,404)
    def test_32_sub_no_traversal(self):
        s,_,_=raw('/sub/../../etc/passwd');self.assertIn(s,(400,404))

    # 静态 UI
    def test_40_index(self):
        s,b,h=raw('/');self.assertEqual(s,200);self.assertIn('text/html',h.get('Content-Type',''))
    def test_41_unknown_api(self):
        s,b,_=j('/api/nope');self.assertEqual(s,404)

if __name__=='__main__':unittest.main()
