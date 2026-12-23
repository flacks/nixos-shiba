# SPDX-License-Identifier: GPL-2.0-only
"""Correlate the PMU checkpoints with Wi-Fi power-off on a private UART capture."""
import re
import sys

PHASES = ("init", "enter", "notifiers", "devices", "syscore")
MARKER = b"shiba-off "
POWER = b"wifi_platform_set_power = "
RESTART = b"reboot: Restarting system with command 'bootloader'"


def read_events(lines):
    words = []
    powered = pending = None
    stop = []
    restarted = False
    for line in lines:
        line = line.rstrip(b"\r\n")
        if MARKER in line:
            row = line.partition(MARKER)[2]
            m = re.fullmatch(rb"([a-z]+) ([0-9a-f]{8})", row)
            if not m or len(words) == len(PHASES) or m[1].decode() != PHASES[len(words)]:
                raise ValueError("Missing, repeated or malformed shutdown sample")
            if m[2] == b"ffffffff":
                raise ValueError("Invalid PMU read")
            if len(words) == 1 and (not powered or pending is not None):
                raise ValueError("Wi-Fi power-on unconfirmed at restart entry")
            words.append(int(m[2], 16))
        elif not words:
            # Capture can start on NixOS before the USB boot of this kernel.
            continue
        elif POWER in line:
            m = re.fullmatch(rb"([01]), (delay|sleep done): ([0-9]+) msec",
                             line.partition(POWER)[2])
            if not m or restarted:
                raise ValueError("Unexpected Wi-Fi power event")
            event = (int(m[1]), int(m[3]))
            if m[2] == b"delay" and pending is None:
                pending = event
            elif m[2] == b"sleep done" and pending == event:
                powered = event[0]
                pending = None
                if len(words) >= 2:
                    stop.append((len(words), powered))
            else:
                raise ValueError("Unpaired Wi-Fi power event")
        elif RESTART in line:
            if restarted or len(words) != len(PHASES):
                raise ValueError("Unexpected bootloader restart")
            restarted = True
    if not restarted or pending is not None or stop != [(2, 0)]:
        raise ValueError("Expected one Wi-Fi power-off inside the reboot notifier chain")
    return words


if __name__ == "__main__":
    try:
        for phase, word in zip(PHASES, read_events(sys.stdin.buffer)):
            print(f"{phase:9} {word:08x} isolation={int(not (word & 1))} bit10={word >> 10 & 1}")
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
