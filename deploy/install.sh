#!/usr/bin/env bash
# 机场管理面板 · systemd 部署脚本
# 用法：sudo bash deploy/install.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$ROOT/.env"
SERVICE_NAME="airport-panel"

echo "==> 检查配置"
if [ ! -f "$ENV_FILE" ]; then
  echo "缺少 .env，请先 cp .env.example .env 并填写"; exit 1
fi
# shellcheck disable=SC1090
set -a; . "$ENV_FILE"; set +a

echo "==> 安装前端"
mkdir -p "${INDEX_PATH%/*}"
cp "$ROOT/frontend/index.html" "$INDEX_PATH"

echo "==> 创建 systemd unit"
cat > "/etc/systemd/system/${SERVICE_NAME}.service" <<UNIT
[Unit]
Description=Airport Management Panel Gateway
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
EnvironmentFile=$ENV_FILE
ExecStart=/usr/bin/python3 $ROOT/backend/gateway.py
Restart=always
RestartSec=3
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=$ROOT

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable --now "$SERVICE_NAME"

echo "==> 状态"
systemctl status "$SERVICE_NAME" --no-pager | head -8
echo "完成。访问 http(s)://${PUBLIC_DOMAIN}/"
