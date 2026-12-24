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
install -m 0755 "${DIR}/c2c-proxy-helper.sh" /usr/local/bin/c2c-proxy-helper.sh
install -m 0644 "${DIR}/c2c-profile-proxy.sh" /etc/profile.d/c2c-profile-proxy.sh
install -m 0644 "${DIR}/rock5b-usb-gadget.service" /etc/systemd/system/rock5b-usb-gadget.service
install -m 0644 "${DIR}/rock5b-usb-dhcpd.service" /etc/systemd/system/rock5b-usb-dhcpd.service
install -m 0644 "${DIR}/rock5b-c2c-timesync.service" /etc/systemd/system/rock5b-c2c-timesync.service

if [[ ! -f /etc/default/rock5b-c2c-proxy ]]; then
    cat > /etc/default/rock5b-c2c-proxy <<EOF
# Host IP on C2C USB NCM subnet and space-separated LAN proxy ports to probe
C2C_HOST_IP="10.55.0.10"
C2C_PROXY_PORTS="${C2C_PROXY_PORTS:-7890 7897 10808 10809}"
EOF
fi

cat > /etc/apt/apt.conf.d/99-c2c-auto-proxy <<'EOF'
Acquire::http::Proxy-Auto-Detect "/usr/local/bin/c2c-proxy-helper.sh";
Acquire::https::Proxy-Auto-Detect "/usr/local/bin/c2c-proxy-helper.sh";
EOF

# Note: APT passes target URL as $1 to Proxy-Auto-Detect; make wrapper symlink responding with 'apt' mode
cat > /usr/local/bin/c2c-apt-proxy <<'EOF'
#!/usr/bin/env bash
exec /usr/local/bin/c2c-proxy-helper.sh apt
EOF
chmod 0755 /usr/local/bin/c2c-apt-proxy
cat > /etc/apt/apt.conf.d/99-c2c-auto-proxy <<'EOF'
Acquire::http::Proxy-Auto-Detect "/usr/local/bin/c2c-apt-proxy";
Acquire::https::Proxy-Auto-Detect "/usr/local/bin/c2c-apt-proxy";
EOF

# If tailscaled is installed, add C2C dynamic proxy ExecStart wrapper drop-in
if [[ -f /lib/systemd/system/tailscaled.service ]] || command -v tailscaled >/dev/null 2>&1; then
    mkdir -p /etc/systemd/system/tailscaled.service.d
    cat > /etc/systemd/system/tailscaled.service.d/c2c-proxy.conf <<'EOF'
[Unit]
After=rock5b-usb-gadget.service rock5b-usb-dhcpd.service rock5b-c2c-timesync.service

[Service]
ExecStart=
ExecStart=/usr/local/bin/c2c-proxy-helper.sh tailscaled-exec
EOF
fi

DTB="$(find /boot -name 'rk3588-rock-5b.dtb' | head -n 1 || true)"
if [[ -n "${DTB}" ]] && command -v dtc >/dev/null 2>&1; then
    python3 "${DIR}/patch_dtb_c2c.py" "${DTB}"
fi

systemctl daemon-reload
systemctl enable rock5b-usb-gadget.service rock5b-usb-dhcpd.service rock5b-c2c-timesync.service
echo "Installed C2C Headless Kit! Reboot to activate single-cable USB Serial + LAN (10.55.0.2) + Host Proxy Auto-Detect."
