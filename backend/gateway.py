#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RJHK 机场系统 · 自有网关（零第三方依赖，零外部代理）
所有数据来自自有 airport.db；账号、认证、订阅、流量全部自给自足。
"""
import http.server, sqlite3, json, os, time, re, base64, hmac, hashlib, subprocess
from urllib.parse import urlsplit, parse_qs, unquote, quote

DB = os.environ.get('RJHK_DB', '/opt/rjhk/airport.db')
PORT = int(os.environ.get('HTTP_PORT', '8083'))
TLS_PORT = int(os.environ.get('TLS_PORT', '0'))
CRT = os.environ.get('CRT_PATH', '')
KEY = os.environ.get('KEY_PATH', '')
INDEX = os.environ.get('INDEX_PATH', '/opt/rjhk/index.html')
DOMAIN = os.environ.get('PUBLIC_DOMAIN', 'your-domain.example')
BRAND = os.environ.get('BRAND_NAME', '无敌大王机场')

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row; return c

def setting(key, default=''):
    c = db(); r = c.execute('select value from settings where key=?', (key,)).fetchone(); c.close()
    return r['value'] if r else default

def speed_mbps(bit_rate):
    """user_speed 存的是 bit/s（auth 按字节数×8/采样秒数计算），换成 Mbps 除以 1e6。"""
    return round(float(bit_rate or 0) / 1_000_000, 2)

def speed_sample_fresh(ts, now=None, max_age=90):
    """只把最近一次 auth 采样（30s 周期）当作当前速度。"""
    now = time.time() if now is None else now
    return bool(ts and 0 <= now - ts <= max_age)

def plan_bandwidth():
    """返回套餐限速，方向按客户端视角：HY2 server up=客户端下载上限，down=客户端上传上限。"""
    try: up = float(setting('HY2_UP', '30'))
    except (TypeError, ValueError): up = 30.0
    try: down = float(setting('HY2_DOWN', '45'))
    except (TypeError, ValueError): down = 45.0
    return {'up': up, 'down': down}

# ---------- JWT（自有 secret）----------
def b64e(b): return base64.urlsafe_b64encode(b).rstrip(b'=').decode()
def b64d(s): return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))
def make_token(user):
    h = b64e(b'{"alg":"HS256","typ":"JWT"}')
    p = b64e(json.dumps({'id': user['id'], 'u': user['username'],
                         'admin': user['role'] == 'admin',
                         'exp': int(time.time()) + 86400}).encode())
    sig = b64e(hmac.new(setting('JWT_SECRET').encode(), (h + '.' + p).encode(), hashlib.sha256).digest())
    return h + '.' + p + '.' + sig
def verify_token(header):
    if not header or not header.startswith('Bearer '): return None
    try:
        h, p, s = header[7:].split('.')
        sig = b64e(hmac.new(setting('JWT_SECRET').encode(), (h + '.' + p).encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, s): return None
        d = json.loads(b64d(p))
        if d.get('exp', 0) < time.time(): return None
        return d
    except Exception: return None

# ---------- 订阅生成（RJHK 多协议）----------
def build_nodes(conpass):
    """单一真源：返回所有节点的参数化描述，四种订阅格式共用。"""
    hop = setting('PORT_HOP', '20000-20500')
    nodes = []
    for name, up, down in [('RJHK-HY2-BBR', None, None),
                           ('RJHK-HY2-BRUTAL-20', 20, 30),
                           ('RJHK-HY2-BRUTAL-30', 30, 45),
                           ('RJHK-HY2-BRUTAL-40', 40, 60)]:
        nodes.append(dict(kind='hy2', name=name, server=DOMAIN, port=443,
                          ports=hop, password=conpass, up=up, down=down,
                          sni=DOMAIN))
    rp = setting('REALITY_PORT', '9443')
    pk = setting('REALITY_PUBLIC_KEY', '')
    if pk:
        nodes.append(dict(kind='vless', name=f'RJHK-REALITY-{rp}', server=DOMAIN,
                          port=int(rp), uuid=setting('REALITY_UUID',''),
                          flow='xtls-rprx-vision', sni='addons.mozilla.org',
                          public_key=pk, short_id=setting('REALITY_SHORT_ID','')))
    return nodes

def gen_singbox(conpass):
    """sing-box 原生 JSON 订阅。"""
    out=[]
    for n in build_nodes(conpass):
        if n['kind']=='hy2':
            o={'type':'hysteria2','tag':n['name'],'server':n['server'],'server_port':n['port'],
               'password':n['password'],'tls':{'enabled':True,'server_name':n['sni']}}
            if n['up']: o['up_mbps']=n['up']; o['down_mbps']=n['down']
        else:
            o={'type':'vless','tag':n['name'],'server':n['server'],'server_port':n['port'],
               'uuid':n['uuid'],'flow':n['flow'],
               'tls':{'enabled':True,'server_name':n['sni'],
                      'utls':{'enabled':True,'fingerprint':'chrome'},
                      'reality':{'enabled':True,'public_key':n['public_key'],'short_id':n['short_id']}}}
        out.append(o)
    return json.dumps({'outbounds':out,'route':{'final':out[0]['tag']}},ensure_ascii=False,indent=2)

def gen_base64(conpass):
    """通用分享链接（Shadowrocket / v2rayNG / Hiddify）：hysteria2:// 与 vless://，base64。"""
    import base64
    lines=[]
    for n in build_nodes(conpass):
        if n['kind']=='hy2':
            q=f"upmbps={n['up']}&downmbps={n['down']}&sni={n['sni']}" if n['up'] else f"sni={n['sni']}"
            lines.append(f"hysteria2://{quote(conpass)}@{n['server']}:{n['port']}/?{q}#{quote(n['name'])}")
        else:
            q=(f"security=reality&encryption=none&pbk={n['public_key']}&sid={n['short_id']}"
               f"&sni={n['sni']}&flow={n['flow']}&type=tcp")
            lines.append(f"vless://{n['uuid']}@{n['server']}:{n['port']}?{q}#{quote(n['name'])}")
    return base64.b64encode('\n'.join(lines).encode()).decode()

