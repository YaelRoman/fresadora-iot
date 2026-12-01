#!/usr/bin/env bash
# From the laptop: copy control/ to the Pi and install it.   ./control/deploy/deploy.sh [host]
set -euo pipefail
host="${1:-pi-iot}"
here="$(cd "$(dirname "$0")/.." && pwd)"
tar -C "$here" --exclude=__pycache__ --exclude='test_*.py' -czf - . | \
    ssh "$host" 'rm -rf /tmp/fresadora-control && mkdir -p /tmp/fresadora-control && tar -xzf - -C /tmp/fresadora-control && sudo bash /tmp/fresadora-control/deploy/install.sh'
