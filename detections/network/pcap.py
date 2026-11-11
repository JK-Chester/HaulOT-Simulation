"""Minimal pcap / pcapng reader that yields the Modbus/TCP requests in a capture, with the standard library only.

Handles classic pcap (either byte order, microsecond or nanosecond) and pcapng; link types Ethernet (with VLAN tags),
BSD loopback (what Npcap gives for loopback on Windows), raw IP and Linux cooked; IPv4 only. It does not reassemble TCP
streams: a Modbus request is small and normally sits whole in one segment, and several requests in one segment are
handled. Modbus/TCP on IPv6 and requests split across segments are out of scope (see detections/network/README.md).
"""

from __future__ import annotations

import struct
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

ETHERNET, NULL, RAW, LOOP, SLL = 1, 0, 101, 108, 113
ADDRESS_FCS = {1, 2, 3, 4, 5, 6, 15, 16}  # function codes whose PDU starts with a 16-bit address


@dataclass(frozen=True)
class Request:
    ts: float
    client: str
    client_port: int
    server: str
    unit: int
    function: int
    address: int | None


def read_packets(path: str | Path) -> Iterator[tuple[float, bytes, int]]:
    """(timestamp, frame bytes, link type) for every packet in a pcap or pcapng file."""
    data = Path(path).read_bytes()
    if data[:4] == b"\x0a\x0d\x0d\x0a":
        yield from _pcapng(data)
        return
    magic = data[:4]
    ends = {b"\xd4\xc3\xb2\xa1": ("<", 1e-6), b"\xa1\xb2\xc3\xd4": (">", 1e-6),
            b"\x4d\x3c\xb2\xa1": ("<", 1e-9), b"\xa1\xb2\x3c\x4d": (">", 1e-9)}
    if magic not in ends:
        raise ValueError(f"{path}: not a pcap or pcapng file")
    e, unit = ends[magic]
    link = struct.unpack(e + "I", data[20:24])[0]
    pos = 24
    while pos + 16 <= len(data):
        sec, frac, incl, _ = struct.unpack(e + "IIII", data[pos:pos + 16])
        yield sec + frac * unit, data[pos + 16:pos + 16 + incl], link
        pos += 16 + incl


def _pcapng(data: bytes) -> Iterator[tuple[float, bytes, int]]:
    pos, e, ifaces = 0, "<", []  # ifaces: (link type, seconds per tick)
    while pos + 12 <= len(data):
        btype = struct.unpack("<I", data[pos:pos + 4])[0]
        if btype == 0x0A0D0D0A:  # section header: its byte-order magic fixes the endianness of the section
            e = "<" if data[pos + 8:pos + 12] == b"\x4d\x3c\x2b\x1a" else ">"
            ifaces = []
        btype, blen = struct.unpack(e + "II", data[pos:pos + 8])
        body = data[pos + 8:pos + blen - 4]
        if btype == 1:  # interface description
            link, res = struct.unpack(e + "HxxI", body[:8])[0], 6
            opts = body[8:]
            while len(opts) >= 4:
                code, olen = struct.unpack(e + "HH", opts[:4])
                if code == 0:
                    break
                if code == 9 and olen >= 1:  # if_tsresol
                    res = opts[4]
                opts = opts[4 + (olen + 3) // 4 * 4:]
            ifaces.append((link, 2.0 ** -(res & 0x7F) if res & 0x80 else 10.0 ** -res))
        elif btype == 6 and ifaces:  # enhanced packet
            iid, hi, lo, cap, _ = struct.unpack(e + "IIIII", body[:20])
            link, tick = ifaces[iid] if iid < len(ifaces) else ifaces[0]
            yield ((hi << 32) | lo) * tick, body[20:20 + cap], link
        pos += blen
        if blen < 12:
            break


def _tcp(frame: bytes, link: int):
    """(src ip, src port, dst ip, dst port, payload) of an IPv4 TCP frame, else None."""
    if link == ETHERNET and len(frame) >= 14:
        off, ethertype = 14, struct.unpack(">H", frame[12:14])[0]
        while ethertype in (0x8100, 0x88A8) and len(frame) >= off + 4:  # VLAN tags
            ethertype, off = struct.unpack(">H", frame[off + 2:off + 4])[0], off + 4
        if ethertype != 0x0800:
            return None
    elif link in (NULL, LOOP):
        off = 4
    elif link == RAW:
        off = 0
    elif link == SLL and len(frame) >= 16:
        off = 16 if struct.unpack(">H", frame[14:16])[0] == 0x0800 else len(frame)
    else:
        return None
    ip = frame[off:]
    if len(ip) < 20 or ip[0] >> 4 != 4 or ip[9] != 6:
        return None
    ihl, total = (ip[0] & 15) * 4, struct.unpack(">H", ip[2:4])[0]
    if struct.unpack(">H", ip[6:8])[0] & 0x1FFF:  # a later fragment
        return None
    tcp = ip[ihl:total]
    if len(tcp) < 20:
        return None
    sport, dport = struct.unpack(">HH", tcp[:4])
    return ".".join(map(str, ip[12:16])), sport, ".".join(map(str, ip[16:20])), dport, tcp[(tcp[12] >> 4) * 4:]


def requests(path: str | Path, port: int = 5020) -> Iterator[Request]:
    """Every Modbus/TCP request (client to the server port) in a capture. Responses are ignored."""
    for ts, frame, link in read_packets(path):
        t = _tcp(frame, link)
        if not t or t[3] != port:
            continue
        src, sport, dst, _, payload = t
        pos = 0
        while pos + 8 <= len(payload):  # MBAP header (7 bytes) plus at least the function code
            _, pid, ln, unit = struct.unpack(">HHHB", payload[pos:pos + 7])
            if pid != 0 or ln < 2 or pos + 6 + ln > len(payload):
                break
            fc = payload[pos + 7]
            addr = struct.unpack(">H", payload[pos + 8:pos + 10])[0] if fc in ADDRESS_FCS and ln >= 4 else None
            yield Request(ts, src, sport, dst, unit, fc, addr)
            pos += 6 + ln
