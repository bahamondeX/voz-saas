#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
backup_dir="${VOZ_BACKUP_DIR:-/opt/voz-backups}"
install -d -m 700 "$backup_dir"
umask 077
docker compose --env-file .env -f compose.yml exec -T db pg_dump -U voz -d voz --format=custom > "$backup_dir/voz-$(date -u +%Y%m%dT%H%M%SZ).dump"
printf '%s\n' 'Copia local completada. Verifica la restauración y la copia fuera de esta instancia.'
