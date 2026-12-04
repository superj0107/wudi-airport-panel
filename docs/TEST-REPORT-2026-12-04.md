# 完整测试报告（2026-12-04）

## 测试范围与结果汇总

| 类别 | 数量 | 结果 |
|---|---|---|
| 后端单元测试 | 11 | 全过 |
| API 端点矩阵 | 19 | 全过 |
| 对抗性安全测试 | 9 | 全过 |
| 对抗审查回归测试 | 5 | 全过 |
| **后端合计** | **44** | **全过**（另有 5 项早期测试合并计数，unittest 汇总 49 项） |
| 用户端 UI 自动化 | 12 | 全过 |
| 管理端 UI 自动化 | 16 | 全过 |
| 日期弹窗 UI 自动化 | 10 | 全过 |
| **UI 合计** | **38** | **全过** |
| 端到端代理链路 | 2 次 | code=200，流量正确回写 |
| 生产公网端点 | 8 | 全 200/code=0 |

测试方式：Python unittest（真实 HTTP 服务）、ego-browser（真实 Chromium 浏览器）、curl 经代理下载服务器本地测速文件、公网 HTTPS 实测。

## 后端测试详情

### 单元测试（test_gateway.py）
JWT 签发/校验、过期 token、伪造签名、无 Bearer、订阅生成含正确节点与 password、无 Reality 密钥时不引用幽灵节点、用户名规则、配额边界、成员 token 无 admin。

### API 端点矩阵（test_api_matrix.py）
- 登录：成功/错误密码/不存在用户/con_pass 登录
- 鉴权：5 个用户 API 无 token 均 401；管理 API 无 token 403；带 token 全 200
- 管理端点：列表、创建边界（短用户名/负配额/设备数 0 和 101）、重名、编辑不存在、停用自己、删除管理员、重置不存在用户
- 订阅：YAML 正确 + Subscription-Userinfo 头、错误 con_pass 404、路径穿越 404
- 静态：根路径返回 HTML、未知 API 404

### 对抗测试（test_adversarial.py）
伪造 token、超大 body（20 万字符备注截断不崩）、畸形 JSON（服务不崩）、非法路径 id、SQL 注入用户名、订阅鉴权、登录用户枚举防护。

### 对抗审查回归（test_regression.py）
对抗审查中发现的两个真实 bug 的回归测试：
1. 永久账号（expire_time=253370736000000）访问 `/api/me` 曾抛 OSError 返回 500 → 修复后显示"永久"
2. 任意路径（`/favicon.ico`、`/random/path`、`/etc/passwd`、`/api/../secret`）曾全部返回 UI → 修复后 404

## UI 自动化详情

### 用户端（12 项，普通成员登录）
登录页、成员登录成功、管理入口对成员隐藏、仪表盘四张卡片、环形流量图、系统指标加载、订阅页 URL 与说明、节点列表、流量明细、6 个客户端入口、邀请链接、退出清 token。

### 管理端（16 项，管理员登录）
管理员入口显示、成员列表、所有操作按钮、日期弹窗打开、快捷"3 个月"、日历选日、创建成员（配额正确、无 1970 日期）、编辑配额/设备数、启停状态变更、重置流量为 0、删除成员、普通成员访问管理 API 返回 403。

### 日期弹窗（10 项）
弹窗按钮存在且非原生 date、默认标签、弹窗打开、4 个快捷选项、快捷回填、日历渲染 31 天、自定义日期、永久选项、创建后显示"永久"而非 `-9999`。

## 测试中发现并修复的真实 bug

1. **订阅引用幽灵节点**：无 Reality 密钥时 proxy-groups 仍引用 `RJHK-REALITY-9443`，客户端会报节点不存在 → 改为动态引用
2. **新建成员到期显示 1970**：JS 把毫秒当秒处理 → 修正时间戳单位
3. **刷新后管理入口消失**：UI 顶层 await 导致整个 script 解析失败（所有 JS 函数不存在）→ 包进 async IIFE
4. **快捷选项标签错误**：dataset.v 是字符串，`days===90` 严格相等失败 → 转数字
5. **永久账号 `/api/me` 500**：哨兵值传给 time.localtime 溢出 → 加 try/except + 阈值判断
6. **任意路径返回 UI**：静态路由兜底太宽 → 只允许 `/` 和 `/index.html`

## 端到端代理链路

用本地 sing-box 连生产 HY2（UDP 443，自建 auth 8082），下载服务器本地 32MB 测速文件：

- `code=200`，TTFB 正常，下载成功
- 自有库流量从 `199446542/7104364` 涨到 `203410222/341207800`，证明认证→转发→流量回写全链路工作

## 生产公网验证

```
GET  /                          -> 200 (HTML UI)
GET  /sub/<con_pass>            -> 200 (YAML, 9 个 RJHK 节点, Subscription-Userinfo 头)
POST /api/login                 -> code=0
GET  /api/me                    -> code=0, expire=9999-01-01
GET  /api/sub                   -> code=0
GET  /api/nodes                 -> code=0
GET  /api/traffic               -> code=0
GET  /api/sysinfo               -> code=0
GET  /api/admin/users           -> code=0
GET  /random/path               -> 404 (对抗修复生效)
```

服务状态：`rjhk-auth / rjhk-gateway / rjhk-hysteria / xray` 全 active，旧面板单元已 masked。

## 审查说明

本轮对抗性审查由 dsh 自审完成，**非独立引擎交叉检查**（本会话未注册 subagent_claude_code / subagent_codex 工具）。发现 2 个真实 bug 已修复并加回归测试。
