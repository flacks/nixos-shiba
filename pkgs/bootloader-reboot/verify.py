"""Native ELF and forbidden-argument proof; never call the reboot entry positively."""
import hashlib
import json
import os
from pathlib import Path
import platform
import struct
import subprocess
import sys


def main(output):
    if platform.machine() != "aarch64":
        raise ValueError("Native ARM required")
    binary = output / "bin/shiba-reboot-bootloader"
    raw = binary.read_bytes()
    if raw[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H", raw, 18)[0] != 183:
        raise ValueError("Expected little-endian AArch64 ELF64")
    environment = {name: value for name, value in os.environ.items()
                   if name not in ("LD_PRELOAD", "LD_LIBRARY_PATH", "LD_AUDIT", "SHIBA_DEBUG_TRIAL")}
    result = subprocess.run([str(binary), "forbidden-argument"], stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, close_fds=True, env=environment, timeout=5)
    record = json.loads(result.stdout)
    if result.returncode != 1 or result.stderr or record != {
        "kind": "shiba-bootloader-reboot-v1", "accepted": False, "gate": "arguments",
        "syscall_attempted": 0, "syscall_return": 0, "errno": 0,
    }:
        raise ValueError("Actual native entry failed its pre-syscall argument refusal")
    print(json.dumps({"native_entry_refusal": True, "system": "aarch64-linux",
                      "sha256": hashlib.sha256(raw).hexdigest(), "record": record,
                      "scope": "Actual forbidden-argument invocation only; no positive reboot or device access"},
                     sort_keys=True))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: verify.py OUTPUT")
    main(Path(sys.argv[1]))
