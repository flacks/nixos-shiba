"""Run the actual fresh-full-hash gate on disposable files and modeled sysfs."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
normal_block = sys.argv[1:] == ["--normal-block"]
assert not sys.argv[1:] or normal_block
profile = "block" if normal_block else "prefix"
trial = "mainline-ufs-block-write-75" if normal_block else "mainline-ufs-bounded-write-73"
release = "7.3.0-rc7-shiba-ufs-block1" if normal_block else "7.3.0-rc7-shiba-ufs-prefix1"
marker = "SHIBA_UFS_BLOCK_HASH" if normal_block else "SHIBA_UFS_PREFIX_HASH"
path = Path(os.environ.get("SHIBA_PREFIX_PREFLIGHT_SOURCE", str(root / f"tools/ufs-{profile}-preflight.sh")))
assert path.exists(), "Missing fresh full-backup/identity write gate"
source = path.read_text()
busybox = os.environ.get("SHIBA_BACKUP_BUSYBOX")
results = []
cases = ("before", "after", "writable", "duplicate-label", "wrong-size", "wrong-start",
         "wrong-lbs", "wrong-pbs", "wrong-lun", "wrong-controller", "wrong-driver",
         "missing-lun", "missing-partition", "wrong-devt", "wrong-parent",
         "holder", "swap", "mounted", "stale-full", "stale-prefix", "late", "short-read",
         "swap-disabled", "swap-enabled-missing", "swap-disabled-present",
         "swap-config-missing", "swap-config-invalid-gzip", "swap-config-missing-symbol",
         "swap-config-duplicate", "swap-config-contradictory", "swap-malformed-header")
if normal_block:
    cases += ("lun0-readonly", "part-readonly", "wrong-root", "wrong-compatible",
              "policy-missing", "policy-disabled", "policy-duplicate", "policy-raw", "policy-ro",
              "policy-raw-absent", "policy-raw-duplicate", "diagnostic-output-closed",
              "root-list", "root-list-reordered", "root-casefold", "root-substring",
              "root-embedded-newline", "root-unterminated")
success_cases = {"before", "after", "swap-disabled", "policy-raw-absent"}
if normal_block:
    success_cases |= {"root-list", "root-list-reordered", "root-casefold"}
for case in cases:
    with tempfile.TemporaryDirectory(prefix="shiba-prefix-gate-", dir=os.environ.get("SHIBA_BACKUP_TEST_TMPDIR")) as tmp:
        p = Path(tmp)
        blocks, dev, ram = [p / n for n in ("blocks", "dev", "run")]
        for d in (blocks, dev, ram / f"ufs-{profile}", p / "drivers/exynos-ufshc", p / "dt/shiba-ufs-handoff/ufs@13200000", p / "proc", p / "etc"):
            d.mkdir(parents=True, exist_ok=True)
        (p / "dt/compatible").write_bytes(b"google,ZUMA SHIBA\0")
        (p / "dt/shiba-ufs-handoff/ufs@13200000/compatible").write_bytes(b"google,zumapro-ufs\0")
        ctl = p / "controller"; ctl.mkdir()
        (ctl / "of_node").symlink_to(p / "dt/shiba-ufs-handoff/ufs@13200000")
        (ctl / "driver").symlink_to(p / "drivers/exynos-ufshc")
        for n, disk in enumerate(("sda", "sdb", "sdc", "sdd")):
            device = ctl / f"host3/target3:0:0/3:0:0:{n}"
            b = device / "block" / disk; b.mkdir(parents=True)
            (b / "device").symlink_to(device)
            (b / "queue").mkdir(); (b / "holders").mkdir()
            for k, v in {"ro": "0" if normal_block and n == 0 else "1", "size": "499490816" if n == 0 else "10000000", "dev": f"8:{n * 16}", "queue/logical_block_size": "4096", "queue/physical_block_size": "4096"}.items():
                (b / k).write_text(v + "\n")
            (blocks / disk).symlink_to(b)
        disk = (blocks / "sda").resolve()
        for n in range(1, 63):
            part = disk / f"sda{n}"; part.mkdir(); (part / "holders").mkdir()
            for k, v in {"partition": str(n), "start": "1227824" if n == 13 else "0", "size": "131072", "ro": "0" if normal_block else "1", "dev": f"8:{n}", "uevent": "PARTNAME=boot_a" if n == 13 else f"PARTNAME=fixture{n}"}.items():
                (part / k).write_text(v + "\n")
            (blocks / f"sda{n}").symlink_to(part)
        target = dev / "sda13"
        with target.open("wb") as f:
            f.write(b"SHIBA_PREFIX_FIXTURE" * 4096); f.truncate(67108864)
        (dev / "sda").touch()
        original = target.read_bytes()
        (p / "etc/boot-a.prefix").write_bytes(original[:65536])
        (p / "proc/uptime").write_text("12.0 0\n" if case != "late" else "61.0 0\n")
        (p / "proc/swaps").write_text("Filename Type Size Used Priority\n" + ("/dev/sda1 partition 100 0 -1\n" if case == "swap" else ""))
        swap_config = "# CONFIG_SWAP is not set\n" if case in ("swap-disabled", "swap-disabled-present") else "CONFIG_SWAP=y\n"
        (p / "proc/config.gz").write_bytes(gzip.compress(swap_config.encode(), mtime=0))
        if case in ("swap-disabled", "swap-enabled-missing"):
            (p / "proc/swaps").unlink()
        elif case == "swap-config-missing":
            (p / "proc/config.gz").unlink()
        elif case == "swap-config-invalid-gzip":
            (p / "proc/config.gz").write_bytes(b"not a gzip stream")
        elif case == "swap-config-missing-symbol":
            (p / "proc/config.gz").write_bytes(gzip.compress(b"CONFIG_PROC_FS=y\n", mtime=0))
        elif case == "swap-config-duplicate":
            (p / "proc/config.gz").write_bytes(gzip.compress(b"CONFIG_SWAP=y\nCONFIG_SWAP=y\n", mtime=0))
        elif case == "swap-config-contradictory":
            (p / "proc/config.gz").write_bytes(gzip.compress(b"CONFIG_SWAP=y\n# CONFIG_SWAP is not set\n", mtime=0))
        elif case == "swap-malformed-header":
            (p / "proc/swaps").write_text("not a swaps header\n")
        if normal_block and case != "swap-config-missing":
            cfg = p / "proc/config.gz"
            if case != "swap-config-invalid-gzip":
                policy = "CONFIG_SHIBA_UFS_HANDOFF=y\nCONFIG_SHIBA_UFS_BLOCK_WRITE_TEST=y\n# CONFIG_SHIBA_UFS_READ_ONLY is not set\n# CONFIG_SHIBA_UFS_PREFIX_WRITE_TEST is not set\n"
                if case == "policy-missing": policy = ""
                elif case == "policy-disabled": policy = policy.replace("CONFIG_SHIBA_UFS_BLOCK_WRITE_TEST=y", "# CONFIG_SHIBA_UFS_BLOCK_WRITE_TEST is not set")
                elif case == "policy-duplicate": policy += "CONFIG_SHIBA_UFS_BLOCK_WRITE_TEST=y\n"
                elif case == "policy-raw": policy = policy.replace("# CONFIG_SHIBA_UFS_PREFIX_WRITE_TEST is not set", "CONFIG_SHIBA_UFS_PREFIX_WRITE_TEST=y")
                elif case == "policy-ro": policy = policy.replace("# CONFIG_SHIBA_UFS_READ_ONLY is not set", "CONFIG_SHIBA_UFS_READ_ONLY=y")
                elif case in ("policy-raw-absent", "swap-disabled"):
                    policy = policy.replace("# CONFIG_SHIBA_UFS_PREFIX_WRITE_TEST is not set\n", "")
                elif case == "policy-raw-duplicate": policy += "# CONFIG_SHIBA_UFS_PREFIX_WRITE_TEST is not set\n"
                cfg.write_bytes(gzip.compress(gzip.decompress(cfg.read_bytes()) + policy.encode(), mtime=0))
            if case == "lun0-readonly": (disk / "ro").write_text("1\n")
            elif case == "part-readonly": (disk / "sda13/ro").write_text("1\n")
            elif case == "wrong-root": (p / "dt/compatible").write_bytes(b"google,other\0")
            elif case == "wrong-compatible": (p / "dt/shiba-ufs-handoff/ufs@13200000/compatible").write_bytes(b"samsung,other\0")
            elif case == "root-list":
                # Exact30-byte mainline76 capture: root membership, not a singleton.
                (p / "dt/compatible").write_bytes(b"google,ZUMA SHIBA\0google,ZUMA\0")
            elif case == "root-list-reordered":
                (p / "dt/compatible").write_bytes(b"google,ZUMA\0google,ZUMA SHIBA\0")
            elif case == "root-casefold":
                (p / "dt/compatible").write_bytes(b"google,zuma shiba\0google,zuma\0")
            elif case == "root-substring":
                (p / "dt/compatible").write_bytes(b"google,ZUMA SHIBA-extra\0google,ZUMA\0")
            elif case == "root-embedded-newline":
                (p / "dt/compatible").write_bytes(b"other\ngoogle,ZUMA SHIBA\0google,ZUMA\0")
            elif case == "root-unterminated":
                (p / "dt/compatible").write_bytes(b"google,ZUMA\0google,ZUMA SHIBA")
        (p / "proc/mounts").write_text("rootfs / rootfs rw 0 0\nproc /proc proc rw 0 0\n" + ("/dev/sda1 /mnt ext4 rw 0 0\n" if case == "mounted" else ""))
        if case == "writable": (blocks / "sdc/ro").write_text("0\n")
        elif case == "duplicate-label": (blocks / "sda14/uevent").write_text("PARTNAME=boot_a\n")
        elif case == "wrong-size": (blocks / "sda13/size").write_text("131064\n")
        elif case == "wrong-start": (blocks / "sda13/start").write_text("1227832\n")
        elif case == "wrong-lbs": (disk / "queue/logical_block_size").write_text("512\n")
        elif case == "wrong-pbs": (disk / "queue/physical_block_size").write_text("512\n")
        elif case == "wrong-parent": (blocks / "sda13").unlink(); (blocks / "sdb13").symlink_to(disk / "sda13")
        elif case == "wrong-lun":
            (disk / "device").unlink(); (disk / "device").symlink_to(ctl / "host3/target3:0:0/3:0:0:1")
        elif case == "wrong-controller": (ctl / "of_node").unlink(); (ctl / "of_node").symlink_to(p / "dt")
        elif case == "wrong-driver": (ctl / "driver").unlink(); (ctl / "driver").symlink_to(p / "drivers")
        elif case == "missing-lun": (blocks / "sdd").unlink()
        elif case == "missing-partition": (blocks / "sda62").unlink()
        elif case == "holder": (disk / "holders/dm-0").touch()
        elif case == "stale-full":
            with target.open("r+b") as f: f.seek(65536); f.write(b"stale")
        elif case == "stale-prefix": (p / "etc/boot-a.prefix").write_bytes(b"x" * 65536)
        elif case == "short-read": target.write_bytes(b"x" * 4096)
        code = source.replace("export PATH=/bin", 'export PATH="$SHIBA_TEST_PATH"')
        replacements = {"/sys/class/block/": str(blocks) + "/", "/sys/firmware/devicetree/base/": str(p / "dt") + "/", "/sys/bus/platform/drivers/": str(p / "drivers") + "/", "/dev/$boot": str(dev) + "/$boot", "/dev/sda": str(dev) + "/sda", "/run/": str(ram) + "/", "/proc/": str(p / "proc") + "/", "/etc/shiba/": str(p / "etc") + "/", "1a875b0a3f9ea933dc1353c13efc2221fcdde81111f595d158acea6b846de478": hashlib.sha256(original).hexdigest(), "a88740793ccebd73dff50242a40a190302a5089c382dc5cac2108139b45acc55": hashlib.sha256(original[:65536]).hexdigest()}
        for before, after in replacements.items(): code = code.replace(before, after)
        code = code.replace("test -b ", "test -f ")
        bb = shlex.quote(busybox) if busybox else "command"
        wrapper = '''bb() {
    if [ "$1" = sleep ]; then return 0; fi
    if [ "$1" = uname ]; then printf 'RELEASE\\n'; return; fi
    if [ "$1" = zcat ] && [ "$CASE" = diagnostic-output-closed ]; then return 37; fi
    if [ "$1" = stat ] && [ "$3" = '%t:%T' ]; then
        case "$4" in *sda13) printf 'PARTDEVT\\n';; *sda) printf '8:0\\n';; *) exit 92;; esac
        return
    fi
    if [ "$1" = dd ]; then printf '%s\\n' "$*" >>'READLOG'; fi
    BB "$@"
}'''.replace("RELEASE", release).replace("PARTDEVT", "8:e" if case == "wrong-devt" else "8:d").replace("READLOG", str(p / "reads")).replace('BB "$@"', bb + ' "$@"')
        code = code.replace('bb() { /bin/busybox "$@"; }', wrapper)
        if case == "diagnostic-output-closed":
            code = "exec 1>&-\n" + code
        mode = "after" if case == "after" else "before"
        result = subprocess.run(([busybox, "sh"] if busybox else ["sh"]) + ["-c", code, "gate", mode], capture_output=True, text=True, timeout=15, env={**os.environ, "SHIBA_TEST_PATH": os.environ["PATH"], "SHIBA_DEBUG_TRIAL": trial, "CASE": case})
        reads = (p / "reads").read_text().splitlines() if (p / "reads").exists() else []
        if case in success_cases:
            assert result.returncode == 0 and f"{marker} phase={mode}" in result.stdout, (case, result.stderr, result.stdout)
            assert len(reads) == 1 and "iflag=direct" in reads[0]
        else:
            assert result.returncode != 0 and marker not in result.stdout, (case, result.stdout, result.stderr)
        if normal_block:
            failures = [line for line in result.stdout.splitlines()
                        if line.startswith("SHIBA_UFS_BLOCK_PREFLIGHT ")]
            if case in success_cases:
                assert not failures, (case, failures)
            elif case == "diagnostic-output-closed":
                assert result.returncode == 37 and not failures, (case, result.returncode, result.stderr)
            else:
                assert len(failures) == 1, (case, "silent or duplicate failure", result.stdout, result.stderr)
                fields = dict(field.split("=", 1) for field in failures[0].split()[1:])
                assert fields["phase"] == mode and int(fields["exit"]) == result.returncode, (case, fields)
                assert fields["gate"] and not any(c.isspace() for c in fields["gate"]), (case, fields)
                expected_gate = {"wrong-root": "root-compatible", "wrong-compatible": "controller-compatible",
                                 "wrong-driver": "controller-driver"}.get(case)
                if expected_gate:
                    assert fields["gate"] == expected_gate, (case, fields)
        if case not in success_cases | {"stale-full", "short-read"}: assert not reads, (case, reads)
        results.append(dict(case=case, exit=result.returncode, direct_full_reads=len(reads)))
print(json.dumps(dict(cases=results, busybox=busybox, scope="actual shell/direct file reads; sysfs, block type, devt and immutable hashes modeled"), indent=2))
