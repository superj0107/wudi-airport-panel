# 架构说明

## 设计原则

RJHK 是完全自有的机场系统：账号、认证、订阅、流量统计都由本项目自己的服务完成，
不依赖任何第三方控制面板，也没有"反代 + 注入 token"的中间层。

## 组件与数据流

### 1. 登录
```
浏览器 POST /api/login {username, pass}
  → 网关读自有 airport.db，校验 sha256(rjhk:pass) 或 con_pass
  → 用自己的 JWT_SECRET 签发 token
  → 前端存 localStorage
```

### 2. 看仪表盘
```
浏览器 GET /api/me (Bearer token)
  → 网关本地校验 JWT，读 users 表
  → 返回账号信息与流量
浏览器 GET /api/sysinfo
  → 直接读 /proc 与 df，返回真实系统指标
```

### 3. 取订阅链接
```
浏览器 GET /api/sub (Bearer token)
  → 返回 https://<域名>/sub/<con_pass>
```

### 4. 客户端导入订阅（关键）
```
客户端 GET /sub/<con_pass>
  → 网关读 users 表校验 con_pass
  → 从 settings 表读协议参数，动态生成 RJHK 订阅 YAML
  → 返回带 Subscription-Userinfo 头的响应
```

### 5. 节点认证（自建 auth）
```
Hysteria2 客户端连接 UDP 443
  → HY2 server 发 POST http://127.0.0.1:8082/auth {"addr","auth","tx"}
  → rjhk-auth 查 users.con_pass，检查启用/到期
  → 返回 {"ok":true,"id":"username"}
```

### 6. 流量统计（自建回写）
```
rjhk-auth 每 30s 调 HY2 trafficStats API (127.0.0.1:9998 /traffic?clear=1)
  → 得到 {"username": {"tx":..,"rx":..}}
  → 按用户累加 download/upload 写回 users 表
```

## 数据源

- `airport.db/users`：账号、con_pass、quota、download/upload、设备数、到期、角色
- `airport.db/settings`：JWT_SECRET、TRAFFIC_SECRET、协议参数（端口跳变、Reality 公钥等）

## 半开连接防护

`gateway.py` 的 `TimeoutHTTPServer.get_request()` 对 socket 设置 10 秒超时，
避免恶意 TCP connect 不握手占住 accept 线程导致假死。

## 扩展点

- 加协议：在 `gateway.py` 的 `gen_subscription()` 里加节点模板
- 换 UI：改 `frontend/index.html`，API 不变
- 加功能：后端是标准 HTTP 端点，前端原生 JS
