"""Run the actual fresh-full-hash gate on disposable files and modeled sysfs."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
path = root / "tools/ufs-prefix-preflight.sh"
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
for case in cases:
    with tempfile.TemporaryDirectory(prefix="shiba-prefix-gate-", dir=os.environ.get("SHIBA_BACKUP_TEST_TMPDIR")) as tmp:
        p = Path(tmp)
        blocks, dev, ram = [p / n for n in ("blocks", "dev", "run")]
        for d in (blocks, dev, ram / "ufs-prefix", p / "drivers/exynos-ufshc", p / "dt/shiba-ufs-handoff/ufs@13200000", p / "proc", p / "etc"):
            d.mkdir(parents=True, exist_ok=True)
        ctl = p / "controller"; ctl.mkdir()
        (ctl / "of_node").symlink_to(p / "dt/shiba-ufs-handoff/ufs@13200000")
        (ctl / "driver").symlink_to(p / "drivers/exynos-ufshc")
        for n, disk in enumerate(("sda", "sdb", "sdc", "sdd")):
            device = ctl / f"host3/target3:0:0/3:0:0:{n}"
            b = device / "block" / disk; b.mkdir(parents=True)
            (b / "device").symlink_to(device)
            (b / "queue").mkdir(); (b / "holders").mkdir()
            for k, v in {"ro": "1", "size": "499490816" if n == 0 else "10000000", "dev": f"8:{n * 16}", "queue/logical_block_size": "4096", "queue/physical_block_size": "4096"}.items():
                (b / k).write_text(v + "\n")
            (blocks / disk).symlink_to(b)
        disk = (blocks / "sda").resolve()
        for n in range(1, 63):
            part = disk / f"sda{n}"; part.mkdir(); (part / "holders").mkdir()
            for k, v in {"partition": str(n), "start": "1227824" if n == 13 else "0", "size": "131072", "ro": "1", "dev": f"8:{n}", "uevent": "PARTNAME=boot_a" if n == 13 else f"PARTNAME=fixture{n}"}.items():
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
    if [ "$1" = uname ]; then printf '7.3.0-rc7-shiba-ufs-prefix1\\n'; return; fi
    if [ "$1" = stat ] && [ "$3" = '%t:%T' ]; then
        case "$4" in *sda13) printf 'PARTDEVT\\n';; *sda) printf '8:0\\n';; *) exit 92;; esac
        return
    fi
    if [ "$1" = dd ]; then printf '%s\\n' "$*" >>'READLOG'; fi
    BB "$@"
}'''.replace("PARTDEVT", "8:e" if case == "wrong-devt" else "8:d").replace("READLOG", str(p / "reads")).replace('BB "$@"', bb + ' "$@"')
        code = code.replace('bb() { /bin/busybox "$@"; }', wrapper)
        mode = "after" if case == "after" else "before"
        result = subprocess.run(([busybox, "sh"] if busybox else ["sh"]) + ["-c", code, "gate", mode], capture_output=True, text=True, timeout=15, env={**os.environ, "SHIBA_TEST_PATH": os.environ["PATH"], "SHIBA_DEBUG_TRIAL": "mainline-ufs-bounded-write-73"})
        reads = (p / "reads").read_text().splitlines() if (p / "reads").exists() else []
        if case in ("before", "after", "swap-disabled"):
            assert result.returncode == 0 and f"SHIBA_UFS_PREFIX_HASH phase={mode}" in result.stdout, (case, result.stderr, result.stdout)
            assert len(reads) == 1 and "iflag=direct" in reads[0]
        else:
            assert result.returncode != 0 and "SHIBA_UFS_PREFIX_HASH" not in result.stdout, (case, result.stdout, result.stderr)
        if case not in ("before", "after", "swap-disabled", "stale-full", "short-read"): assert not reads, (case, reads)
        results.append(dict(case=case, exit=result.returncode, direct_full_reads=len(reads)))
print(json.dumps(dict(cases=results, busybox=busybox, scope="actual shell/direct file reads; sysfs, block type, devt and immutable hashes modeled"), indent=2))
