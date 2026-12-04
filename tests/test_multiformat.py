"""多格式订阅测试：按 UA 返回 Clash YAML / sing-box JSON / base64 / v2ray JSON。"""
import os, sys, time, tempfile, sqlite3, hashlib, json, threading, unittest, urllib.request, urllib.error, base64
sys.path.insert(0, r'F:\renjing\机场项目\backend')
import gateway

BASE='http://127.0.0.1:18094'
SCHEMA="""create table users(id integer primary key autoincrement,username text unique,pass_hash text,con_pass text unique,quota integer,download integer default 0,upload integer default 0,device_no integer default 3,expire_time integer default 0,enabled integer default 1,role text default 'member',remark text default '',created_at integer,updated_at integer);create table settings(key text primary key,value text);"""

def get(ua):
    r=urllib.request.Request(BASE+'/sub/u.S',headers={'User-Agent':ua})
    with urllib.request.urlopen(r,timeout=10) as resp:
        return resp.status,dict(resp.headers),resp.read().decode()

class TestFormats(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.NamedTemporaryFile(suffix='.db',delete=False);cls.tmp.close()
        c=sqlite3.connect(cls.tmp.name);c.executescript(SCHEMA)
        c.execute("insert into settings values('JWT_SECRET','fmt')")
        c.execute("insert into settings values('PORT_HOP','20000-20500')")
        c.execute("insert into settings values('REALITY_PORT','9443')")
        c.execute("insert into settings values('REALITY_PUBLIC_KEY','pk123')")
        c.execute("insert into settings values('REALITY_UUID','uuid123')")
        c.execute("insert into settings values('REALITY_SHORT_ID','sid123')")
        c.execute("insert into users(username,pass_hash,con_pass,quota,created_at,updated_at) values('u',?,'u.S',1000,0,0)",(hashlib.sha256(b'x').hexdigest(),))
        c.commit();c.close()
        gateway.DB=cls.tmp.name;gateway.DOMAIN='test';gateway.PORT=18094;gateway.TLS_PORT=0
        cls.srv=gateway.Srv(('127.0.0.1',18094),gateway.H)
        threading.Thread(target=cls.srv.serve_forever,daemon=True).start();time.sleep(0.4)
    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown();os.unlink(cls.tmp.name)

    def test_detectformat(self):
        self.assertEqual(gateway.detect_format('clash-verge/v2'),'clash')
        self.assertEqual(gateway.detect_format('Stash/1'),'clash')
        self.assertEqual(gateway.detect_format('sing-box/1.14'),'singbox')
        self.assertEqual(gateway.detect_format('Shadowrocket/2.2'),'base64')
        self.assertEqual(gateway.detect_format('v2rayNG/1.8'),'v2ray')
        self.assertEqual(gateway.detect_format('Mozilla/5.0'),'clash')

    def test_clash_yaml(self):
        s,h,b=get('clash-verge/v2.0.0')
        self.assertEqual(s,200);self.assertIn('proxies:',b);self.assertIn('RJHK-HY2-BRUTAL-40',b)
        self.assertIn('filename*=UTF-8',h.get('Content-Disposition',''))

    def test_singbox_json(self):
        s,h,b=get('sing-box/1.14.4')
        d=json.loads(b)
        self.assertIn('outbounds',d)
        self.assertTrue(any(o['type']=='hysteria2' for o in d['outbounds']))
        self.assertTrue(any(o['type']=='vless' for o in d['outbounds']))
        self.assertIn('filename*=UTF-8',h.get('Content-Disposition',''))

    def test_base64(self):
        s,h,b=get('Shadowrocket/2.2.7')
        dec=base64.b64decode(b).decode()
        self.assertIn('hysteria2://',dec);self.assertIn('vless://',dec)
        self.assertIn('RJHK-HY2',dec)

    def test_v2ray_json(self):
        s,h,b=get('v2rayNG/1.8.0')
        d=json.loads(b)
        self.assertIn('outbounds',d)
        self.assertTrue(any(o['protocol']=='hysteria2' for o in d['outbounds']))

    def test_userinfo_always(self):
        for ua in ['clash-verge','sing-box','Shadowrocket','v2rayNG']:
            s,h,b=get(ua)
            self.assertIn('Subscription-Userinfo',h,ua)

if __name__=='__main__':unittest.main()
