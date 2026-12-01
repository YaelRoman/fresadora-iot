#!/usr/bin/env bash
# Despliega los flujos de la fresadora en la Raspberry:
#   1. genera flows.json (node build.mjs)
#   2. respalda flows.json, flows_cred.json y settings.js de la Pi
#   3. detiene Node-RED, sustituye solo los nodos fr_*, guarda la credencial MQTT
#      cifrada, ajusta settings.js (httpNodeAuth) y arranca Node-RED
# Uso:  ./deploy.sh [host-ssh]        (por omisión: pi-iot)
# Requiere en la Pi: /etc/fresadora/credenciales.env con MQTT_NODERED_PASS,
# DASHBOARD_USER y DASHBOARD_PASS (solo root lo lee; aquí nunca se imprime).
set -euo pipefail
cd "$(dirname "$0")"
PI="${1:-pi-iot}"
REMOTO=/tmp/fr-deploy

node build.mjs
ssh "$PI" "rm -rf $REMOTO && mkdir -p $REMOTO"
scp -q flows.json tools/fusionar.js tools/ajustes.js "$PI:$REMOTO/"
ssh "$PI" "set -euo pipefail
  cd ~/.node-red
  R=backup-fresadora-\$(date +%Y%m%d-%H%M%S)
  mkdir -p \$R && cp -p flows.json flows_cred.json settings.js \$R/
  # conserva el respaldo más antiguo (el original) y los 12 más recientes
  ls -d backup-fresadora-* | sort | tail -n +2 | head -n -12 | xargs -r rm -rf
  sudo systemctl stop nodered
  sudo cat /etc/fresadora/credenciales.env | node $REMOTO/fusionar.js $REMOTO/flows.json
  sudo cat /etc/fresadora/credenciales.env | node $REMOTO/ajustes.js
  chmod 600 settings.js flows_cred.json
  sudo systemctl start nodered
  rm -rf $REMOTO
  for i in \$(seq 1 40); do
    if curl -s -o /dev/null http://127.0.0.1:1880/; then break; fi; sleep 1
  done
  sleep 2
  journalctl -u nodered --since '-40s' --no-pager -o cat | grep -E 'Started flows|Stopped flows|\\[error\\]|\\[warn\\]|rror' | tail -n 15 || true
  echo \"respaldo: ~/.node-red/\$R\"
"
