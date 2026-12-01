#!/usr/bin/env bash
# Copy the panel firmware to the ESP32 and restart it.
#   ./deploy.sh [puerto]        (default /dev/ttyUSB0; or PORT=... MPREMOTE=...)
set -euo pipefail
cd "$(dirname "$0")"
PORT="${1:-${PORT:-/dev/ttyUSB0}}"
MPREMOTE="${MPREMOTE:-$(command -v mpremote || echo "$HOME/fresadora-venv/bin/mpremote")}"

if [ ! -f secrets.py ]; then
  echo "Falta esp32/secrets.py (copie secrets.example.py y ponga los valores reales)." >&2
  exit 1
fi

"$MPREMOTE" connect "$PORT" \
  cp panel_logic.py :panel_logic.py + \
  cp secrets.py :secrets.py + \
  cp boot.py :boot.py + \
  cp main.py :main.py + \
  reset
echo "Listo: el panel se reinicio con el firmware nuevo."
echo "Consola: $MPREMOTE connect $PORT   (Ctrl-C detiene el panel; se reinicia solo a los 5 min o con Ctrl-D)"
