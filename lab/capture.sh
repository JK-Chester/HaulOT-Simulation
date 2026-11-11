#!/usr/bin/env bash
# Capture the lab's Modbus/TCP traffic to out/pcap/<name>.pcapng (or .pcap with tcpdump).
#
#   lab/capture.sh <name> [interface] [port]        e.g.  lab/capture.sh baseline lo 5020
#
# UNTESTED on the development machine (no capture tools installed there). Run it where the traffic is: on loopback for a
# single machine, or on the host-only interface inside the capture VM. Stop with Ctrl+C. Capturing usually needs root.
# The filter keeps only the lab port, so nothing else on the host is recorded. Never capture on a shared network.
set -euo pipefail
name=${1:?usage: lab/capture.sh <name> [interface] [port]}
iface=${2:-lo}   # macOS loopback is lo0
port=${3:-5020}
mkdir -p out/pcap
if command -v tshark >/dev/null 2>&1; then
  out="out/pcap/${name}.pcapng"
  echo "capturing tcp port ${port} on ${iface} to ${out} (Ctrl+C to stop)"
  exec tshark -i "$iface" -f "tcp port ${port}" -w "$out"
elif command -v tcpdump >/dev/null 2>&1; then
  out="out/pcap/${name}.pcap"
  echo "capturing tcp port ${port} on ${iface} to ${out} (Ctrl+C to stop)"
  exec tcpdump -i "$iface" -nn -w "$out" "tcp port ${port}"
else
  echo "install tshark (Wireshark) or tcpdump" >&2
  exit 1
fi
