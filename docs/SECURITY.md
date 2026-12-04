# 安全注意事项

## 敏感信息管理

| 项 | 存放位置 | 是否可提交 |
|---|---|---|
| JWT_SECRET | `airport.db` settings 表（自动生成） | ❌ 绝不可 |
| TRAFFIC_SECRET | `airport.db` settings 表（自动生成） | ❌ 绝不可 |
| 用户 con_pass / 密码哈希 | `airport.db` users 表 | ❌ |
| TLS 私钥 | 服务器本地 | ❌ |
| 订阅链接 | 运行时从 DB 生成 | ❌ |
| 域名 | `.env.example` 占位符 | ✅ |

`.gitignore` 已屏蔽 `.env`、`*.db`、`*.pem`、`*.key`、`*.crt` 等。提交前务必检查：

```bash
git status
git diff --cached
git ls-files | grep -E '\.(env|db|pem|key|crt)$'   # 应无输出
```

## 部署加固清单

- [ ] 认证服务（8082）与流量服务（9998）只监听 `127.0.0.1`
- [ ] 安全组只放通必要端口（80/443 TCP、UDP 443/端口跳变、9443 Reality）
- [ ] 关闭 SSH 密码登录，改用密钥
- [ ] 管理员密码 16 位以上
- [ ] 开启 HTTPS
- [ ] 定期备份 `airport.db`

## 成员权限设计

- **管理员**：可登录，查看/创建/启停所有成员，看系统状态
- **普通成员**：登录只看自己信息，通过订阅链接使用节点
- 订阅链接含 con_pass，等同于钥匙，不要公开发布

## 网关端点

| 路径 | 用途 | 鉴权 |
|---|---|---|
| `POST /api/login` | 登录 | 公开（带密码） |
| `GET /api/me` | 自己的信息 | 需 JWT |
| `GET /api/sub` | 自己的订阅 | 需 JWT |
| `GET /api/nodes` | 节点列表 | 需 JWT |
| `GET /api/traffic` | 流量明细 | 需 JWT |
| `GET /api/sysinfo` | 系统状态 | 需 JWT |
| `GET /api/admin/users` | 成员列表 | 需管理员 JWT |
| `POST /api/admin/toggle/<id>` | 启停成员 | 需管理员 JWT |
| `GET /sub/<con_pass>` | 订阅 | 凭 con_pass（链接本身即钥匙） |

### con_pass 端点的鉴权

网关用自有 `JWT_SECRET` 本地校验 token：无 token / 伪造签名 / 过期 → 401；
普通成员越权 → 403；管理员可查任意账号。

任何新增的"查 conPass / 查订阅链接"端点都必须走同一套鉴权。
