#!/usr/bin/env bash
# Install or update fresadora-control on the Pi. Run ON the Pi, from the copied control/ folder:
#   sudo ./deploy/install.sh
# Idempotent. Keeps /etc/fresadora/control.env if it already exists.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"

groupadd -f fresadora
id fresadora >/dev/null 2>&1 || useradd -r -g fresadora -d /var/lib/fresadora -s /usr/sbin/nologin fresadora
usermod -aG gpio fresadora 2>/dev/null || true

install -d -m 2775 -o fresadora -g fresadora /var/lib/fresadora /var/lib/fresadora/trabajos \
    /var/lib/fresadora/diario /var/lib/fresadora/subidas
install -d -m 750 /etc/fresadora
install -d -m 755 /opt/fresadora /opt/fresadora/fresadora /opt/fresadora/tools

install -m 644 "$here"/srm20.py "$here"/sim.py "$here"/usb_linux.py /opt/fresadora/
install -m 644 "$here"/fresadora/*.py /opt/fresadora/fresadora/
install -m 644 "$here"/tools/pi_spike.py "$here"/tools/e2e_check.py "$here"/tools/doctor.py /opt/fresadora/tools/
install -m 644 "$here"/deploy/99-srm20.rules /etc/udev/rules.d/99-srm20.rules
udevadm control --reload && udevadm trigger --subsystem-match=usb || true

if [ ! -f /etc/fresadora/control.env ]; then
    install -m 600 "$here"/deploy/control.env.example /etc/fresadora/control.env
    if [ -f /etc/fresadora/credenciales.env ]; then
        pass="$(sed -n 's/^MQTT_CONTROL_PASS=//p' /etc/fresadora/credenciales.env)"
        sed -i "s|^MQTT_PASS=.*|MQTT_PASS=${pass}|" /etc/fresadora/control.env
    else
        echo "EDIT /etc/fresadora/control.env: set MQTT_PASS" >&2
    fi
fi
chmod 600 /etc/fresadora/control.env

install -m 644 "$here"/deploy/fresadora-control.service /etc/systemd/system/fresadora-control.service
systemctl daemon-reload
systemctl enable fresadora-control >/dev/null 2>&1
systemctl restart fresadora-control
sleep 2
systemctl --no-pager --lines=8 status fresadora-control || true
