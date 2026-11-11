"""Test helper: wrap Modbus/TCP payloads in synthetic Ethernet/IPv4/TCP headers and write pcap or pcapng files.

These captures are synthetic. The payloads are the real bytes a pymodbus client sent, but the headers are built here,
so they exercise the reader and the checker, not a network stack. Real captures come from lab/capture.sh.
"""

from __future__ import annotations

import socket
import struct
from pathlib import Path

ETHERNET, NULL, RAW = 1, 0, 101


def _packet(link: int, src: str, sport: int, dst: str, dport: int, payload: bytes) -> bytes:
    tcp = struct.pack(">HHIIBBHHH", sport, dport, 1, 1, 5 << 4, 0x18, 65535, 0, 0) + payload
    ip = struct.pack(">BBHHHBBH4s4s", 0x45, 0, 20 + len(tcp), 0, 0, 64, 6, 0, socket.inet_aton(src), socket.inet_aton(dst))
    if link == ETHERNET:
        return b"\x02\x00\x00\x00\x00\x02\x02\x00\x00\x00\x00\x01" + b"\x08\x00" + ip + tcp
    if link == NULL:
        return struct.pack("<I", 2) + ip + tcp  # AF_INET, as Npcap writes it for loopback
    return ip + tcp


def write_pcap(path: Path, packets: list[tuple[float, str, int, str, int, bytes]], link: int = ETHERNET,
               ng: bool = False) -> None:
    """packets: (timestamp, src ip, src port, dst ip, dst port, tcp payload)."""
    frames = [(ts, _packet(link, *rest)) for ts, *rest in packets]
    out = bytearray()
    if not ng:
        out += struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, link)
        for ts, f in frames:
            out += struct.pack("<IIII", int(ts), int((ts % 1) * 1_000_000), len(f), len(f)) + f
    else:
        def block(btype: int, body: bytes) -> bytes:
            body += b"\x00" * (-len(body) % 4)
            return struct.pack("<II", btype, len(body) + 12) + body + struct.pack("<I", len(body) + 12)
        out += block(0x0A0D0D0A, struct.pack("<IHHq", 0x1A2B3C4D, 1, 0, -1))
        out += block(1, struct.pack("<HHI", link, 0, 65535))
        for ts, f in frames:
            t = int(ts * 1_000_000)
            out += block(6, struct.pack("<IIIII", 0, t >> 32, t & 0xFFFFFFFF, len(f), len(f)) + f)
    Path(path).write_bytes(bytes(out))
