#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Build the RAM test's provider list from the audited Zuma bank map."""

import json
from pathlib import Path
import re


# Shiba platform device addresses in stock pinctrl alias order.
ADDRESSES = (
    "154d0000", "15060000", "154e0000", "16280000", "16290000",
    "162a0000", "162b0000", "16140000", "12040000", "13040000",
    "13060000", "10840000", "10c40000",
)


def providers():
    fixture = Path(__file__).resolve().parents[1] / "tests/fixtures/zuma-pinctrl.json"
    data = json.loads(fixture.read_text())
    controllers = {}
    for addr, group in zip(ADDRESSES, data["controller_order"], strict=True):
        banks = {b["name"]: b["pins"] for b in data["banks"] if b["group"] == group}
        if not 1 <= len(banks) <= 18 or not all(re.fullmatch(r"gp[a-z]\d{1,2}", n) for n in banks):
            raise ValueError("Unexpected bank set")
        controllers[addr + ".pinctrl"] = banks
    if (len(controllers) != 13 or len({n for b in controllers.values() for n in b}) != 56
            or sum(sum(b.values()) for b in controllers.values()) != 203):
        raise ValueError("Unexpected provider map")
    return controllers


if __name__ == "__main__":
    for device, banks in providers().items():
        paths = ", ".join(f'"of_node/{name}"' for name in banks)
        print(f'{{ "{device}", {len(banks)}, {{ {paths} }} }},')
