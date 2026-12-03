# 机场管理面板

一个轻量、可自托管的机场用户门户 + 管理后台。基于 Python 标准库构建，无第三方运行时依赖，适合部署在小内存 VPS（512MB 亦可）。

## 特性

- **品牌化用户门户**：仪表盘、节点列表、订阅中心、使用说明
- **完整管理后台**：总览、成员管理、系统设置、节点信息、订阅、运维速查
- **多客户端订阅**：一个链接自动适配 Clash Verge / Clash Meta / Stash / Shadowrocket / v2rayNG / Hiddify / sing-box
- **按用户流量统计**：实时准确（依赖后端面板的 trafficStats 能力）
- **端口跳跃**：支持 UDP 多端口重定向，抗按端口限速
- **HTTPS 支持**：可使用自有证书或 ACME 证书
- **零第三方依赖**：Python 标准库，低内存占用

## 架构

```
用户浏览器
    │  HTTPS
    ▼
网关 gateway.py（本项目）
    ├── 静态前端（index.html）
    ├── /api/*    → 反代后端 API（注入管理员 token）
    ├── /hui/*    → 透传订阅（保持客户端 UA）
    └── /api/me/sub, /api/sub/<id> → 本地读库返回 conPass
    │
    ▼
后端代理面板（如 h-ui，独立部署，仅内网可达）
    ├── 账号 / 流量 / 在线统计
    └── hysteria2 进程（trafficStats + HTTP auth）
```

## 快速开始

```bash
# 1. 克隆
git clone <your-private-repo-url> airport-panel
cd airport-panel

# 2. 配置
cp .env.example .env
vim .env                      # 填入后端地址、token、域名、证书路径等

# 3. 部署（systemd）
sudo bash deploy/install.sh

# 4. 访问
https://your-domain.example.com/
```

## 目录结构

```
.
├── backend/
│   └── gateway.py        # 轻量 API 网关（Python 标准库）
├── frontend/
│   └── index.html        # 品牌前端（原生 HTML/CSS/JS）
├── deploy/
│   └── install.sh        # systemd 部署脚本
├── scripts/
│   └── conpass-helper.py # conPass 查询辅助脚本
├── tests/
│   └── test_gateway.py   # 基础单测
├── docs/
│   ├── ARCHITECTURE.md   # 架构说明
│   └── SECURITY.md       # 安全注意事项
├── .env.example
├── .gitignore
└── README.md
```

## 安全须知

1. **绝不把 `.env` 或任何真实凭据提交到仓库**（已在 `.gitignore` 屏蔽）
2. 后端管理面板只监听 `127.0.0.1`，不要暴露到公网
3. 管理员密码建议 16 位以上；普通成员不需要登录后台，只需订阅链接
4. 订阅链接包含连接密码，等同于钥匙，请妥善分发
5. HTTPS 建议开启，避免密码明文传输

详见 [docs/SECURITY.md](docs/SECURITY.md)。

## License

私有项目，仅供授权使用。
