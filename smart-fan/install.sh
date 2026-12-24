#!/usr/bin/env bash
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
    echo "Please run as root: sudo ./install.sh"
    exit 1
fi

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

install -m 0644 "${DIR}/smart-fan.json" /etc/smart-fan.json
install -m 0755 "${DIR}/smart-fan-daemon.py" /usr/local/sbin/smart-fan-daemon.py
install -m 0755 "${DIR}/smart-fan" /usr/local/bin/smart-fan
install -m 0644 "${DIR}/smart-fan.service" /etc/systemd/system/smart-fan.service

modprobe pwm_fan || true
systemctl daemon-reload
systemctl enable --now smart-fan.service
sleep 1.5
smart-fan status || true
