"""The address guard. Every attack script reaches the network only through this module, and it fails CLOSED: any doubt
raises GuardError before a single packet is sent. Everything here targets the simulated lab only.

Rules (see docs/security/phase4_design_note.md):
* literal IP addresses only, never hostnames, so there is no name lookup to be redirected;
* loopback is allowed; a private (RFC 1918) address is allowed only inside a network the operator names with
  --allow-net, and that network must itself be RFC 1918 private;
* wildcard, broadcast, multicast, link-local, reserved and every public address are refused whatever the flags say;
* start time, duration and request rate have hard ceilings.
"""

from __future__ import annotations

import ipaddress

RFC1918 = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
MAX_START_S, MAX_DURATION_S, MAX_FLOOD_S, MAX_FLOOD_RATE = 3600.0, 600.0, 30.0, 200.0


class GuardError(Exception):
    pass


def _ip(text: str, what: str):
    try:
        return ipaddress.ip_address(text)
    except ValueError:
        raise GuardError(f"{what} {text!r} is not a literal IP address (hostnames are never resolved)") from None


def parse_allowed(allow_nets: list[str] | None) -> list:
    nets = []
    for n in allow_nets or []:
        try:
            net = ipaddress.ip_network(n, strict=False)
        except ValueError:
            raise GuardError(f"--allow-net {n!r} is not a network") from None
        if net.version != 4 or not any(net.subnet_of(p) for p in RFC1918):
            raise GuardError(f"--allow-net {n} is not inside a private (RFC 1918) range")
        nets.append(net)
    return nets


def check_address(text: str, allow_nets: list[str] | None = None, what: str = "target"):
    """Return the address if it is safe to use, else raise GuardError."""
    ip = _ip(text, what)
    if ip.is_loopback:  # checked first: ::1 is also (correctly) flagged reserved by Python's ipaddress module
        return ip
    if ip.is_unspecified or ip.is_multicast or ip.is_link_local or ip.is_reserved or \
            (ip.version == 4 and ip == ipaddress.ip_address("255.255.255.255")):
        raise GuardError(f"{what} {text} is a wildcard, broadcast, multicast, link-local or reserved address")
    if any(ip in net for net in parse_allowed(allow_nets)):
        return ip
    raise GuardError(f"{what} {text} is not loopback and not inside an allowed lab network "
                     "(name the host-only network with --allow-net, for example 192.168.56.0/24)")


def check_window(start_at: float, duration: float, flood: bool = False) -> None:
    if not 0 <= start_at <= MAX_START_S:
        raise GuardError(f"--start-at must be between 0 and {MAX_START_S:.0f} seconds")
    limit = MAX_FLOOD_S if flood else MAX_DURATION_S
    if not 0 < duration <= limit:
        raise GuardError(f"--duration must be between 0 and {limit:.0f} seconds for this attack")


def connect(host: str, port: int, allow_nets: list[str] | None = None, source_ip: str | None = None):
    """A connected pymodbus client to a guarded target. The only way attack code opens a connection."""
    check_address(host, allow_nets)
    if source_ip:
        check_address(source_ip, allow_nets, what="source address")
    try:
        from pymodbus.client import ModbusTcpClient
    except ImportError:
        raise GuardError('pymodbus is not installed: pip install -e ".[modbus]"') from None
    client = ModbusTcpClient(host, port=port, source_address=(source_ip, 0) if source_ip else None,
                             timeout=3, retries=0)
    if not client.connect():
        raise GuardError(f"cannot connect to {host}:{port}; is the lab running with --modbus?")
    return client