def gen_v2ray(conpass):
    """v2ray JSON（含 HY2 用 v2rayN 扩展 outbounds）。"""
    out=[]
    for n in build_nodes(conpass):
        if n['kind']=='hy2':
            o={'tag':n['name'],'protocol':'hysteria2','settings':{'address':n['server'],'port':n['port'],'password':n['password']}}
        else:
            o={'tag':n['name'],'protocol':'vless','settings':{'address':n['server'],'port':n['port'],'id':n['uuid'],'flow':n['flow']}}
        out.append(o)
    return json.dumps({'outbounds':out},ensure_ascii=False,indent=2)

def detect_format(ua):
    """按 User-Agent 选订阅格式；默认 Clash YAML。"""
    u=(ua or '').lower()
    if 'sing-box' in u or 'singbox' in u: return 'singbox'
    if 'shadowrocket' in u: return 'base64'
    if 'v2rayng' in u or 'v2rayn' in u: return 'v2ray'
    if 'stash' in u or 'clash' in u or 'mihomo' in u: return 'clash'
    return 'clash'

def gen_subscription(conpass, username):
    """从自有配置生成 RJHK 订阅：HY2 多档 + Reality 兜底。"""
    # 从 hysteria 证书/配置读取真实参数（过渡期读文件，后续写入 settings）
    port_hop = setting('PORT_HOP', '20000-20500')
    up, down = setting('HY2_UP', '30'), setting('HY2_DOWN', '45')
    reality_port = setting('REALITY_PORT', '9443')
    reality_pk = setting('REALITY_PUBLIC_KEY', '')
    reality_sid = setting('REALITY_SHORT_ID', '')
    reality_uuid = setting('REALITY_UUID', '')
    nodes = f'''  - name: "RJHK-HY2-BBR"
    type: hysteria2
    server: {DOMAIN}
    port: 443
    ports: {port_hop}
    mport: {port_hop}
    password: "{conpass}"
    sni: {DOMAIN}
    skip-cert-verify: false

  - name: "RJHK-HY2-BRUTAL-20"
    type: hysteria2
    server: {DOMAIN}
    port: 443
    ports: {port_hop}
    mport: {port_hop}
    password: "{conpass}"
    up: "20 Mbps"
    down: "30 Mbps"
    sni: {DOMAIN}
    skip-cert-verify: false

  - name: "RJHK-HY2-BRUTAL-30"
    type: hysteria2
    server: {DOMAIN}
    port: 443
    ports: {port_hop}
    mport: {port_hop}
    password: "{conpass}"
    up: "30 Mbps"
    down: "45 Mbps"
    sni: {DOMAIN}
    skip-cert-verify: false

  - name: "RJHK-HY2-BRUTAL-40"
    type: hysteria2
    server: {DOMAIN}
    port: 443
    ports: {port_hop}
    mport: {port_hop}
    password: "{conpass}"
    up: "40 Mbps"
    down: "60 Mbps"
    sni: {DOMAIN}
    skip-cert-verify: false
'''
    if reality_pk:
        nodes += f'''
  - name: "RJHK-REALITY-{reality_port}"
    type: vless
    server: {DOMAIN}
    port: {reality_port}
    uuid: "{reality_uuid}"
    flow: xtls-rprx-vision
    tls: true
    servername: addons.mozilla.org
    client-fingerprint: chrome
    udp: true
    skip-cert-verify: false
    reality-opts:
      public-key: "{reality_pk}"
      short-id: "{reality_sid}"
'''
    reality_ref = f'"RJHK-REALITY-{reality_port}",' if reality_pk else ''
    return f'''# {BRAND} · RJHK 自有协议栈
mixed-port: 7890
mode: rule
ipv6: false
unified-delay: true
tcp-concurrent: true
proxies:
{nodes}
proxy-groups:
  # 第一层：HY2 三档自动测速（UDP 正常时 fastest）
  - name: "HY2-自动测速"
    type: url-test
    url: "http://cp.cloudflare.com/generate_204"
    interval: 120
    tolerance: 20
    proxies: ["RJHK-HY2-BRUTAL-40","RJHK-HY2-BRUTAL-30","RJHK-HY2-BRUTAL-20","RJHK-HY2-BBR"]
  # 第二层：自动兜底 —— HY2 全挂时自动切 TCP(Reality)，再不行直连
  - name: "🚀 自动选择"
    type: fallback
    url: "http://cp.cloudflare.com/generate_204"
    interval: 60
    proxies: ["HY2-自动测速",{reality_ref}"DIRECT"]
  - name: "🚀 节点选择"
    type: select
    proxies: ["🚀 自动选择","HY2-自动测速","RJHK-HY2-BBR","RJHK-HY2-BRUTAL-40",{reality_ref}DIRECT]
rules:
  - DOMAIN-SUFFIX,cn,DIRECT
  - GEOIP,CN,DIRECT
  - MATCH,🚀 节点选择
'''

