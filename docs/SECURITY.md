# 安全注意事项

## 敏感信息管理

| 项 | 存放位置 | 是否可提交 |
|---|---|---|
| 管理员 token | `.env` / systemd EnvironmentFile | ❌ 绝对不可 |
| 数据库路径 | `.env` | ❌ |
| TLS 私钥 | 服务器本地（如 `/etc/ssl/private/`） | ❌ |
| 订阅链接 / conPass | 不落盘到仓库；由网关运行时从 DB 读取 | ❌ |
| 域名 | `.env.example` 中用占位符 | ✅ 占位符可以 |

`.gitignore` 已屏蔽 `.env`、`*.db`、`*.pem`、`*.key`、`*.crt` 等。提交前务必执行：

```bash
git status
git diff --cached
git ls-files | grep -E '\.(env|db|pem|key|crt)$'   # 应无输出
```

## 部署加固清单

- [ ] 后端面板只监听 `127.0.0.1`（`BACKEND_URL=http://127.0.0.1:PORT`）
- [ ] 安全组只放通必要端口（HTTP 80 / HTTPS 443 / 节点 UDP 端口）
- [ ] 关闭无用的 SSH 密码登录，改用密钥
- [ ] 修改默认管理员密码为 16 位以上随机串
- [ ] 开启 HTTPS（`TLS_PORT` 非 0 + 有效证书）
- [ ] 定期备份数据库（账号与流量数据）

## 成员权限设计

- **管理员**：可登录管理后台，查看所有成员与用量，创建/删除成员
- **普通成员**：不能登录后台（后端登录逻辑通常限定 admin），仅通过订阅链接使用节点
- 分发给成员的订阅链接含连接密码，**不要公开发布**

## 网关端点

| 路径 | 用途 | 敏感级别 |
|---|---|---|
| `/api/hui/auth/login` | 管理员登录 | 公开（带密码） |
| `/api/hui/account/*` | 账号管理（注入 token） | 需登录 |
| `/api/me/sub` | 管理员自己的 conPass | **需 JWT**（后端签发） |
| `/api/sub/<id>` | 指定成员 conPass | **需 JWT**；普通成员只能查自己 |
| `/hui/<conPass>` | 订阅（透传） | 凭 conPass（即订阅链接本身是钥匙） |

### conPass 端点的鉴权（重要）

网关用后端同一把 `JWT_SECRET`（从数据库读取）本地校验 token：
- 无 token / 伪造签名 / 过期 → `401 login required`
- 普通成员查他人 → `403 forbidden`
- 管理员可查任意账号

**历史教训**：初版 conPass 端点未鉴权，任意人访问 `/api/sub/1` 即可拿到管理员订阅链接。
修好后务必保持：任何新增的"查 conPass / 查订阅链接"端点都必须走同一套鉴权。
