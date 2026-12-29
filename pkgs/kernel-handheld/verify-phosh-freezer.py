# SPDX-License-Identifier: GPL-2.0-only
"""Allow only the temporary task freezer and powered UFS checks."""
from pathlib import Path
import sys


def keys_config(config, scsi=False):
    lines = config.splitlines(keepends=True)
    options = [b"CONFIG_SHIBA_PHOSH_FREEZER_TEST", b"CONFIG_SHIBA_UFS_FREEZER_TEST", b"CONFIG_FREEZER"]
    if scsi:
        options.append(b"CONFIG_SHIBA_PHOSH_SCSI_TEST")
    for option in options:
        values = [line for line in lines if line.startswith(option + b"=")]
        if values != [option + b"=y\n"]:
            raise ValueError("Unexpected v4 settings: expected built-in " + option.decode())
        lines.remove(values[0])
    return b"".join(lines)


if __name__ == "__main__":
    scsi = sys.argv[1:2] == ["--scsi"]
    keys, candidate = sys.argv[2 if scsi else 1:]
    baseline = Path(keys).read_bytes().splitlines()
    stripped = keys_config(Path(candidate).read_bytes(), scsi=scsi).splitlines()
    if [v for v in stripped if v.startswith(b"CONFIG_")] != [v for v in baseline if v.startswith(b"CONFIG_")]:
        raise ValueError("Unexpected v4 settings: changed the installed side-key client")
