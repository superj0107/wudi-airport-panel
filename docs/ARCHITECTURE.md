# 架构说明

## 解决的问题

后端代理面板（如 h-ui）通常自带 Web UI，但：
1. 品牌不可定制（前端编译进二进制）
2. 账号 API 不返回 `conPass`（连接密码），导致前端无法生成正确订阅链接
3. 反爬机制会拦截非浏览器 UA
4. 订阅响应依赖客户端 UA 判断格式

本项目用一个轻量网关解决以上问题，而不修改后端面板源码。

## 数据流

### 1. 登录

```
浏览器 POST /api/hui/auth/login {username, pass}
   → 网关转发到后端（浏览器 UA）
   → 后端验证（仅 admin 可登录）
   → 返回 JWT token，前端存 localStorage
```

### 2. 看仪表盘

```
浏览器 GET /api/hui/account/pageAccount
   → 网关注入 Bearer token + 浏览器 UA
   → 后端返回账号列表
   → 前端渲染
```

### 3. 取订阅链接（关键）

```
浏览器 GET /api/me/sub
   → 网关本地读 SQLite（不经过后端 API）
   → 返回 conPass
   → 前端拼出 https://<域名>/hui/<conPass>
```

### 4. 客户端导入订阅

```
客户端 GET /hui/<conPass>  (UA: clash-verge/...)
   → 网关透传 UA + Host 到后端
   → 后端按 UA 返回 Clash YAML / base64
   → 网关原样返回
```

## 为什么用 SQLite 直读 conPass

后端账号 API 刻意不返回 conPass（安全设计），但订阅链接必须包含它。
网关与后端同机部署，直接读本地数据库是最小改动、最安全的方案：
- 不修改后端源码
- 不新增数据库
- conPass 只通过本网关端点返回给已登录的管理员

## 半开连接防护

Python 的 SSL socket 在 `accept()` 里同步等待 TLS 握手。
若攻击者只 TCP connect 不握手，会占住 accept 线程导致服务假死。
本项目 `TimeoutHTTPServer.get_request()` 对socket 设置 10 秒超时，
超时自动断开，避免此类问题。

## 扩展点

- 换后端：只要后端有类似的账号 API + conPass 字段，改 `.env` 即可
- 换品牌：改 `frontend/index.html` 的 `BRAND_NAME`、CSS 变量
- 加功能：前端是原生 JS，网关端点都是标准 HTTP
