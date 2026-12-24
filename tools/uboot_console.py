#!/usr/bin/env python3
import argparse
import glob
import os
import struct
import sys
import time
import zlib
import serial


IGNORE_PORTS = {
    "/dev/cu.Bluetooth-Incoming-Port",
    "/dev/cu.debug-console",
}


def find_usbmodem(timeout=25.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        ports = sorted(glob.glob("/dev/cu.usbmodem*"))
        for p in ports:
            if p not in IGNORE_PORTS:
                return p
        time.sleep(0.25)
    raise TimeoutError("Timed out waiting for /dev/cu.usbmodem* to appear")


def open_uboot(port):
    ser = serial.Serial()
    ser.port = port
    ser.baudrate = 115200
    ser.timeout = 0.2
    ser.dtr = True
    ser.rts = True
    ser.open()
    ser.dtr = True
    ser.rts = True
    time.sleep(0.2)
    return ser


def read_until_prompt(ser, timeout=15.0):
    buf = bytearray()
    deadline = time.time() + timeout
    while time.time() < deadline:
        chunk = ser.read(4096)
        if chunk:
            buf.extend(chunk)
            if buf.endswith(b"=> ") or b"\n=> " in buf[-16:] or b"\r=> " in buf[-16:]:
                return buf.decode("utf-8", errors="replace")
        else:
            time.sleep(0.05)
    return buf.decode("utf-8", errors="replace")


def sync_prompt(ser):
    # Drain initial banner / ROCK5B_USBACM_READY, or nudge prompt with newline
    time.sleep(0.3)
    ser.write(b"\r")
    ser.flush()
    out = read_until_prompt(ser, timeout=5.0)
    if "=>" not in out:
        ser.write(b"\r")
        ser.flush()
        out += read_until_prompt(ser, timeout=5.0)
    return out


def run_cmd(ser, cmd, timeout=20.0):
    ser.reset_input_buffer()
    ser.write((cmd + "\r").encode("utf-8"))
    ser.flush()
    return read_until_prompt(ser, timeout=timeout)


def cmd_exec(args):
    port = args.port or find_usbmodem(timeout=args.wait)
    print(f"[Connected to {port}]", file=sys.stderr)
    with open_uboot(port) as ser:
        banner = sync_prompt(ser)
        if args.show_banner and banner.strip():
            print(banner)
        for cmd in args.commands:
            print(f"\n--- CMD: {cmd} ---")
            out = run_cmd(ser, cmd, timeout=args.timeout)
            print(out, end="" if out.endswith("\n") else "\n")


def cmd_read_file(args):
    """Load an ext4 file into RAM at 0x10000000 and dump exact bytes via md.b."""
    port = args.port or find_usbmodem(timeout=args.wait)
    print(f"[Connected to {port}]", file=sys.stderr)
    with open_uboot(port) as ser:
        sync_prompt(ser)
        run_cmd(ser, "pci enum; nvme scan", timeout=15.0)
        size_out = run_cmd(ser, f"ext4size {args.interface} {args.devpart} {args.remote_path}", timeout=10.0)
        if "=>" not in size_out:
            raise RuntimeError(f"Failed ext4size: {size_out}")
        val_out = run_cmd(ser, "printenv filesize", timeout=5.0)
        # Parse filesize=1a4 (hex in U-Boot!)
        filesize = None
        for line in val_out.splitlines():
            line = line.strip()
            if line.startswith("filesize="):
                filesize = int(line.split("=", 1)[1].strip(), 16)
                break
        if filesize is None:
            raise RuntimeError(f"Could not read filesize for {args.remote_path}:\n{size_out}\n{val_out}")

        load_out = run_cmd(ser, f"ext4load {args.interface} {args.devpart} 0x10000000 {args.remote_path}", timeout=15.0)
        dump_out = run_cmd(ser, f"md.b 0x10000000 0x{filesize:x}", timeout=30.0)

        data = bytearray()
        for line in dump_out.splitlines():
            line = line.strip()
            if ":" in line and len(line.split(":", 1)[0]) == 8:
                addr_str, rest = line.split(":", 1)
                try:
                    int(addr_str, 16)
                except ValueError:
                    continue
                # md.b format: "10000000: 64 65 66 ...    default..."
                hex_part = rest[:50].strip().split()
                for hb in hex_part[:16]:
                    if len(hb) == 2:
                        try:
                            data.append(int(hb, 16))
                        except ValueError:
                            break
        data = bytes(data[:filesize])
        if len(data) != filesize:
            raise RuntimeError(f"Expected {filesize} bytes, parsed {len(data)} bytes:\n{dump_out}")

        # Verify CRC32 with U-Boot
        expected_crc = zlib.crc32(data) & 0xFFFFFFFF
        crc_out = run_cmd(ser, f"crc32 0x10000000 0x{filesize:x}", timeout=10.0)
        if f"{expected_crc:08x}" not in crc_out.lower():
            raise RuntimeError(f"CRC32 mismatch! Python={expected_crc:08x}, U-Boot:\n{crc_out}")

        if args.output == "-":
            sys.stdout.buffer.write(data)
        else:
            with open(args.output, "wb") as f:
                f.write(data)
            print(f"Saved {len(data)} bytes (CRC32 {expected_crc:08x}) to {args.output}", file=sys.stderr)


def cmd_write_file(args):
    """Upload a small local file into U-Boot RAM at 0x10000000, verify CRC32, and write via ext4write."""
    with open(args.local_path, "rb") as f:
        data = f.read()
    filesize = len(data)
    expected_crc = zlib.crc32(data) & 0xFFFFFFFF

    port = args.port or find_usbmodem(timeout=args.wait)
    print(f"[Connected to {port}]", file=sys.stderr)
    with open_uboot(port) as ser:
        sync_prompt(ser)
        run_cmd(ser, "pci enum; nvme scan", timeout=15.0)

        # Pad to 4-byte boundary for mw.l
        padded = data + b"\x00" * ((4 - (filesize % 4)) % 4)
        base = 0x10000000
        for offset in range(0, len(padded), 4):
            word = struct.unpack("<I", padded[offset:offset + 4])[0]
            out = run_cmd(ser, f"mw.l 0x{base + offset:08x} 0x{word:08x} 1", timeout=5.0)
            if "=>" not in out:
                raise RuntimeError(f"mw.l failed at offset {offset}: {out}")

        crc_out = run_cmd(ser, f"crc32 0x{base:08x} 0x{filesize:x}", timeout=10.0)
        print(crc_out, file=sys.stderr)
        if f"{expected_crc:08x}" not in crc_out.lower():
            raise RuntimeError(
                f"ABORTING WRITE: RAM CRC32 mismatch! Expected {expected_crc:08x}, got:\n{crc_out}"
            )

        print(f"RAM CRC32 verified ({expected_crc:08x}, {filesize} bytes). Writing to {args.remote_path}...", file=sys.stderr)
        w_out = run_cmd(
            ser,
            f"ext4write {args.interface} {args.devpart} 0x{base:08x} {args.remote_path} 0x{filesize:x}",
            timeout=20.0,
        )
        print(w_out)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", default=None)
    p.add_argument("--wait", type=float, default=25.0)
    sub = p.add_subparsers(dest="sub", required=True)

    pe = sub.add_parser("exec")
    pe.add_argument("--timeout", type=float, default=20.0)
    pe.add_argument("--show-banner", action="store_true")
    pe.add_argument("commands", nargs="+")
    pe.set_defaults(func=cmd_exec)

    pr = sub.add_parser("read-file")
    pr.add_argument("interface")
    pr.add_argument("devpart")
    pr.add_argument("remote_path")
    pr.add_argument("output")
    pr.set_defaults(func=cmd_read_file)

    pw = sub.add_parser("write-file")
    pw.add_argument("local_path")
    pw.add_argument("interface")
    pw.add_argument("devpart")
    pw.add_argument("remote_path")
    pw.set_defaults(func=cmd_write_file)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
