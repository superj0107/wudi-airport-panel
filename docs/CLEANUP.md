# 服务器自动清理（scripts/server-cleanup.sh）

轻量、分级、可预览的服务器清理脚本。Python 无依赖，纯 bash。

## 设计原则

1. **默认 dry-run**：不设 `CLEAN_MODE=apply` 时只预览，不删任何东西
2. **白名单保护**：核心业务目录通过 `PROTECT_DIRS` 声明，脚本只报告不删除
3. **分级清理**：safe（无风险）/ moderate（含 docker）/ aggressive（只报告）
4. **独立容错**：每项清理失败不影响其它项，更不影响主服务
5. **全程日志**：每项记录占用、释放量，写到 `CLEAN_LOG`

## 清理项

| 级别 | 内容 | 风险 |
|---|---|---|
| safe | systemd journal（保留 30d）、apt 缓存、/tmp 过期文件（>7d） | 无 |
| moderate | 上述 + docker 悬空镜像/停止容器、过期日志轮转文件 | 低（不动运行中的容器/镜像） |
| aggressive | 上述 + 大文件排查报告（>100MB，30d 未访问） | 只报告，不删除 |

## 用法

```bash
# 预览（默认）
bash scripts/server-cleanup.sh

# 执行安全清理
CLEAN_MODE=apply bash scripts/server-cleanup.sh

# 执行含 docker 的中等清理
CLEAN_MODE=apply CLEAN_LEVEL=moderate bash scripts/server-cleanup.sh

# 自定义保留期与保护目录
CLEAN_MODE=apply \
CLEAN_KEEP_DAYS=14 \
CLEAN_JOURNAL_KEEP=60d \
PROTECT_DIRS="/opt/myapp/data /etc/myapp" \
  bash scripts/server-cleanup.sh
```

## systemd 定时部署

```bash
sudo cp scripts/server-cleanup.sh /opt/airport-panel/scripts/
sudo cp deploy/server-cleanup.{service,timer} /etc/systemd/system/
# 按需修改 service 里的 PROTECT_DIRS 与脚本路径
sudo systemctl daemon-reload
sudo systemctl enable --now server-cleanup.timer
systemctl list-timers server-cleanup.timer
```

默认每周日凌晨 3 点执行 safe 级清理（`RandomizedDelaySec=600` 避免整点扎堆）。

## 保护目录务必填写

编辑 `server-cleanup.service` 的 `PROTECT_DIRS`，把你的业务数据目录（数据库、证书、配置、订阅文件）都列进去。脚本会检查这些目录并报告其大小，但**永远不会删除它们**——不过明确声明是好习惯，便于审计。
