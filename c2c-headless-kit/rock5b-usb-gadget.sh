#!/usr/bin/env bash
set -euo pipefail

modprobe libcomposite || true
modprobe usb_f_acm || true
modprobe usb_f_ncm || true

if ! mountpoint -q /sys/kernel/config; then
    mount -t configfs none /sys/kernel/config || true
fi

G=/sys/kernel/config/usb_gadget/rock5b
if [[ ! -d "$G" ]]; then
    mkdir -p "$G"
    echo 0x1d6b > "$G/idVendor"
    echo 0x0104 > "$G/idProduct"
    echo 0x0100 > "$G/bcdDevice"
    echo 0x0200 > "$G/bcdUSB"
    echo 0xEF   > "$G/bDeviceClass"
    echo 0x02   > "$G/bDeviceSubClass"
    echo 0x01   > "$G/bDeviceProtocol"

    mkdir -p "$G/strings/0x409"
    echo "ROCK5B-3588" > "$G/strings/0x409/serialnumber"
    echo "Radxa" > "$G/strings/0x409/manufacturer"
    echo "ROCK 5B USB Serial + LAN" > "$G/strings/0x409/product"

    mkdir -p "$G/configs/c.1/strings/0x409"
    echo "CDC ACM Serial + NCM Network" > "$G/configs/c.1/strings/0x409/configuration"
    echo 500 > "$G/configs/c.1/MaxPower"

    mkdir -p "$G/functions/acm.usb0"
    ln -sf "$G/functions/acm.usb0" "$G/configs/c.1/acm.usb0"

    mkdir -p "$G/functions/ncm.usb0"
    echo "12:35:88:5b:00:02" > "$G/functions/ncm.usb0/dev_addr"
    echo "12:35:88:5b:00:01" > "$G/functions/ncm.usb0/host_addr"
    ln -sf "$G/functions/ncm.usb0" "$G/configs/c.1/ncm.usb0"
fi

UDC_NAME=""
for _ in $(seq 1 30); do
    UDC_NAME="$(ls -1 /sys/class/udc 2>/dev/null | head -n 1 || true)"
    if [[ -n "$UDC_NAME" ]]; then
        break
    fi
    sleep 0.5
done

if [[ -n "$UDC_NAME" ]]; then
    CUR_UDC="$(cat "$G/UDC" 2>/dev/null || true)"
    if [[ "$CUR_UDC" != "$UDC_NAME" ]]; then
        echo "$UDC_NAME" > "$G/UDC"
    fi
fi

# Dual/Triple subnet setup on usb0:
#   10.55.0.2/24     -> Direct Mac/Win11/Linux SSH (host auto-assigned 10.55.0.10 via usb0-dhcpd)
#   192.168.2.55/24  -> macOS Internet Sharing NAT subnet (gateway 192.168.2.1)
#   192.168.137.55/24-> Windows ICS NAT subnet (gateway 192.168.137.1)
for _ in $(seq 1 20); do
    if ip link show usb0 >/dev/null 2>&1; then
        ip link set usb0 up
        ip addr replace 10.55.0.2/24 dev usb0
        ip addr replace 192.168.2.55/24 dev usb0
        ip addr replace 192.168.137.55/24 dev usb0
        ip route replace default via 192.168.2.1 dev usb0 metric 500 || true
        break
    fi
    sleep 0.5
done

if [[ -e /dev/ttyGS0 ]]; then
    systemctl start --no-block serial-getty@ttyGS0.service || true
fi

systemctl start --no-block rock5b-usb-dhcpd.service || true

# Auto-detect 5V PC USB-C host vs dedicated 30W/60W PD wall charger after 2.5s
sleep 2.5
UDC_STATE="$(cat "/sys/class/udc/${UDC_NAME}/state" 2>/dev/null || echo "not attached")"
if [[ "$UDC_STATE" == "configured" || "$UDC_STATE" == "addressed" || "$UDC_STATE" == "suspended" ]]; then
    /usr/local/bin/rock5b-power c2c || true
else
    /usr/local/bin/rock5b-power full || true
fi
