#!/usr/bin/env bash
# Dynamic C2C Host Proxy Detector & RTC-less HTTP Clock Sync
# Works with Clash / Mihomo / Surge / Sing-box / V2Ray ("Allow LAN" enabled on host 10.55.0.10)

set -euo pipefail

CONF="/etc/default/rock5b-c2c-proxy"
C2C_HOST_IP="10.55.0.10"
C2C_PROXY_PORTS="7890 7897 10808 10809"

if [[ -f "${CONF}" ]]; then
    # shellcheck disable=SC1090
    source "${CONF}"
fi

detect_proxy() {
    for port in ${C2C_PROXY_PORTS}; do
        if timeout 1 bash -c "</dev/tcp/${C2C_HOST_IP}/${port}" 2>/dev/null; then
            echo "http://${C2C_HOST_IP}:${port}"
            return 0
        fi
    done
    return 1
}

cmd="${1:-detect}"

case "${cmd}" in
    apt)
        if proxy="$(detect_proxy)"; then
            echo "${proxy}"
        else
            echo "DIRECT"
        fi
        ;;
    detect)
        detect_proxy || true
        ;;
    timesync)
        # ROCK 5B has no coin-cell RTC battery by default; without UDP NTP on C2C,
        # stale system clock breaks APT GPG / HTTPS TLS ("InRelease is not valid yet").
        for _ in 1 2 3 4 5; do
            if proxy="$(detect_proxy)"; then
                break
            fi
            sleep 1
        done
        if [[ -n "${proxy:-}" ]]; then
            http_date="$(curl -x "${proxy}" -fsSI --max-time 5 https://www.apple.com 2>/dev/null | awk 'tolower($1)=="date:" {sub(/^[Dd]ate:[[:space:]]*/, ""); sub(/\r$/, ""); print; exit}' || true)"
            if [[ -z "${http_date}" ]]; then
                http_date="$(curl -x "${proxy}" -fsSI --max-time 5 http://detectportal.firefox.com/canonical.html 2>/dev/null | awk 'tolower($1)=="date:" {sub(/^[Dd]ate:[[:space:]]*/, ""); sub(/\r$/, ""); print; exit}' || true)"
            fi
            if [[ -n "${http_date}" ]]; then
                date -u -s "${http_date}" >/dev/null
                echo "[c2c-proxy] Synced UTC clock via ${proxy}: $(date -u)"
            fi
        fi
        ;;
    tailscaled-exec)
        for _ in 1 2 3 4; do
            if proxy="$(detect_proxy)"; then
                export HTTP_PROXY="${proxy}"
                export HTTPS_PROXY="${proxy}"
                export ALL_PROXY="${proxy}"
                break
            fi
            sleep 0.5
        done
        # shellcheck disable=SC1091
        source /etc/default/tailscaled 2>/dev/null || true
        # shellcheck disable=SC2086
        exec /usr/sbin/tailscaled --state=/var/lib/tailscale/tailscaled.state --socket=/run/tailscale/tailscaled.sock --port="${PORT:-41641}" ${FLAGS:-}
        ;;
    *)
        echo "Usage: $0 {detect|apt|timesync|tailscaled-exec}" >&2
        exit 1
        ;;
esac
