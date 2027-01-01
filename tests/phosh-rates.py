#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Decode Shiba MIF statistics and configured CMU_TOP NoC rates.

These snapshots omit gates and downstream user muxes. They describe clock
configuration only and cannot identify the INT operating point.
"""

import argparse
import json
from pathlib import Path
import re

OSC_HZ = 24_576_000
# Shipping Shiba MIF-DVFS residency bins, converted from MHz.
MIF_KHZ = {3744000, 3172000, 2730000, 2288000, 2028000, 1716000, 1539000,
           1352000, 1014000, 845000, 676000, 546000, 421000}
PHASES = ("before", "entry", "timer", "exit", "after")
WORDS4 = rb"[0-9a-f]{8}(?:,[0-9a-f]{8}){3}"
LINE = re.compile(
    rb"(live|before|entry|timer|exit|after) mif=(0|[1-9][0-9]{0,6}) stamp=([0-9a-f]{16})"
    rb" pll=(" + WORDS4 + rb") aux=(" + WORDS4 + rb") noc=(" + WORDS4 + rb"," + WORDS4 + rb")"
)

# Zuma cal-if/zuma/cmucal-{node,sfr}.c. Mux/div pairs at TOP + 0x10dc
# and + 0x18d0 respectively, both with stride 4 in this order. Entries
# give (SHARED index, fixed divisor). DIV5 is programmable and SPARE is
# outside this capture, so neither can supply a qualified rate.
PATHS = ("NOCL1A", "NOCL1B", "NOCL2AA", "NOCL2AB")
NOCL1A = ((0, 2), (1, 2), (2, 1), (3, 1), (0, 3), (1, 3), None, None)
COMMON = ((2, 1), (3, 1), (1, 3), (0, 4), (1, 4), (2, 2), None, "osc")


def shared_hz(index, con3, con8):
    # SHARED0..3 CON3 at TOP + 0x14c + 0x40*n, CON8 a further 0x14.
    # Match FRD_4312_RPLL in cal-if/pll_spec.c and clk-shiba-peric1-state.h.
    if not (con3 & (1 << 31)) or con8:
        raise ValueError(f"SHARED{index} is disabled or fractional")
    m = (con3 >> 16) & 0x3ff
    p = (con3 >> 8) & 0x3f
    s = con3 & 7
    if m < 8 or s > 6 or not 4_000_000 * p <= OSC_HZ <= 13_000_000 * p:
        raise ValueError(f"SHARED{index} M/P/S outside specification")
    vco = OSC_HZ * m // p
    if not 650_000_000 <= vco <= 3_300_000_000:
        raise ValueError(f"SHARED{index} VCO outside specification")
    return vco >> s if con3 & (1 << 29) else None


def configured_hz(pll, aux, noc, *, partial):
    rates = {}
    unstable = {}
    for i, path in enumerate(PATHS):
        mux, div = noc[2 * i:2 * i + 2]
        if (mux | div) & (1 << 16):
            raise ValueError(f"{path} mux or divider busy")
        parent = (NOCL1A if path == "NOCL1A" else COMMON)[mux & 7]
        if parent is None:
            raise ValueError(f"{path} parent outside capture")
        if parent == "osc":
            hz = OSC_HZ
        else:
            index, factor = parent
            source = shared_hz(index, pll[index], aux[index])
            if source is None:
                if not partial:
                    raise ValueError(f"SHARED{index} stable bit clear for {path}")
                unstable[path] = f"SHARED{index}"
                rates[path] = None
                continue
            hz = source // factor
        rates[path] = hz // ((div & 15) + 1)
    if len(unstable) == len(PATHS):
        raise ValueError("No stable interconnect path")
    return rates, unstable


def decode(line, phase, noc_only, partial):
    rejected = re.fullmatch(phase.encode() + rb" changed=([0-3][0-9a-f]{4}) busy=([0-9a-f]{2})", line)
    if rejected:
        raise ValueError(f"Rejected {phase} pair, changed mask 0x{rejected[1].decode()}, "
                         f"busy mask 0x{rejected[2].decode()}")
    match = LINE.fullmatch(line)
    if not match or match[1] != phase.encode():
        raise ValueError(f"Expected a complete {phase} sample")
    mif, stamp = int(match[2]), match[3].decode()
    if noc_only:
        if mif or int(stamp, 16):
            raise ValueError("NoC-only capture requires zero MIF and stamp")
        mif = stamp = None
    elif mif not in MIF_KHZ:
        raise ValueError("Expected a stock Shiba MIF frequency in kHz")
    words = [[int(word, 16) for word in field.split(b",")] for field in match.groups()[3:]]
    rates, unstable = configured_hz(*words, partial=partial)
    return {"mif_khz": mif, "stamp": stamp, "configured_hz": rates, "unstable_sources": unstable}


def report(capture, *, cycles=False, noc_only=False, partial=False):
    lines = capture.removesuffix(b"\n").split(b"\n")
    count = 3 if cycles else 0
    if len(lines) != 1 + count * len(PHASES):
        raise ValueError(f"Expected one live sample and {count} complete cycles")
    samples = iter(lines)
    live = decode(next(samples), "live", noc_only, partial)
    history = [{phase: decode(next(samples), phase, noc_only, partial) for phase in PHASES}
               for _ in range(count)]
    return {"live": live, "cycles": history}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--awake", action="store_true", help="Require a single live sample")
    mode.add_argument("--cycles", action="store_true", help="Require live and three five-phase cycles")
    parser.add_argument("--noc-only", action="store_true", help="Require unavailable MIF statistics throughout")
    parser.add_argument("--partial", action="store_true",
                        help="Report null for each path whose enabled PLL has its stable bit clear")
    parser.add_argument("capture", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(report(args.capture.read_bytes(), cycles=args.cycles,
                                noc_only=args.noc_only, partial=args.partial)))
    except ValueError as exc:
        parser.error(str(exc))
    except OSError:
        parser.error("Cannot read capture")
