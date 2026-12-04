# RJHK 机场系统 · 自托管

一个完全自有、零外部依赖的机场系统：用户门户 + 管理后台 + HY2/Reality 节点控制面。
Python 标准库实现，无第三方运行时依赖，适合部署在小内存 VPS（512MB 亦可）。

## 特性

- **完全自有**：账号、认证、订阅、流量统计全部用自己的数据库和服务，不依赖任何第三方面板
- **RJHK 协议栈**：Hysteria2/QUIC 主通道 + VLESS Reality TCP 兜底 + 端口跳跃 + 多 SNI 伪装
- **自有认证**：HY2 HTTP auth 自研服务，按 con_pass 校验、到期/设备数检查
- **自有流量统计**：直接读 HY2 trafficStats API，按用户回写到自有库
- **完整 UI**：用户端（仪表盘/订阅/节点/流量/客户端/邀请）+ 管理端（成员管理）
- **动态订阅**：从自有配置生成多档订阅，带 Subscription-Userinfo 头
- **零第三方依赖**：Python 标准库，低内存占用

## 架构

```
用户浏览器 / 代理客户端
    │  HTTPS (443)
    ▼
网关 gateway.py（本项目，自有）
    ├── 静态 UI（index.html）
    ├── /api/login, /api/me, /api/sub, /api/nodes, /api/traffic
    ├── /api/admin/*   → 成员管理（仅管理员）
    └── /sub/<con_pass> → 动态生成 RJHK 订阅 YAML
    │
    ├── 自有 SQLite（airport.db）：账号 / 流量 / 设置
    │
    ├── rjhk-auth.py（自建认证服务，127.0.0.1:8082）
    │     ├── HY2 HTTP auth 校验 con_pass
    │     └── 定时读 HY2 trafficStats → 回写流量
    │
    └── 节点进程
          ├── rjhk-hysteria（Hysteria2，UDP 443，auth→8082）
          └── xray（VLESS Reality，TCP 9443，兜底）
```

**没有任何外部面板、没有反向代理、没有注入管理员 token 的中间层。**

## 组件

| 文件 | 作用 |
|---|---|
| `backend/gateway.py` | 自有网关：API + 订阅生成 + 静态 UI |
| `backend/auth.py` | 自建 HY2 认证 + 流量统计回写 |
| `frontend/index.html` | 用户端 + 管理端 UI |
| `deploy/install.sh` | systemd 部署脚本 |
| `docs/ARCHITECTURE.md` | 架构与数据流 |
| `docs/SECURITY.md` | 安全注意事项 |
| `docs/rjhk/` | RJHK 协议栈方案、对标 KPI、速度调优报告 |

## 快速开始

```bash
# 1. 克隆
git clone <repo> rjhk-airport && cd rjhk-airport

# 2. 初始化自有库（从旧系统迁移账号，或无旧系统则建空库）
python3 backend/init_db.py

# 3. 配置环境变量（域名、证书、品牌），见 .env.example

# 4. 部署三个 systemd 服务
sudo bash deploy/install.sh

# 5. 访问
https://your-domain.example.com/
```

## 目录结构

```
.
├── backend/
│   ├── gateway.py        # 自有网关（API + 订阅 + UI）
│   └── auth.py           # 自建 HY2 认证 + 流量统计
├── frontend/
│   └── index.html        # 完整版 UI（用户端 + 管理端）
├── deploy/
│   └── install.sh        # systemd 部署脚本
├── scripts/
│   └── conpass-helper.py # conPass 查询辅助
├── tests/
│   └── test_gateway.py   # 基础单测
├── docs/
│   ├── ARCHITECTURE.md
│   ├── SECURITY.md
│   └── rjhk/             # RJHK 协议栈文档
├── .env.example
├── .gitignore
└── README.md
```

## 安全须知

1. 绝不把 `.env` 或任何真实凭据提交到仓库（已在 `.gitignore` 屏蔽）
2. 认证与流量服务只监听 `127.0.0.1`
3. 订阅链接包含连接密码，等同于钥匙，请妥善分发
4. HTTPS 必须开启，避免密码明文传输
5. 定期备份 `airport.db`（账号与流量数据）

详见 [docs/SECURITY.md](docs/SECURITY.md)。

## License

私有项目，仅供授权使用。
