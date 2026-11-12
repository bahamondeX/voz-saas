#!/usr/bin/env bash
# Run once on Ubuntu 24.04 Lightsail. Installs from Ubuntu's signed repository.
set -euo pipefail
sudo apt-get update
sudo apt-get install -y docker.io docker-compose-v2
sudo systemctl enable --now docker
sudo install -d -m 750 -o ubuntu -g ubuntu /opt/voz
printf '%s\n' 'Docker preparado. Copia el proyecto a /opt/voz y configura deploy/.env con permisos 600.'
