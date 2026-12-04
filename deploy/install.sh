#!/usr/bin/env bash
# RJHK 机场系统 · systemd 部署脚本（自有三服务）
# 用法：sudo bash deploy/install.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$ROOT/.env"

echo "==> 检查配置"
if [ ! -f "$ENV_FILE" ]; then
  echo "缺少 .env，请先 cp .env.example .env 并填写"; exit 1
fi
set -a; . "$ENV_FILE"; set +a

RJHK_DB="${RJHK_DB:-/opt/rjhk/airport.db}"
INDEX_PATH="${INDEX_PATH:-/opt/rjhk/index.html}"
PUBLIC_DOMAIN="${PUBLIC_DOMAIN:-localhost}"
AUTH_PORT="${AUTH_PORT:-8082}"
STATS_URL="${STATS_URL:-http://127.0.0.1:9998}"

echo "==> 初始化自有数据库"
python3 "$ROOT/backend/init_db.py"

echo "==> 安装前端"
mkdir -p "${INDEX_PATH%/*}"
cp "$ROOT/frontend/index.html" "$INDEX_PATH"
cp "$ROOT/backend/gateway.py" "${INDEX_PATH%/*}/gateway.py"
cp "$ROOT/backend/auth.py" "${INDEX_PATH%/*}/auth.py"

# trafficStats secret 从自有库读
STATS_SECRET=$(python3 -c "import sqlite3;c=sqlite3.connect('$RJHK_DB');print(c.execute('select value from settings where key=\"TRAFFIC_SECRET\"').fetchone()[0])")

echo "==> 创建 systemd units"
cat > /etc/systemd/system/rjhk-auth.service <<UNIT
[Unit]
Description=RJHK auth + traffic stats service
After=network.target
[Service]
Type=simple
Environment=RJHK_DB=$RJHK_DB
Environment=AUTH_PORT=$AUTH_PORT
Environment=STATS_URL=$STATS_URL
Environment=STATS_SECRET=$STATS_SECRET
ExecStart=/usr/bin/python3 ${INDEX_PATH%/*}/auth.py
Restart=always
RestartSec=3
[Install]
WantedBy=multi-user.target
UNIT

cat > /etc/systemd/system/rjhk-gateway.service <<UNIT
[Unit]
Description=RJHK Airport Gateway (self-hosted)
After=network.target rjhk-auth.service
[Service]
Type=simple
Environment=RJHK_DB=$RJHK_DB
Environment=HTTP_PORT=${HTTP_PORT:-80}
Environment=TLS_PORT=${TLS_PORT:-0}
Environment=CRT_PATH=${CRT_PATH:-}
Environment=KEY_PATH=${KEY_PATH:-}
Environment=INDEX_PATH=$INDEX_PATH
Environment=PUBLIC_DOMAIN=$PUBLIC_DOMAIN
Environment=BRAND_NAME=${BRAND_NAME:-RJHK 机场}
ExecStart=/usr/bin/python3 ${INDEX_PATH%/*}/gateway.py
Restart=always
RestartSec=3
LimitNOFILE=65535
[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable --now rjhk-auth.service rjhk-gateway.service

echo "==> 状态"
systemctl is-active rjhk-auth rjhk-gateway
echo "完成。访问 https://${PUBLIC_DOMAIN}/"
echo "提示：HY2 节点需在自己的配置中把 auth.url 指向 http://127.0.0.1:${AUTH_PORT}/auth"
