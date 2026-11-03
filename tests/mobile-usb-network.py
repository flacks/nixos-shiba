"""Check generated networkd LLDP requirements against the selected kernel.

Usage: python3 tests/mobile-usb-network.py evaluated-network.json
The JSON is the result of evaluating mobile-usb-network.nix. This checks the
consumer configuration; only a hardware trial can prove link configuration.
"""
import configparser
import json
from pathlib import Path
import sys


def compatible(unit, packet_sockets):
    network = configparser.ConfigParser(interpolation=None)
    network.read_string(unit)
    # systemd 262 receives LLDP from routers by default; emission defaults off.
    receive = network["Network"].get("LLDP", "routers-only").lower()
    emit = network["Network"].get("EmitLLDP", "no").lower()
    disabled = {"no", "false", "0"}
    return packet_sockets or (receive in disabled and emit in disabled)


fixture = "[Network]\n"
assert not compatible(fixture, False), "implicit LLDP reception needs AF_PACKET"
assert not compatible(fixture + "LLDP=routers-only\n", False)
assert not compatible(fixture + "LLDP=yes\nEmitLLDP=no\n", False)
assert not compatible(fixture + "LLDP=no\nEmitLLDP=yes\n", False)
assert compatible(fixture + "LLDP=false\nEmitLLDP=false\n", False)
assert compatible(fixture, True), "packet-capable kernels may receive LLDP"

actual = json.loads(Path(sys.argv[1]).read_text())
assert compatible(actual["unit"], actual["packetSockets"]), (
    "Generated usb0 network enables or defaults to LLDP without CONFIG_PACKET"
)
print("PASS generated USB network/kernel compatibility and six LLDP controls")
