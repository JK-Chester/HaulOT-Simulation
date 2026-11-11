<#
.SYNOPSIS
  Capture the lab's Modbus/TCP traffic to out\pcap\<Name>.pcapng with tshark (Windows).

.EXAMPLE
  .\lab\capture.ps1 -Name baseline            # loopback, port 5020
  .\lab\capture.ps1 -Name baseline -Interface 5 -Port 5020

.NOTES
  UNTESTED on the development machine (Wireshark and Npcap are not installed there). Needs Wireshark with Npcap. For
  loopback traffic Npcap offers "Adapter for loopback traffic capture"; run `tshark -D` to see the interface numbers.
  Stop with Ctrl+C. The filter keeps only the lab port. Never capture on a shared network.
#>
param(
  [Parameter(Mandatory = $true)][string]$Name,
  [string]$Interface = "",
  [int]$Port = 5020
)
$ErrorActionPreference = "Stop"
if (-not (Get-Command tshark -ErrorAction SilentlyContinue)) {
  throw "tshark not found. Install Wireshark (with Npcap) and make sure tshark is on PATH."
}
if (-not $Interface) {
  $line = & tshark -D | Where-Object { $_ -match "loopback" } | Select-Object -First 1
  if (-not $line) { throw "No loopback interface found. Run 'tshark -D' and pass -Interface <number>." }
  $Interface = ($line -split "\.")[0]
}
New-Item -ItemType Directory -Force -Path out\pcap | Out-Null
$out = "out\pcap\$Name.pcapng"
Write-Host "capturing tcp port $Port on interface $Interface to $out (Ctrl+C to stop)"
& tshark -i $Interface -f "tcp port $Port" -w $out
