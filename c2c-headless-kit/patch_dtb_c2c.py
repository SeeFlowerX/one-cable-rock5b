#!/usr/bin/env python3
"""
Patch mainline Linux 6.12+/6.18+ rk3588-rock-5b.dtb so usb@fc000000 operates
reliably as a USB 2.0 High-Speed peripheral on both USB-C cable orientations
without FUSB302 PD renegotiation VBUS drops.
"""
import re
import shutil
import subprocess
import sys
from pathlib import Path


def patch_dtb(dtb_path: Path):
    bak = dtb_path.with_suffix(".dtb.orig")
    if not bak.exists():
        shutil.copy2(dtb_path, bak)
    dts = subprocess.check_output(
        ["dtc", "-I", "dtb", "-O", "dts", str(bak)],
        text=True,
        stderr=subprocess.DEVNULL,
    )

    m_u2 = re.search(r"otg-port\s*\{[^}]*?phandle\s*=\s*<(0x[0-9a-fA-F]+)>;", dts, flags=re.S)
    if not m_u2:
        raise RuntimeError("Could not locate usb2phy@0 otg-port phandle in DTB")
    u2_phandle = m_u2.group(1)

    usb_re = re.compile(r"(\tusb@fc000000 \{\n)(.*?)(\n\t\};\n)", flags=re.S)
    m_usb = usb_re.search(dts)
    if not m_usb:
        raise RuntimeError("Could not locate usb@fc000000 node in DTB")

    body = m_usb.group(2)
    # Capture endpoint phandle if present so we remove dangling remote-endpoint reference
    m_ep = re.search(r"port\s*\{.*?\bphandle\s*=\s*<(0x[0-9a-fA-F]+)>;.*?\};", body, flags=re.S)
    ep_phandle = m_ep.group(1) if m_ep else None

    body = re.sub(r'\tdr_mode\s*=\s*"[^"]+";', f'\tdr_mode = "peripheral";\n\t\tmaximum-speed = "high-speed";', body)
    body = re.sub(r"\tphys\s*=\s*<[^>]+>;", f"\tphys = <{u2_phandle}>;", body)
    body = re.sub(r'\tphy-names\s*=\s*"[^"]+";', '\tphy-names = "usb2-phy";', body)
    body = re.sub(r"\n\t\tusb-role-switch;", "", body)
    body = re.sub(r"\n\t\tport\s*\{.*?\n\t\t\};", "", body, flags=re.S)

    patched = dts[: m_usb.start()] + m_usb.group(1) + body + m_usb.group(3) + dts[m_usb.end() :]
    if ep_phandle:
        patched = patched.replace(f"remote-endpoint = <{ep_phandle}>;\n", "")

    subprocess.run(
        ["dtc", "-I", "dts", "-O", "dtb", "-o", str(dtb_path)],
        input=patched,
        text=True,
        check=True,
        stderr=subprocess.DEVNULL,
    )
    print(f"Patched {dtb_path} (backup at {bak}, u2phy0_otg={u2_phandle})")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} /boot/dtb/rockchip/rk3588-rock-5b.dtb")
        sys.exit(1)
    patch_dtb(Path(sys.argv[1]))
