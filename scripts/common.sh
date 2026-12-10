#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

ensure_env() {
  if [ ! -f .env ]; then
    cp .env.example .env
    pw="$(head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 24)"
    sed -i.bak "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=${pw}/" .env && rm -f .env.bak
    echo "已生成 .env（含随机数据库密码）。"
  fi
}
load_env() { set -a; . ./.env; set +a; }
