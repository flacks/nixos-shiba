"""Execute the actual restore preflight with private files modeling kernel metadata."""
import argparse
import gzip
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument("--busybox", required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
path = root / "tools/ufs-image-restore-preflight.sh"
assert path.exists(), "Missing read-only restore identity/configuration gate"
source = path.read_text()
cases = ("ready", "root-list", "wrong-trial", "wrong-release", "writable", "partition-writable",
         "duplicate-label", "wrong-size", "wrong-start", "wrong-lbs", "wrong-pbs", "wrong-lun",
         "wrong-controller", "wrong-driver", "wrong-root", "wrong-compatible", "holder", "mounted",
         "missing-lun", "missing-partition", "wrong-devt", "late", "queue-small", "segments-small",
         "segment-size-small", "queue-malformed", "restore-missing", "restore-disabled", "restore-duplicate",
         "legacy-raw", "legacy-block", "filesystem", "ro-disabled", "handoff-disabled", "swap-missing",
         "swap-enabled-missing", "swap-enabled-empty", "arguments")
passed = 0
for case in cases:
    with tempfile.TemporaryDirectory(prefix="shiba-restore-gate-") as tmp:
        p = Path(tmp)
        blocks, dev, ram = [p / name for name in ("blocks", "dev", "run")]
        for d in (blocks, dev, ram / "ufs-image-restore", p / "drivers/exynos-ufshc",
                  p / "dt/shiba-ufs-handoff/ufs@13200000", p / "proc"):
            d.mkdir(parents=True, exist_ok=True)
        (p / "dt/compatible").write_bytes(b"google,ZUMA SHIBA\0google,ZUMA\0")
        (p / "dt/shiba-ufs-handoff/ufs@13200000/compatible").write_bytes(b"google,zumapro-ufs\0")
        ctl = p / "controller"; ctl.mkdir()
        (ctl / "of_node").symlink_to(p / "dt/shiba-ufs-handoff/ufs@13200000")
        (ctl / "driver").symlink_to(p / "drivers/exynos-ufshc")
        for n, name in enumerate(("sda", "sdb", "sdc", "sdd")):
            device = ctl / f"host3/target3:0:0/3:0:0:{n}"
            disk = device / "block" / name; disk.mkdir(parents=True)
            (disk / "device").symlink_to(device)
            (disk / "queue").mkdir(); (disk / "holders").mkdir()
            fields = {"ro":"1", "size":"499490816" if n == 0 else "10000000", "dev":f"8:{n * 16}",
                      "queue/logical_block_size":"4096", "queue/physical_block_size":"4096",
                      "queue/max_hw_sectors_kb":"1024", "queue/max_segments":"128",
                      "queue/max_segment_size":"262144"}
            for name, value in fields.items(): (disk / name).write_text(value + "\n")
            (blocks / disk.name).symlink_to(disk)
        disk = (blocks / "sda").resolve()
        for n in range(1, 63):
            part = disk / f"sda{n}"; part.mkdir(); (part / "holders").mkdir()
            fields = {"partition":str(n), "start":"1227824" if n == 13 else "0", "size":"131072",
                      "ro":"1", "dev":f"8:{n}", "uevent":"PARTNAME=boot_a" if n == 13 else f"PARTNAME=fixture{n}"}
            for name, value in fields.items(): (part / name).write_text(value + "\n")
            (blocks / part.name).symlink_to(part)
        (dev / "sda").touch(); (dev / "sda13").touch()
        (p / "proc/uptime").write_text("599.0 0\n" if case != "late" else "600.0 0\n")
        (p / "proc/mounts").write_text("rootfs / rootfs rw 0 0\nproc /proc proc rw 0 0\n")
        cfg = ("# CONFIG_SWAP is not set\nCONFIG_SHIBA_UFS_HANDOFF=y\nCONFIG_SHIBA_UFS_READ_ONLY=y\n"
               "CONFIG_SHIBA_UFS_IMAGE_RESTORE_TEST=y\n# CONFIG_SHIBA_UFS_PREFIX_WRITE_TEST is not set\n"
               "# CONFIG_SHIBA_UFS_BLOCK_WRITE_TEST is not set\n# CONFIG_SHIBA_UFS_FILESYSTEM_TEST is not set\n")
        if case == "restore-missing": cfg = cfg.replace("CONFIG_SHIBA_UFS_IMAGE_RESTORE_TEST=y\n", "")
        elif case == "restore-disabled": cfg = cfg.replace("CONFIG_SHIBA_UFS_IMAGE_RESTORE_TEST=y", "# CONFIG_SHIBA_UFS_IMAGE_RESTORE_TEST is not set")
        elif case == "restore-duplicate": cfg += "CONFIG_SHIBA_UFS_IMAGE_RESTORE_TEST=y\n"
        elif case == "legacy-raw": cfg += "CONFIG_SHIBA_UFS_PREFIX_WRITE_TEST=y\n"
        elif case == "legacy-block": cfg += "CONFIG_SHIBA_UFS_BLOCK_WRITE_TEST=y\n"
        elif case == "filesystem": cfg += "CONFIG_SHIBA_UFS_FILESYSTEM_TEST=y\n"
        elif case == "ro-disabled": cfg = cfg.replace("CONFIG_SHIBA_UFS_READ_ONLY=y", "# CONFIG_SHIBA_UFS_READ_ONLY is not set")
        elif case == "handoff-disabled": cfg = cfg.replace("CONFIG_SHIBA_UFS_HANDOFF=y", "# CONFIG_SHIBA_UFS_HANDOFF is not set")
        elif case == "swap-missing": cfg = cfg.replace("# CONFIG_SWAP is not set\n", "")
        elif case.startswith("swap-enabled"):
            cfg = cfg.replace("# CONFIG_SWAP is not set", "CONFIG_SWAP=y")
            if case == "swap-enabled-empty": (p / "proc/swaps").write_text("Filename Type Size Used Priority\n")
        (p / "proc/config.gz").write_bytes(gzip.compress(cfg.encode(), mtime=0))
        updates = {
            "writable":(blocks/"sdc/ro", "0\n"), "partition-writable":(blocks/"sda13/ro", "0\n"),
            "duplicate-label":(blocks/"sda14/uevent", "PARTNAME=boot_a\n"),
            "wrong-size":(blocks/"sda13/size", "131064\n"), "wrong-start":(blocks/"sda13/start", "1227832\n"),
            "wrong-lbs":(disk/"queue/logical_block_size", "512\n"), "wrong-pbs":(disk/"queue/physical_block_size", "512\n"),
            "queue-small":(disk/"queue/max_hw_sectors_kb", "63\n"),
            "segments-small":(disk/"queue/max_segments", "15\n"),
            "segment-size-small":(disk/"queue/max_segment_size", "4095\n"),
            "queue-malformed":(disk/"queue/max_hw_sectors_kb", "064\n")}
        if case in updates: updates[case][0].write_text(updates[case][1])
        if case == "wrong-lun": (disk/"device").unlink(); (disk/"device").symlink_to(ctl/"host3/target3:0:0/3:0:0:1")
        elif case == "wrong-controller": (ctl/"of_node").unlink(); (ctl/"of_node").symlink_to(p/"dt")
        elif case == "wrong-driver": (ctl/"driver").unlink(); (ctl/"driver").symlink_to(p/"drivers")
        elif case == "wrong-root": (p/"dt/compatible").write_bytes(b"google,other\0")
        elif case == "root-list": (p/"dt/compatible").write_bytes(b"google,ZUMA\0google,ZUMA SHIBA\0")
        elif case == "wrong-compatible": (p/"dt/shiba-ufs-handoff/ufs@13200000/compatible").write_bytes(b"samsung,other\0")
        elif case == "holder": (disk/"holders/dm-0").touch()
        elif case == "mounted": (p/"proc/mounts").write_text("/dev/sda13 /mnt ext4 rw 0 0\n")
        elif case == "missing-lun": (blocks/"sdd").unlink()
        elif case == "missing-partition": (blocks/"sda62").unlink()
        code = source.replace("export PATH=/bin", 'export PATH="$SHIBA_TEST_PATH"')
        for old, new in {"/sys/class/block/":str(blocks)+"/", "/sys/firmware/devicetree/base/":str(p/"dt")+"/",
                         "/sys/bus/platform/drivers/":str(p/"drivers")+"/", "/dev/$boot":str(dev)+"/$boot",
                         "/dev/sda":str(dev)+"/sda", "/run/":str(ram)+"/", "/proc/":str(p/"proc")+"/"}.items():
            code = code.replace(old, new)
        code = code.replace("test -b ", "test -f ")
        release = "wrong" if case == "wrong-release" else "7.3.0-rc7-shiba-ufs-restore1"
        devt = "8:e" if case == "wrong-devt" else "8:d"
        wrapper = """bb() {
    if [ "$1" = sleep ]; then return 0; fi
    if [ "$1" = uname ]; then printf '%s\\n' 'RELEASE'; return; fi
    if [ "$1" = stat ] && [ "$3" = '%t:%T' ]; then
        case "$4" in *sda13) printf 'PARTDEVT\\n';; *sda) printf '8:0\\n';; *) exit 92;; esac
        return
    fi
    BUSYBOX "$@"
}""".replace("RELEASE", release).replace("PARTDEVT", devt).replace("BUSYBOX", shlex.quote(args.busybox))
        code = code.replace('bb() { /bin/busybox "$@"; }', wrapper)
        trial = "wrong" if case == "wrong-trial" else "mainline-ufs-image-restore-v1"
        r = subprocess.run([args.busybox, "sh", "-c", code, "gate", *(["unexpected"] if case == "arguments" else [])],
                           env={**os.environ, "SHIBA_TEST_PATH":os.environ["PATH"], "SHIBA_DEBUG_TRIAL":trial},
                           capture_output=True, text=True, timeout=10)
        expected = case in {"ready", "root-list", "swap-enabled-empty"}
        assert (r.returncode == 0) == expected, (case, r.returncode, r.stdout, r.stderr)
        records = [json.loads(line) for line in r.stdout.splitlines()]
        assert len(records) == 1 and records[0]["kind"] == "preflight" and records[0]["accepted"] == expected, (case, records)
        passed += 1
print(json.dumps({"cases":passed, "actual_shell_gate":True, "boundary":"private files model sysfs, block type, devt and uname; no physical reads/writes"}))
