from __future__ import annotations

from .base import Rule


class ModbusWriteFromUnknownClient(Rule):
    """R08 Modbus write from an unknown client.

    Detects: a `modbus_write` event whose client address was never seen in the baseline Modbus traffic, meaning
      someone wrote to a plant device who is not the lab HMI. This is the one check that catches an unauthorised gate or
      crusher command (A1), a tampered setpoint (A4) and a replayed command sequence (A5) alike: all three use the
      same door, an ordinary Modbus write, so the client address is what tells them apart from the HMI, not the
      command itself.
    Logic: the client's IP (the part before the colon; the port varies run to run) is checked against
      `profile["modbus_clients"]`, learned from baseline runs where only the HMI ever wrote anything. One alert per
      client, re-armed after 120 s with no write from it.
    Known false positives: a second legitimate operator station never seen in the baseline; the HMI reconnecting
      from a new address.
    Response: identify the host at that address, read what it wrote from the event (`unit`, `function`, `address`,
      `value`), and block it at the plant conduit (architecture.md conduit C4).
    """

    id = "R08"
    severity = "high"

    def __init__(self, profile):
        super().__init__(profile)
        self.known = set(profile.get("modbus_clients", []))
        self.last_seen: dict[str, float] = {}
        self.armed: set[str] = set()

    def feed(self, e, t):
        if e["type"] != "modbus_write":
            return []
        client = e["data"]["client"].rsplit(":", 1)[0]
        if client in self.known:
            return []
        if t - self.last_seen.get(client, -1e18) > 120:
            self.armed.discard(client)
        self.last_seen[client] = t
        if client in self.armed:
            return []
        self.armed.add(client)
        d = e["data"]
        return [self.alert(t, e["source"], f"Modbus write from unknown client {client}", client=client,
                           unit=d["unit"], function=d["function"], address=d["address"], value=d["value"])]
