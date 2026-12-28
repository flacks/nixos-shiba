# SPDX-License-Identifier: GPL-2.0-only
"""Check the GPIO keyboard delta without changing the paired client derivation."""
import hashlib
from pathlib import Path
import runpy
import sys


def client_config(base, config, checks):
    if hashlib.sha256(base).hexdigest() != checks["STABLE_CONFIG"]:
        raise ValueError("Unexpected v4 settings: side keys with Wi-Fi require the stable handheld base")
    lines = config.splitlines(keepends=True)
    for option in (b"CONFIG_INPUT_KEYBOARD", b"CONFIG_KEYBOARD_GPIO"):
        entries = [line for line in lines if line.startswith(option + b"=")]
        if entries != [option + b"=y\n"]:
            raise ValueError("Unexpected v4 settings: expected built-in " + option.decode())
        lines.remove(entries[0])
    return b"".join(lines)


if __name__ == "__main__":
    # The client profile has already passed verify-embedded before olddefconfig.
    _, verifier, base_path, client_path, candidate_path = sys.argv
    checks = runpy.run_path(verifier)
    stripped = client_config(Path(base_path).read_bytes(), Path(candidate_path).read_bytes(), checks)
    if checks["enabled"](stripped) != checks["enabled"](Path(client_path).read_bytes()):
        raise ValueError("Unexpected configuration delta from the stable Wi-Fi client")
