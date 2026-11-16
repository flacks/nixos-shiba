"""Require the isolated repair role and read-only disks before native compilation."""

from pathlib import Path
import re
import runpy
import sys


def verify(base_required, base_retired, text):
    values = {}
    for line in text.splitlines():
        active = re.fullmatch(r"CONFIG_(\w+)=(.*)", line)
        inactive = re.fullmatch(r"# CONFIG_(\w+) is not set", line)
        if not (active or inactive):
            continue
        name, value = active.groups() if active else (inactive[1], "n")
        if name in values:
            raise ValueError("Repeated CONFIG_" + name)
        values[name] = value
    required = (*base_required, "SHIBA_UFS_READ_ONLY", "SHIBA_UFS_GPT_REPAIR_TEST",
                "PARTITION_ADVANCED", "EFI_PARTITION")
    retired = (*base_retired, "SHIBA_UFS_GPT_TEST", "SHIBA_UFS_FILESYSTEM_TEST",
               "SHIBA_UFS_IMAGE_RESTORE_TEST", "SHIBA_UFS_ROOT_WRITE", "MODULES")
    failures = [f"CONFIG_{name} must be built in" for name in required if values.get(name) != "y"]
    failures += [f"CONFIG_{name} must be n-or-absent" for name in retired
                 if values.get(name, "n") != "n"]
    if values.get("LOCALVERSION") != '"-shiba-gpt-repair1"':
        failures.append("Unexpected repair-role kernel release suffix")
    if failures:
        raise ValueError("\n".join(failures))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: verify-profile.py BASE_VALIDATOR normalized.config")
    base = runpy.run_path(sys.argv[1])
    try:
        verify(base["REQUIRED"], base["RETIRED"], Path(sys.argv[2]).read_text())
    except ValueError as error:
        raise SystemExit(str(error)) from error
    print("PASS separate GPT repair profile, read-only disks and inactive write paths.")
