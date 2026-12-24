#!/usr/bin/env bash
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
    echo "Please run as root: sudo ./install.sh"
    exit 1
fi

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

cat > /etc/modules-load.d/rock5b-headless.conf <<'EOF'
pwm_fan
libcomposite
usb_f_acm
usb_f_ncm
EOF

mkdir -p /etc/NetworkManager/conf.d
cat > /etc/NetworkManager/conf.d/99-unmanaged-usb0.conf <<'EOF'
[keyfile]
unmanaged-devices=interface-name:usb0
EOF

install -m 0755 "${DIR}/rock5b-usb-gadget.sh" /usr/local/sbin/rock5b-usb-gadget.sh
install -m 0755 "${DIR}/usb0-dhcpd.py" /usr/local/sbin/usb0-dhcpd.py
install -m 0755 "${DIR}/rock5b-power" /usr/local/bin/rock5b-power
install -m 0644 "${DIR}/rock5b-usb-gadget.service" /etc/systemd/system/rock5b-usb-gadget.service
install -m 0644 "${DIR}/rock5b-usb-dhcpd.service" /etc/systemd/system/rock5b-usb-dhcpd.service

DTB="$(find /boot -name 'rk3588-rock-5b.dtb' | head -n 1 || true)"
if [[ -n "${DTB}" ]] && command -v dtc >/dev/null 2>&1; then
    python3 "${DIR}/patch_dtb_c2c.py" "${DTB}"
fi

systemctl daemon-reload
systemctl enable rock5b-usb-gadget.service rock5b-usb-dhcpd.service
echo "Installed C2C Headless Kit! Reboot to activate single-cable USB Serial + LAN (10.55.0.2)."
