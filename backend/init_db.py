#!/usr/bin/env python3
"""RJHK 自有系统：建库 + 可选从旧库迁移账号（幂等）。

用法：
  python3 backend/init_db.py                      # 建空库 + 默认管理员
  MIGRATE_FROM=/path/to/old.db python3 backend/init_db.py   # 从旧库迁账号

库路径：RJHK_DB 环境变量，默认 /opt/rjhk/airport.db
"""
import sqlite3, os, time, hashlib

DB = os.environ.get('RJHK_DB', '/opt/rjhk/airport.db')
SRC = os.environ.get('MIGRATE_FROM', '')
os.makedirs(os.path.dirname(DB), exist_ok=True)

new = not os.path.exists(DB)
c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row
c.execute('''create table if not exists users(
  id integer primary key autoincrement,
  username text unique not null,
  pass_hash text not null,
  con_pass text unique not null,
  quota integer not null default -1,
  download integer not null default 0,
  upload integer not null default 0,
  device_no integer not null default 3,
  expire_time integer not null default 0,
  enabled integer not null default 1,
  role text not null default 'member',
  remark text default '',
  created_at integer not null,
  updated_at integer not null
)''')
c.execute('create table if not exists settings(key text primary key, value text not null)')
c.execute('''create table if not exists user_speed(
  uid integer not null,
  down real not null default 0,
  up real not null default 0,
  ts integer not null,
  primary key(uid)
)''')

def setdefault(k, v):
    c.execute('insert or ignore into settings(key,value) values(?,?)', (k, str(v)))

setdefault('JWT_SECRET', os.urandom(32).hex())
setdefault('TRAFFIC_SECRET', os.urandom(16).hex())
setdefault('BRAND_NAME', 'RJHK 机场')
setdefault('DOMAIN', 'your-domain.example')
setdefault('PORT_HOP', '20000-20500')
setdefault('HY2_UP', '30')
setdefault('HY2_DOWN', '45')

migrated = 0
if SRC and os.path.exists(SRC):
    s = sqlite3.connect(SRC)
    try:
        rows = s.execute("select username,pass,con_pass,quota,download,upload,device_no,expire_time,role,remark,create_time from account where deleted=0").fetchall()
    except Exception:
        rows = []
    for r in rows:
        username, pw, conpass, quota, dl, ul, dev, exp, role, remark, ct = r
        if not conpass:
            continue
        if c.execute('select id from users where con_pass=?', (conpass,)).fetchone():
            continue
        ph = hashlib.sha256(('rjhk:' + (pw or '')).encode()).hexdigest()
        try:
            c.execute('''insert into users(username,pass_hash,con_pass,quota,download,upload,device_no,expire_time,enabled,role,remark,created_at,updated_at)
                         values(?,?,?,?,?,?,?,?,1,?,?,?,?)''',
                      (username, ph, conpass, quota or -1, dl or 0, ul or 0, dev or 3,
                       exp or 0, 'admin' if role == 'admin' else 'member', remark or '',
                       ct or int(time.time()), int(time.time())))
            migrated += 1
        except sqlite3.IntegrityError:
            pass
    s.close()

# 空库时建一个默认管理员（密码 admin123，登录后立即改）
if not c.execute('select count(*) from users').fetchone()[0]:
    import secrets
    ph = hashlib.sha256(('rjhk:admin123').encode()).hexdigest()
    c.execute('''insert into users(username,pass_hash,con_pass,quota,download,upload,device_no,expire_time,enabled,role,remark,created_at,updated_at)
                 values('admin',?,?, ?,0,0,3,0,1,'admin','默认管理员',?,?)''',
              (ph, secrets.token_urlsafe(16), 1099511627776, int(time.time()), int(time.time())))

c.commit()
print(f'DB={DB} new={new} migrated={migrated}')
for r in c.execute('select id,username,role from users'):
    print(' ', tuple(r))
c.close()
