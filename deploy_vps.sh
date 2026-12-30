#!/usr/bin/env bash
# Ubuntu / Debian VPS da 24/7 systemd servisi sifatida o'rnatish skripti
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE_NAME="superbot"
CURRENT_USER="$(whoami)"

echo "=== 1. Python muhitini tayyorlash ==="
sudo apt-get update -y
sudo apt-get install -y python3 python3-venv python3-pip

cd "$APP_DIR"
python3 -m venv venv
./venv/bin/pip install --upgrade pip
./venv/bin/pip install -r requirements.txt

if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "DIQQAT: .env fayli yaratildi. Avval 'nano .env' bilan BOT_TOKEN va ID larni kiriting, so'ng skriptni qayta ishga tushiring!"
  exit 1
fi

echo "=== 2. Systemd 24/7 servisini yaratish ==="
sudo tee "/etc/systemd/system/${SERVICE_NAME}.service" >/dev/null <<EOF
[Unit]
Description=Super Telegram Bot (@Bepulingiliztilibot)
After=network.target

[Service]
Type=simple
User=${CURRENT_USER}
WorkingDirectory=${APP_DIR}
ExecStart=${APP_DIR}/venv/bin/python ${APP_DIR}/bot.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable "${SERVICE_NAME}"
sudo systemctl restart "${SERVICE_NAME}"

echo "=== Tayyor! Holatni tekshirish: ==="
sudo systemctl status "${SERVICE_NAME}" --no-pager
