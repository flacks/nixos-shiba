"""Actual backup shell on disposable files; sysfs/block device identity modeled."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import shlex
import subprocess
import tempfile
import sys
sys.dont_write_bytecode = True

repo = Path(__file__).parents[1]
source_path = repo / "tools/ufs-boot-a-backup.sh"
assert source_path.exists(), "Missing guarded full boot_a backup helper"
source = source_path.read_text()
busybox = os.environ.get("SHIBA_BACKUP_BUSYBOX")
results = []
cases = ("success", "writable", "duplicate-label", "wrong-size", "wrong-start",
         "wrong-lbs", "wrong-pbs", "wrong-lun", "wrong-controller", "wrong-driver",
         "missing-lun", "missing-partition", "wrong-devt", "replay", "short-read", "different-read")
for case in cases:
    with tempfile.TemporaryDirectory(prefix="shiba-boot-a-test-", dir=os.environ.get("SHIBA_BACKUP_TEST_TMPDIR")) as tmp:
        p = Path(tmp)
        blocks, dev, ram = (p / x for x in ("blocks", "dev", "run"))
        for d in (blocks, dev, ram, p / "drivers/exynos-ufshc", p / "dt/shiba-ufs-handoff/ufs@13200000"):
            d.mkdir(parents=True, exist_ok=True)
        ctl = p / "controller"
        ctl.mkdir()
        (ctl / "of_node").symlink_to(p / "dt/shiba-ufs-handoff/ufs@13200000")
        (ctl / "driver").symlink_to(p / "drivers/exynos-ufshc")
        for n, disk in enumerate(("sda", "sdb", "sdc", "sdd")):
            device = ctl / f"host3/target3:0:0/3:0:0:{n}"
            b = device / "block" / disk
            b.mkdir(parents=True)
            (b / "device").symlink_to(device)
            (b / "queue").mkdir()
            for key, value in {"ro":"1", "size":"10000000", "queue/logical_block_size":"4096", "queue/physical_block_size":"4096"}.items():
                (b / key).write_text(value + "\n")
            (blocks / disk).symlink_to(b)
        disk = (blocks / "sda").resolve()
        for n in range(1, 63):
            part = disk / f"sda{n}"
            part.mkdir()
            for key, value in {"partition": str(n), "start": "1227824" if n == 13 else "0", "size": "131072", "ro": "1", "dev": f"8:{n}", "uevent": "PARTNAME=boot_a" if n == 13 else f"PARTNAME=fixture{n}"}.items():
                (part / key).write_text(value + "\n")
            (blocks / f"sda{n}").symlink_to(part)
        target = dev / "sda13"
        # Sparse deterministic fixture: real 64 MiB direct reads; never a disk.
        with target.open("wb") as f:
            f.write(b"SHIBA_BACKUP_FIXTURE" * 4096)
            f.truncate(67108864 if case != "short-read" else 4096)
        if case == "writable": (blocks / "sdc/ro").write_text("0\n")
        elif case == "duplicate-label": (blocks / "sda14/uevent").write_text("PARTNAME=boot_a\n")
        elif case == "wrong-size": (blocks / "sda13/size").write_text("131064\n")
        elif case == "wrong-start": (blocks / "sda13/start").write_text("1227832\n")
        elif case == "wrong-lbs": (disk / "queue/logical_block_size").write_text("512\n")
        elif case == "wrong-pbs": (disk / "queue/physical_block_size").write_text("512\n")
        elif case == "wrong-lun":
            (disk / "device").unlink(); (disk / "device").symlink_to(ctl / "host3/target3:0:0/3:0:0:1")
        elif case == "wrong-controller":
            (ctl / "of_node").unlink(); (ctl / "of_node").symlink_to(p / "dt")
        elif case == "wrong-driver":
            (ctl / "driver").unlink(); (ctl / "driver").symlink_to(p / "drivers")
        elif case == "missing-lun": (blocks / "sdd").unlink()
        elif case == "missing-partition": (blocks / "sda62").unlink()
        elif case == "replay": (ram / "ufs-boot-a-backup-72").mkdir()
        code = source.replace("export PATH=/bin", "export PATH=\"$SHIBA_TEST_PATH\"")
        replacements = {"/sys/class/block/": str(blocks) + "/", "/sys/firmware/devicetree/base/": str(p / "dt") + "/", "/sys/bus/platform/drivers/": str(p / "drivers") + "/", "/dev/$boot": str(dev) + "/$boot", "/run/": str(ram) + "/"}
        for before, after in replacements.items(): code = code.replace(before, after)
        code = code.replace("test -b ", "test -f ")
        wrapper = r'''bb() {
    if [ "$1" = uname ]; then printf '7.3.0-rc7-shiba-ufsro3\n'; return; fi
    if [ "$1" = stat ] && [ "$3" = '%t:%T' ]; then
        printf 'DEVT\n'; return
    fi
    if [ "$1" = dd ]; then
        printf '%s\n' "$*" >>'READ_LOG'
        case "$*" in *if=INPUT*of=RAM/*bs=4096*count=16384*iflag=direct*) ;; *) exit 91 ;; esac
    fi
    command "$@"
    rc=$?
    if [ "$1" = dd ] && [ 'CASE' = different-read ]; then
        case "$*" in *second*) printf X | command dd of='RAM/ufs-boot-a-backup-72/boot-a-second.bin' bs=1 count=1 conv=notrunc 2>/dev/null ;; esac
    fi
    return "$rc"
}'''
        wrapper = wrapper.replace("DEVT", "8:e" if case == "wrong-devt" else "8:d").replace("READ_LOG", str(p / "reads")).replace("INPUT", str(target)).replace("RAM", str(ram)).replace("CASE", case)
        if busybox:
            wrapper = wrapper.replace('command "$@"', shlex.quote(busybox) + ' "$@"').replace("command dd ", shlex.quote(busybox) + " dd ")
        code = code.replace('bb() { /bin/busybox "$@"; }', wrapper)
        result = subprocess.run(([busybox, "sh"] if busybox else ["sh"]) + ["-c", code], capture_output=True, text=True, timeout=15,
                                env={**os.environ, "SHIBA_TEST_PATH": os.environ["PATH"]})
        reads = (p / "reads").read_text().splitlines() if (p / "reads").exists() else []
        if case == "success":
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
            expected = f"SHIBA_UFS_BACKUP_READY partition=boot_a lun=0 start512=1227824 size512=131072 lbs=4096 bytes=67108864 sha256={digest}\n"
            assert result.returncode == 0 and result.stdout == expected, (result.returncode, result.stdout, result.stderr)
            assert (ram / "ufs-boot-a-backup-72/boot-a.bin").read_bytes() == target.read_bytes()
            assert not (ram / "ufs-boot-a-backup-72/boot-a-second.bin").exists()
        else:
            assert result.returncode != 0 and "SHIBA_UFS_BACKUP_READY" not in result.stdout, (case, result.stdout, result.stderr)
        expected_reads = 2 if case in ("success", "different-read") else 1 if case == "short-read" else 0
        assert len(reads) == expected_reads, (case, reads, result.stderr)
        results.append(dict(case=case, exit=result.returncode, direct_reads=len(reads)))
print(json.dumps(dict(cases=results, busybox=busybox, scope="actual shell/direct file reads; sysfs, block type and devt modeled"), indent=2))
