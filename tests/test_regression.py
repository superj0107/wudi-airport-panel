"""针对对抗审查发现的回归测试：永久账号 /api/me 不崩、任意路径不返回 UI。"""
import os, sys, time, tempfile, sqlite3, hashlib, json, threading, unittest, urllib.request, urllib.error
sys.path.insert(0, r'F:\renjing\机场项目\backend')
import gateway

BASE='http://127.0.0.1:18092'
SCHEMA="""create table users(id integer primary key autoincrement,username text unique,pass_hash text,con_pass text unique,quota integer,download integer default 0,upload integer default 0,device_no integer default 3,expire_time integer default 0,enabled integer default 1,role text default 'member',remark text default '',created_at integer,updated_at integer);create table settings(key text primary key,value text);"""

def req(path,method='GET',body=None,token=None):
    data=json.dumps(body).encode() if body is not None else None
    r=urllib.request.Request(BASE+path,data=data,method=method)
    if data is not None:r.add_header('Content-Type','application/json')
    if token:r.add_header('Authorization','Bearer '+token)
    try:
        with urllib.request.urlopen(r,timeout=10) as resp:return resp.status,resp.read().decode()
    except urllib.error.HTTPError as e:return e.code,e.read().decode()

class TestRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.NamedTemporaryFile(suffix='.db',delete=False);cls.tmp.close()
        c=sqlite3.connect(cls.tmp.name);c.executescript(SCHEMA)
        c.execute("insert into settings values('JWT_SECRET','reg')")
        c.execute("insert into settings values('PORT_HOP','20000-20500')")
        # 永久哨兵值（曾导致 /api/me 500）
        c.execute("insert into users(username,pass_hash,con_pass,quota,expire_time,role,created_at,updated_at) values('perm',?,'p.S',1000,253370736000000,'member',0,0)",(hashlib.sha256(b'rjhk:p').hexdigest(),))
        c.execute("insert into users(username,pass_hash,con_pass,quota,expire_time,role,created_at,updated_at) values('admin',?,'a.S',1000,0,'admin',0,0)",(hashlib.sha256(b'rjhk:p').hexdigest(),))
        c.commit();c.close()
        gateway.DB=cls.tmp.name;gateway.DOMAIN='test';gateway.PORT=18092;gateway.TLS_PORT=0
        gateway.INDEX=r'F:\renjing\机场项目\frontend\index.html'
        cls.srv=gateway.Srv(('127.0.0.1',18092),gateway.H)
        threading.Thread(target=cls.srv.serve_forever,daemon=True).start();time.sleep(0.4)
    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown();os.unlink(cls.tmp.name)
    def token(self,u):
        return json.loads(req('/api/login','POST',{'username':u,'pass':'p'})[1])['token']

    def test_01_permanent_expire_me(self):
        s,b=req('/api/me',token=self.token('perm'))
        self.assertEqual(s,200)
        self.assertEqual(json.loads(b)['data']['expire_date'],'永久')

    def test_02_normal_expire_me(self):
        s,b=req('/api/me',token=self.token('admin'))
        self.assertEqual(s,200)

    def test_03_root_returns_ui(self):
        s,b=req('/');self.assertEqual(s,200);self.assertIn('<html',b)

    def test_04_arbitrary_path_not_ui(self):
        for p in ('/favicon.ico','/random/path','/etc/passwd','/api/../secret'):
            s,b=req(p)
            self.assertEqual(s,404,p)

    def test_05_sub_still_works(self):
        s,b=req('/sub/p.S');self.assertEqual(s,200);self.assertIn('RJHK-HY2',b)

if __name__=='__main__':unittest.main()
