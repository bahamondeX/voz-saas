#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
test -f .env || { echo 'Falta deploy/.env (solo administrador).'; exit 1; }
chmod 600 .env
if test -f .env.ob-auth; then chmod 600 .env.ob-auth; fi
docker compose --env-file .env -f compose.yml config --quiet
docker compose --env-file .env -f compose.yml build
docker compose --env-file .env -f compose.yml up -d db
docker compose --env-file .env -f compose.yml run --rm api /app/.venv/bin/python -m voz.admin init-db
docker compose --env-file .env -f compose.yml up -d
docker compose --env-file .env -f compose.yml ps
