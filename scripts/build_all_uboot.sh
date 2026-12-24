#!/usr/bin/env bash
# ==============================================================================
# Build all 4 U-Boot firmware variants for Radxa ROCK 5B (RK3588):
#   1. prebuilt/u-boot-acm-admin-471/472.bin    (USB ACM Serial + NVMe SMART/Format)
#   2. prebuilt/u-boot-ums-ro-471/472.bin       (Read-only bad-block-tolerant UMS)
#   3. prebuilt/u-boot-rockusb-fast-471/472.bin (64KB-buffered 30MiB/s Rockusb)
#   4. prebuilt/u-boot-spi-c2c.bin              (C2C-safe Mainline SPI NOR U-Boot)
#
# Supports macOS (via Docker) and Linux (native or cross-compile / --docker).
# ==============================================================================
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PATCH_DIR="${ROOT_DIR}/patches"
OUT_DIR="${ROOT_DIR}/prebuilt"
RKBIN_DIR="${ROOT_DIR}/rkbin"
UBOOT_DIR="${ROOT_DIR}/u-boot"

UBOOT_REPO="${UBOOT_REPO:-https://source.denx.de/u-boot/u-boot.git}"
UBOOT_REF="${UBOOT_REF:-ece349ad}"
RKBIN_REPO="${RKBIN_REPO:-https://github.com/rockchip-linux/rkbin.git}"
UMS_PART="${UMS_PART:-0:2}"
DOCKER_IMAGE="${DOCKER_IMAGE:-local/rock5b-uboot-builder}"

USE_DOCKER=0
if [[ "$(uname -s)" == "Darwin" ]] || [[ "${1:-}" == "--docker" ]]; then
  USE_DOCKER=1
fi

mkdir -p "${OUT_DIR}"

echo "==> [1/6] Preparing rkbin blobs (BL31 + RK3588 DDR TPL)..."
if [[ ! -d "${RKBIN_DIR}/bin/rk35" ]]; then
  git clone --depth 1 --filter=blob:none --sparse "${RKBIN_REPO}" "${RKBIN_DIR}"
  git -C "${RKBIN_DIR}" sparse-checkout set bin/rk35
fi

BL31_ELF="$(ls -1 "${RKBIN_DIR}"/bin/rk35/rk3588_bl31_v*.elf | sort -V | tail -n 1)"
DDR_BIN="$(ls -1 "${RKBIN_DIR}"/bin/rk35/rk3588_ddr_lp4_2112MHz_lp5_2400MHz_v*.bin | sort -V | tail -n 1)"

echo "==> [2/6] Preparing mainline U-Boot source & applying patches..."
if [[ ! -d "${UBOOT_DIR}/.git" ]]; then
  git clone "${UBOOT_REPO}" "${UBOOT_DIR}"
  git -C "${UBOOT_DIR}" checkout "${UBOOT_REF}"
fi

