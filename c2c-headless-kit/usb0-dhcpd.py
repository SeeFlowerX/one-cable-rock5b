#!/usr/bin/env python3
"""
Minimal zero-gateway DHCP responder bound exclusively to usb0.
Hands out 10.55.0.10/24 to any connected macOS / Windows 11 / Linux host so
`ssh root@10.55.0.2` works plug-and-play without manual IP configuration,
while intentionally omitting Option 3 (Router) and Option 6 (DNS) so the host's
own Wi-Fi / Ethernet internet connection is never hijacked.
"""
import socket
import struct
import time

SERVER_IP = socket.inet_aton("10.55.0.2")
CLIENT_IP = socket.inet_aton("10.55.0.10")
SUBNET_MASK = socket.inet_aton("255.255.255.0")
BROADCAST_IP = socket.inet_aton("10.55.0.255")
MAGIC_COOKIE = b"\x63\x82\x53\x63"


def parse_options(opts: bytes):
    res = {}
    i = 0
    while i < len(opts):
        code = opts[i]
        if code == 255:
            break
        if code == 0:
            i += 1
            continue
        if i + 1 >= len(opts):
            break
        ln = opts[i + 1]
        res[code] = opts[i + 2 : i + 2 + ln]
        i += 2 + ln
    return res


def build_reply(req: bytes, msg_type: int) -> bytes:
    xid = req[4:8]
    flags = req[10:12]
    chaddr = req[28:44]
    pkt = bytearray(236)
    pkt[0] = 2  # BOOTREPLY
    pkt[1] = 1  # Ethernet
    pkt[2] = 6  # HLEN
    pkt[4:8] = xid
    pkt[10:12] = flags
    pkt[16:20] = CLIENT_IP
    pkt[20:24] = SERVER_IP
    pkt[28:44] = chaddr
    pkt += MAGIC_COOKIE
    pkt += bytes([53, 1, msg_type])                     # DHCP Message Type
    pkt += bytes([54, 4]) + SERVER_IP                   # Server Identifier
    pkt += bytes([51, 4]) + struct.pack("!I", 86400)    # Lease Time (24h)
    pkt += bytes([1, 4]) + SUBNET_MASK                  # Subnet Mask (no Option 3!)
    pkt += bytes([28, 4]) + BROADCAST_IP                # Broadcast Address
    pkt += b"\xff"
    return bytes(pkt)


def main():
    while True:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.setsockopt(socket.SOL_SOCKET, 25, b"usb0\x00")  # SO_BINDTODEVICE
            sock.bind(("0.0.0.0", 67))
            break
        except Exception:
            time.sleep(1.0)

    while True:
        try:
            data, _ = sock.recvfrom(1500)
            if len(data) < 240 or data[0] != 1 or data[236:240] != MAGIC_COOKIE:
                continue
            opts = parse_options(data[240:])
            mtype = opts.get(53, b"\x00")[0]
            if mtype == 1:  # DISCOVER -> OFFER
                sock.sendto(build_reply(data, 2), ("255.255.255.255", 68))
            elif mtype == 3:  # REQUEST -> ACK
                sock.sendto(build_reply(data, 5), ("255.255.255.255", 68))
        except Exception:
            time.sleep(0.2)


if __name__ == "__main__":
    main()