# ---------- 系统指标 ----------
def sysinfo():
    def sample():
        with open('/proc/stat') as f: p=[int(x) for x in f.readline().split()[1:]]
        return p[3], sum(p)
    try:
        i1,t1=sample(); time.sleep(0.15); i2,t2=sample()
        cpu=round((1-(i2-i1)/(t2-t1))*100,1) if t2>t1 else 0
    except Exception: cpu=0
    try:
        v={}
        for line in open('/proc/meminfo'):
            k,_,val=line.partition(':'); v[k]=int(val.strip().split()[0])
        mem=round((v['MemTotal']-v['MemAvailable'])/v['MemTotal']*100,1)
    except Exception: mem=0
    try:
        disk=float(subprocess.check_output(['df','-P','/'],text=True).strip().splitlines()[-1].split()[4].rstrip('%'))
    except Exception: disk=0
    return {'cpu':cpu,'mem':mem,'disk':disk}

class H(http.server.BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def _send(self, code, data, ct='application/json', extra=None):
        if isinstance(data,(dict,list)): data=json.dumps(data).encode()
        elif isinstance(data,str): data=data.encode()
        self.send_response(code); self.send_header('Content-Type',ct)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-cache, no-store, must-revalidate')
        self.send_header('Pragma','no-cache')
        for k,v in (extra or {}).items(): self.send_header(k,v)
        self.end_headers()
        try: self.wfile.write(data)
        except Exception: pass
    def _body(self):
        try:
            n=int(self.headers.get('Content-Length',0))
            return json.loads(self.rfile.read(n) or b'{}')
        except Exception: return {}
    def _auth(self):
        return verify_token(self.headers.get('Authorization',''))
    def do_GET(self): self._route()
    def do_POST(self): self._route()
    do_PUT=do_POST
    def _route(self):
        u=urlsplit(self.path); path=u.path; q=parse_qs(u.query)
        # ---------- 订阅直连 ----------
        if path.startswith('/sub/'):
            cp=unquote(path[5:].lstrip('/'))
            c=db(); r=c.execute('select * from users where con_pass=?',(cp,)).fetchone(); c.close()
            if not r: self._send(404,'not found','text/plain'); return
            fmt=detect_format(self.headers.get('User-Agent',''))
            if fmt=='singbox':
                body,ct,ext=gen_singbox(r['con_pass']),'application/json','json'
            elif fmt=='base64':
                body,ct,ext=gen_base64(r['con_pass']),'text/plain; charset=utf-8','txt'
            elif fmt=='v2ray':
                body,ct,ext=gen_v2ray(r['con_pass']),'application/json','json'
            else:
                body,ct,ext=gen_subscription(r['con_pass'],r['username']),'text/yaml; charset=utf-8','yaml'
            extra={'Subscription-Userinfo':f'upload={r["upload"]}; download={r["download"]}; total={r["quota"]}; expire={r["expire_time"]//1000 if r["expire_time"]>1e12 else r["expire_time"]}',
                   'Content-Disposition':f'attachment; filename="subscription"; filename*=UTF-8\'\'{quote(BRAND)}'}
            self._send(200,body,ct,extra); return
        # ---------- 登录 ----------
        if path=='/api/login' and self.command=='POST':
            b=self._body(); c=db()
            r=c.execute('select * from users where username=?',(b.get('username'),)).fetchone(); c.close()
            pw=str(b.get('pass',''))
            ph=hashlib.sha256(('rjhk:'+pw).encode()).hexdigest()
            # 支持三种：sha256(rjhk:密码)、直接 con_pass、原样 pass_hash（迁移兼容）
            ok = r and (hmac.compare_digest(ph, r['pass_hash']) or
                        hmac.compare_digest(pw, r['con_pass']) or
                        hmac.compare_digest(pw, r['pass_hash']))
            if ok:
                self._send(200,{'code':0,'token':make_token(r),'admin':r['role']=='admin'})
            else:
                self._send(200,{'code':1,'message':'账号或密码错误'})
            return
        # ---------- 以下需鉴权 ----------
        tok=self._auth()
        if path=='/api/me':
            if not tok: self._send(401,{'code':1,'message':'login required'}); return
            c=db(); r=c.execute('select id,username,con_pass,quota,download,upload,device_no,expire_time,role,remark from users where id=?',(tok['id'],)).fetchone(); c.close()
            if not r: self._send(404,{'code':1}); return
            d=dict(r)
            exp=r['expire_time']
            try:
                exp_s=(exp/1000) if exp>1e12 else exp
                d['expire_date']=time.strftime('%Y-%m-%d',time.localtime(exp_s)) if exp_s and exp_s<253402300799 else '永久'
            except (OSError,ValueError,OverflowError):
                d['expire_date']='永久'
            self._send(200,{'code':0,'data':d}); return
        if path=='/api/sub':
            if not tok: self._send(401,{'code':1}); return
            c=db(); r=c.execute('select con_pass from users where id=?',(tok['id'],)).fetchone(); c.close()
            if not r: self._send(404,{'code':1}); return
            self._send(200,{'code':0,'data':{'url':f'https://{DOMAIN}/sub/{r["con_pass"]}','conPass':r['con_pass']}}); return
        if path=='/api/nodes':
            if not tok: self._send(401,{'code':1}); return
            self._send(200,{'code':0,'data':[
                {'name':'RJHK 香港主节点','proto':'Hysteria2 / QUIC','addr':f'{DOMAIN}:443','peak':'30 Mbps','status':'online','tag':'BBR+Brutal'},
                {'name':'RJHK 香港兜底','proto':'VLESS Reality','addr':f'{DOMAIN}:9443','peak':'备用','status':'online','tag':' anti-censorship'}]}); return
        if path=='/api/traffic':
            if not tok: self._send(401,{'code':1}); return
            c=db(); r=c.execute('select download,upload,quota from users where id=?',(tok['id'],)).fetchone(); c.close()
            self._send(200,{'code':0,'data':dict(r)}); return
        if path=='/api/realtime':
            if not tok: self._send(401,{'code':1}); return
            c=db()
            sp=c.execute('select down,up,ts from user_speed where uid=?',(tok['id'],)).fetchone()
            lt=c.execute("select value from settings where key='SRV_LATENCY'").fetchone()
            c.close()
            plan=plan_bandwidth()
            fresh=speed_sample_fresh(sp['ts']) if sp else False
            age=max(0,int(time.time()-sp['ts'])) if sp and sp['ts'] else None
            self._send(200,{'code':0,'data':{
                'speed_down':speed_mbps(sp['down']) if fresh else None,
                'speed_up':speed_mbps(sp['up']) if fresh else None,
                'speed_stale':not fresh,
                'sample_age_seconds':age,
                'bandwidth':plan['down'],
                'bandwidth_up':plan['up'],
                'bandwidth_label':'套餐限速',
                'latency':float(lt['value']) if lt else None,
                'latency_label':'本机→国内电信 RTT',
                'updated_at':sp['ts'] if sp else 0}}); return
        if path=='/api/sysinfo':
            if not tok: self._send(401,{'code':1}); return
            self._send(200,{'code':0,'data':sysinfo()}); return
        if path.startswith('/api/admin/'):
            if not tok or not tok.get('admin'): self._send(403,{'code':1,'message':'admin only'}); return
            c=db()
            try:
                if path=='/api/admin/users' and self.command=='GET':
                    rows=[dict(x) for x in c.execute('select id,username,con_pass,quota,download,upload,device_no,expire_time,enabled,role,remark from users order by id')]
                    c.close(); self._send(200,{'code':0,'data':rows}); return
                if path=='/api/admin/user' and self.command=='POST':
                    b=self._body(); import secrets
                    username=str(b.get('username','')).strip()
                    if not (3<=len(username)<=32) or not re.match(r'^[\w.\-]+$', username):
                        c.close(); self._send(200,{'code':1,'message':'用户名需 3-32 位字母数字._-'}); return
                    if c.execute('select id from users where username=?',(username,)).fetchone():
                        c.close(); self._send(200,{'code':1,'message':'用户名已存在'}); return
                    cp=str(b.get('con_pass') or secrets.token_urlsafe(12)).strip()
                    if c.execute('select id from users where con_pass=?',(cp,)).fetchone():
                        c.close(); self._send(200,{'code':1,'message':'连接密码已存在'}); return
                    ph=hashlib.sha256(('rjhk:'+str(b.get('pass','Member123456'))).encode()).hexdigest()
                    try:
                        quota=int(b.get('quota',104857600000)); dev=int(b.get('device_no',3))
                        exp=int(b.get('expire_time') or (time.time()+365*86400)*1000)
                        if quota < -1 or dev < 1 or dev > 100: raise ValueError()
                    except Exception:
                        c.close(); self._send(200,{'code':1,'message':'配额/设备数非法'}); return
                    c.execute('insert into users(username,pass_hash,con_pass,quota,download,upload,device_no,expire_time,enabled,role,remark,created_at,updated_at) values(?,?,?,?,0,0,?,?,?,?,?,?,?)',
                              (username,ph,cp,quota,dev,exp,1,'member',str(b.get('remark',''))[:200],int(time.time()),int(time.time())))
                    c.commit()
                    new=c.execute('select id,username,con_pass,quota,download,upload,device_no,expire_time,enabled,role,remark from users where username=?',(username,)).fetchone()
                    c.close(); self._send(200,{'code':0,'conPass':cp,'user':dict(new)}); return
                if path.startswith('/api/admin/user/') and self.command=='POST':
                    # 编辑账号：/api/admin/user/<id>
                    uid=int(path.rsplit('/',1)[-1]); b=self._body()
                    if not c.execute('select id from users where id=?',(uid,)).fetchone():
                        c.close(); self._send(404,{'code':1,'message':'用户不存在'}); return
                    fields=[]; vals=[]
                    if 'quota' in b:
                        try: q=int(b['quota'])
                        except Exception: c.close(); self._send(200,{'code':1,'message':'配额非法'}); return
                        if q < -1: c.close(); self._send(200,{'code':1,'message':'配额非法'}); return
                        fields.append('quota=?'); vals.append(q)
                    if 'device_no' in b:
                        try: d=int(b['device_no'])
                        except Exception: c.close(); self._send(200,{'code':1,'message':'设备数非法'}); return
                        if d<1 or d>100: c.close(); self._send(200,{'code':1,'message':'设备数非法'}); return
                        fields.append('device_no=?'); vals.append(d)
                    if 'expire_time' in b:
                        try: fields.append('expire_time=?'); vals.append(int(b['expire_time']))
                        except Exception: c.close(); self._send(200,{'code':1,'message':'到期时间非法'}); return
                    if 'enabled' in b: fields.append('enabled=?'); vals.append(1 if b['enabled'] else 0)
                    if 'remark' in b: fields.append('remark=?'); vals.append(str(b['remark'])[:200])
                    if 'role' in b and b['role'] in ('admin','member'): fields.append('role=?'); vals.append(b['role'])
                    if 'pass' in b and str(b['pass']):
                        fields.append('pass_hash=?'); vals.append(hashlib.sha256(('rjhk:'+str(b['pass'])).encode()).hexdigest())
                    if fields:
                        fields.append('updated_at=?'); vals.append(int(time.time())); vals.append(uid)
                        c.execute('update users set '+','.join(fields)+' where id=?', vals)
                        c.commit()
                    c.close(); self._send(200,{'code':0}); return
                if path.startswith('/api/admin/toggle/') and self.command=='POST':
                    uid=int(path.rsplit('/',1)[-1]); b=self._body()
                    if uid==tok['id']: c.close(); self._send(200,{'code':1,'message':'不能停用自己'}); return
                    c.execute('update users set enabled=?, updated_at=? where id=?',(1 if b.get('enabled') else 0,int(time.time()),uid)); c.commit(); c.close()
                    self._send(200,{'code':0}); return
                if path.startswith('/api/admin/delete/') and self.command=='POST':
                    uid=int(path.rsplit('/',1)[-1])
                    if uid==tok['id']: c.close(); self._send(200,{'code':1,'message':'不能删除自己'}); return
                    r=c.execute('select username,role from users where id=?',(uid,)).fetchone()
                    if not r: c.close(); self._send(404,{'code':1,'message':'用户不存在'}); return
                    if r['role']=='admin': c.close(); self._send(200,{'code':1,'message':'不能删除管理员'}); return
                    c.execute('delete from users where id=?',(uid,)); c.commit(); c.close()
                    self._send(200,{'code':0}); return
                if path.startswith('/api/admin/reset-traffic/') and self.command=='POST':
                    uid=int(path.rsplit('/',1)[-1])
                    c.execute('update users set download=0, upload=0, updated_at=? where id=?',(int(time.time()),uid)); c.commit(); c.close()
                    self._send(200,{'code':0}); return
            except (ValueError, IndexError):
                c.close(); self._send(200,{'code':1,'message':'请求参数错误'}); return
            c.close()
        # ---------- 静态 UI（只服务明确路径，避免任意路径都返回 UI）----------
        if path in ('/','/index.html'):
            try:
                with open(INDEX,'rb') as f: self._send(200,f.read(),'text/html; charset=utf-8')
            except Exception: self._send(404,'UI not found','text/plain')
            return
        self._send(404,{'code':1,'message':'not found'})

class Srv(http.server.ThreadingHTTPServer):
    daemon_threads=True; allow_reuse_address=True
    request_queue_size=512
    def get_request(self):
        s,a=super().get_request(); s.settimeout(5); return s,a

if __name__=='__main__':
    import ssl
    def run(port,tls=False):
        srv=Srv(('0.0.0.0',port),H)
        if tls:
            ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(CRT,KEY)
            srv.socket=ctx.wrap_socket(srv.socket,server_side=True)
        srv.serve_forever()
    if TLS_PORT and CRT and os.path.exists(CRT):
        import threading
        threading.Thread(target=lambda:run(80),daemon=True).start()
        run(TLS_PORT,True)
    else:
        run(PORT)