for pf in "${PATCH_DIR}"/*.patch; do
  if ! git -C "${UBOOT_DIR}" apply --reverse --check "${pf}" >/dev/null 2>&1; then
    echo "    Applying $(basename "${pf}")..."
    git -C "${UBOOT_DIR}" apply "${pf}"
  else
    echo "    Already applied: $(basename "${pf}")"
  fi
done

ensure_docker_builder() {
  if docker image inspect "${DOCKER_IMAGE}" >/dev/null 2>&1; then
    return
  fi
  docker build -t "${DOCKER_IMAGE}" - <<'EOF'
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    bc bison build-essential ca-certificates device-tree-compiler flex \
    gcc-aarch64-linux-gnu git gnupg libgnutls28-dev libssl-dev \
    python3 python3-dev python3-pyelftools python3-setuptools swig uuid-dev \
    && rm -rf /var/lib/apt/lists/*
EOF
}

run_uboot_make() {
  local script="$1"
  if [[ "${USE_DOCKER}" -eq 1 ]]; then
    ensure_docker_builder
    docker run --rm \
      -v "${ROOT_DIR}:/work" \
      -w /work/u-boot \
      "${DOCKER_IMAGE}" \
      bash -euo pipefail -c "${script}"
  else
    (cd "${UBOOT_DIR}" && bash -euo pipefail -c "${script}")
  fi
}

BL31_REL="../rkbin/bin/rk35/$(basename "${BL31_ELF}")"
DDR_REL="../rkbin/bin/rk35/$(basename "${DDR_BIN}")"

COMMON_BASE="
  ARCH_ARGS=''
  if [[ \"\$(uname -m)\" != 'aarch64' && \"\$(uname -m)\" != 'arm64' ]]; then
    ARCH_ARGS='CROSS_COMPILE=aarch64-linux-gnu-'
  fi
  make \${ARCH_ARGS} rock5b-rk3588_defconfig
  ./scripts/config --enable CONFIG_ROCKCHIP_MASKROM_IMAGE
  ./scripts/config --disable CONFIG_TYPEC_TCPM
  ./scripts/config --disable CONFIG_TYPEC_FUSB302
  ./scripts/config --enable CONFIG_USB_GADGET
  ./scripts/config --enable CONFIG_USB_GADGET_DOWNLOAD
  ./scripts/config --enable CONFIG_USB_FUNCTION_ACM
  ./scripts/config --enable CONFIG_USB_FUNCTION_ROCKUSB
  ./scripts/config --enable CONFIG_CMD_ROCKUSB
  ./scripts/config --enable CONFIG_USB_FUNCTION_MASS_STORAGE
  ./scripts/config --enable CONFIG_CMD_USB_MASS_STORAGE
  ./scripts/config --enable CONFIG_CONSOLE_MUX
  ./scripts/config --enable CONFIG_SYS_CONSOLE_IS_IN_ENV
"

echo "==> [3/6] Building Variant 1: USB CDC ACM + NVMe Admin U-Boot..."
run_uboot_make "${COMMON_BASE}
  ./scripts/config --set-val CONFIG_BOOTDELAY 1
  ./scripts/config --enable CONFIG_USE_PREBOOT
  ./scripts/config --set-str CONFIG_PREBOOT 'setenv stdin serial,usbacm; setenv stdout serial,usbacm; setenv stderr serial,usbacm'
  ./scripts/config --set-str CONFIG_BOOTCOMMAND 'echo ROCK5B_NVME_ADMIN_READY'
  make \${ARCH_ARGS} olddefconfig
  make -j\"\$(nproc)\" \${ARCH_ARGS} BL31='${BL31_REL}' ROCKCHIP_TPL='${DDR_REL}'
  cp -f u-boot-rockchip-usb471.bin ../prebuilt/u-boot-acm-admin-471.bin
  cp -f u-boot-rockchip-usb472.bin ../prebuilt/u-boot-acm-admin-472.bin
"

echo "==> [4/6] Building Variant 2: Read-Only Bad-Block-Tolerant UMS U-Boot..."
run_uboot_make "
  ARCH_ARGS=''
  if [[ \"\$(uname -m)\" != 'aarch64' && \"\$(uname -m)\" != 'arm64' ]]; then
    ARCH_ARGS='CROSS_COMPILE=aarch64-linux-gnu-'
  fi
  ./scripts/config --disable CONFIG_USE_PREBOOT
  ./scripts/config --disable CONFIG_CMD_UMS_ABORT_KEYED
  ./scripts/config --set-val CONFIG_BOOTDELAY 0
  ./scripts/config --set-str CONFIG_BOOTCOMMAND 'pci enum; nvme scan; while true; do ums 0 nvme ${UMS_PART}; done'
  make \${ARCH_ARGS} olddefconfig
  make -j\"\$(nproc)\" \${ARCH_ARGS} BL31='${BL31_REL}' ROCKCHIP_TPL='${DDR_REL}'
  cp -f u-boot-rockchip-usb471.bin ../prebuilt/u-boot-ums-ro-471.bin
  cp -f u-boot-rockchip-usb472.bin ../prebuilt/u-boot-ums-ro-472.bin
"

echo "==> [5/6] Building Variant 3: 64KB High-Speed Rockusb NVMe Flasher U-Boot..."
run_uboot_make "
  ARCH_ARGS=''
  if [[ \"\$(uname -m)\" != 'aarch64' && \"\$(uname -m)\" != 'arm64' ]]; then
    ARCH_ARGS='CROSS_COMPILE=aarch64-linux-gnu-'
  fi
  ./scripts/config --disable CONFIG_USE_PREBOOT
  ./scripts/config --set-val CONFIG_BOOTDELAY 0
  ./scripts/config --set-str CONFIG_BOOTCOMMAND 'pci enum; nvme scan; while true; do rockusb 0 nvme 0; done'
  make \${ARCH_ARGS} olddefconfig
  make -j\"\$(nproc)\" \${ARCH_ARGS} BL31='${BL31_REL}' ROCKCHIP_TPL='${DDR_REL}'
  cp -f u-boot-rockchip-usb471.bin ../prebuilt/u-boot-rockusb-fast-471.bin
  cp -f u-boot-rockchip-usb472.bin ../prebuilt/u-boot-rockusb-fast-472.bin
"

echo "==> [6/6] Building Variant 4: C2C-Safe Mainline SPI NOR Flash U-Boot..."
run_uboot_make "${COMMON_BASE}
  ./scripts/config --set-val CONFIG_BOOTDELAY 2
  ./scripts/config --enable CONFIG_USE_PREBOOT
  ./scripts/config --set-str CONFIG_PREBOOT 'setenv stdin serial,usbacm; setenv stdout serial,usbacm; setenv stderr serial,usbacm'
  ./scripts/config --set-str CONFIG_BOOTCOMMAND 'pci enum; nvme scan; sysboot nvme 0:1 any 0x00e00000 /boot/extlinux/extlinux.conf; bootflow scan -lb'
  make \${ARCH_ARGS} olddefconfig
  make -j\"\$(nproc)\" \${ARCH_ARGS} BL31='${BL31_REL}' ROCKCHIP_TPL='${DDR_REL}'
  cp -f u-boot-rockchip-spi.bin ../prebuilt/u-boot-spi-c2c.bin
"

ls -lh "${OUT_DIR}"/*.bin
echo "==> All 4 firmware variants built successfully!"
