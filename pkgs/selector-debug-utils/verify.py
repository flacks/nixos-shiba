"""Qualify relocated ARM payload; execute only the selector argument refusal."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys

BINARIES = ("dropbear", "dropbearkey", "shiba-selector-control")
SCRIPTS = ("libexec/selector-debug-init.sh", "libexec/ram-debug-sshd.sh",
           "lib/ram-debug-runtime.sh", "lib/watchdog-runtime.sh")


def main(output):
    assert platform.machine() == "aarch64", "Native ARM required"
    assert output.is_absolute() and output.is_dir()
    assert {path.name for path in (output / "bin").iterdir()} == set(BINARIES)
    loader = output / "lib/ld-linux-aarch64.so.1"
    assert loader.is_file()
    environment = {name: value for name, value in os.environ.items()
                   if name not in ("LD_PRELOAD", "LD_LIBRARY_PATH", "LD_AUDIT", "SHIBA_DEBUG_TRIAL")}
    records = {}
    for name in BINARIES:
        binary = output / "bin" / name
        assert binary.is_file() and os.access(binary, os.X_OK)
        header = subprocess.check_output(["readelf", "-h", str(binary)], text=True)
        assert re.search(r"^\s*Machine:\s+AArch64\s*$", header, re.M), name
        assert re.search(r"^\s*Type:\s+(?:EXEC|DYN)\b", header, re.M), name
        interpreter = subprocess.check_output(
            ["patchelf", "--print-interpreter", str(binary)], text=True).strip()
        rpath = subprocess.check_output(["patchelf", "--print-rpath", str(binary)], text=True).strip()
        assert interpreter == str(loader) and rpath == str(output / "lib"), name
        resolution = subprocess.check_output([str(loader), "--list", str(binary)], env=environment,
                                             text=True, timeout=10)
        libraries = []
        for line in resolution.splitlines():
            if "=>" in line:
                path = line.split("=>", 1)[1].split()[0]
                assert path.startswith(str(output / "lib") + "/") and Path(path).is_file(), (name, line)
                libraries.append(Path(path).name)
        assert "libc.so.6" in libraries, name
        records[name] = {"interpreter": interpreter, "rpath": rpath,
                         "libraries": sorted(libraries),
                         "sha256": hashlib.sha256(binary.read_bytes()).hexdigest()}
    scripts = {}
    for name in SCRIPTS:
        assert (output / name).is_file(), name
        scripts[name] = hashlib.sha256((output / name).read_bytes()).hexdigest()
    result = subprocess.run([str(output / "bin/shiba-selector-control"), "forbidden-argument"],
                            stdin=subprocess.DEVNULL, capture_output=True, text=True,
                            close_fds=True, env=environment, timeout=5)
    refusal = json.loads(result.stdout)
    assert result.returncode == 1 and not result.stderr
    assert refusal.get("kind") == "shiba-selector-control-v1" and refusal.get("accepted") is False
    assert refusal.get("gate") == "arguments", refusal
    assert refusal["arm"]["attempted"] is False and refusal["clear"]["attempted"] is False
    assert refusal["arm"]["write_return"] == -1 and refusal["clear"]["write_return"] == -1
    assert refusal["arm"]["write_errno"] == 0 and refusal["clear"]["write_errno"] == 0
    assert refusal["cleanup_verified"] is False and refusal["close_errors"] == 0 and refusal["signal_error"] == 0
    print(json.dumps({"native_relocation_accepted": True, "system": "aarch64-linux",
                      "executables": records, "scripts": scripts, "safe_entry_refusal": refusal,
                      "scope": "Actual native loaders and forbidden argument only; no positive sysfs or packed image acceptance"},
                     sort_keys=True))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: verify.py OUTPUT")
    main(Path(sys.argv[1]))
