#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the four-LUN read check on synthetic sysfs and regular files only."""

import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "tools/shiba-ufs-queue-read.sh"
DISKS = ("sda", "sdb", "sdc", "sdd")
SIZES = (499490816, 65536, 65536, 8192)

# Only the fixture's shell functions can execute findmnt, stat and dd.
# Each regular file contains exactly the synthetic block at offset 4096.
MODEL = r"""
findmnt() {
    [[ $* == '-rn -o SOURCE,FSTYPE /' ]] || return 1
    printf '%s %s\n' "$root/dev/mapper/mobile-root" "$fstype"
}
stat() {
    [[ $# == 3 && $1 == -Lc && $2 == '%t %T' && $3 == "$root/dev/$disk" ]] || return 1
    cat "$root/numbers/$disk"
}
dd() {
    [[ $# == 6 && $* == "if=$root/dev/$disk bs=4096 skip=1 count=1 iflag=direct status=none" ]] || return 1
    printf '%s\n' "$disk" >> "$root/reads"
    cat "$root/after/$disk" > "$root/sys/class/block/$disk/stat"
    cat "$root/dev/$disk"
    # Simulate a read error even when the downstream hash command succeeds.
    [[ $disk != "$fail_disk" ]]
}
"""


class QueueRead(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.block = self.root / "sys/class/block"
        self.host = self.root / "sys/devices/platform/shiba-ufs-handoff/13200000.ufs"
        self.host.mkdir(parents=True)
        for folder in ("bin", "numbers", "after", "dev/mapper", "sys/class/block/dm-0/slaves"):
            (self.root / folder).mkdir(parents=True)
        for name in ("cat", "basename", "readlink", "sha256sum", "cut", "tee", "wc"):
            (self.root / "bin" / name).symlink_to(shutil.which(name))
        self.reads = self.root / "reads"
        self.reads.touch()
        (self.root / "dev/dm-0").touch()
        (self.root / "dev/mapper/mobile-root").symlink_to("../dm-0")
        (self.block / "sda35").mkdir()
        self.slave = self.block / "dm-0/slaves/sda35"
        self.slave.symlink_to(self.block / "sda35")
        platform = self.root / "sys/bus/platform/drivers/exynos-ufshc"
        sd = self.root / "sys/bus/scsi/drivers/sd"
        platform.mkdir(parents=True)
        sd.mkdir(parents=True)
        (self.host / "driver").symlink_to(platform)
        hashes = []
        for lun, disk in enumerate(DISKS):
            target = self.host / f"host0/target0:0:0/0:0:0:{lun}"
            (target / "power").mkdir(parents=True)
            (target / "driver").symlink_to(sd)
            node = self.block / disk
            (node / "queue").mkdir(parents=True)
            (node / "device").symlink_to(target)
            fields = {
                "device/state": "running", "device/power/runtime_status": "active",
                "queue/logical_block_size": 4096, "queue/physical_block_size": 4096,
                "dev": f"8:{16 * lun}", "ro": int(lun != 0), "size": SIZES[lun],
            }
            for key, value in fields.items():
                (node / key).write_text(f"{value}\n")
            (self.root / "numbers" / disk).write_text(f"8 {16 * lun:x}\n")
            (self.root / "after" / disk).write_text("11 0 88 0\n")
            block = bytes([lun]) * 4096
            (self.root / "dev" / disk).write_bytes(block)
            hashes.append(hashlib.sha256(block).hexdigest() + "\n")
        self.digest = hashlib.sha256("".join(hashes).encode()).hexdigest() + "\n"

    def run_check(self, *, fstype="ext4", fail_disk=""):
        for disk in DISKS:
            (self.block / disk / "stat").write_text("10 0 80 0\n")
        script = SCRIPT.read_text()
        self.assertEqual(script.count("-b $device"), 1)
        script = script.replace("-b $device", "-f $device")
        script = script.replace("/sys/", "$root/sys/").replace("/dev/", "$root/dev/")
        return subprocess.run([shutil.which("bash"), "-c", MODEL + script],
                              cwd=self.root, env={"PATH": str(self.root / "bin"),
                                                  "root": str(self.root), "fstype": fstype,
                                                  "fail_disk": fail_disk},
                              text=True, capture_output=True, timeout=5)

    def refused(self, count, **kwargs):
        self.reads.write_text("")
        result = self.run_check(**kwargs)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertEqual(self.reads.read_text().splitlines(), list(DISKS[:count]))

    def test_ordered_digest_with_concurrent_reads(self):
        (self.root / "after/sda").write_text("14 0 112 0\n")
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, self.digest)
        self.assertEqual(self.reads.read_text().splitlines(), list(DISKS))

    def test_root(self):
        self.refused(0, fstype="tmpfs")
        self.slave.unlink()
        self.refused(0)

    def test_other_root_mapping(self):
        mapper = self.root / "dev/mapper/mobile-root"
        mapper.unlink()
        mapper.symlink_to("../dm-1")
        self.refused(0)

    def test_controller(self):
        (self.host / "driver").unlink()
        self.refused(0)

    def test_same_size_luns_cannot_swap(self):
        (self.block / "sdb/device").unlink()
        (self.block / "sdb/device").symlink_to((self.block / "sdc/device").resolve())
        self.refused(1)

    def test_last_disk_driver(self):
        (self.block / "sdd/device/driver").unlink()
        self.refused(3)

    def test_symlink_instead_of_node(self):
        device = self.root / "dev/sdd"
        device.unlink()
        device.symlink_to(self.root / "dev/sdc")
        self.refused(3)

    def test_geometry_policy_and_state(self):
        for path, value in (("sda/ro", "1"), ("sdb/ro", "0"), ("sdc/ro", "0"),
                            ("sdd/ro", "0"), ("sda/size", "499490808"), ("sdd/size", "65536"),
                            ("sdd/queue/logical_block_size", "512"), ("sdd/queue/physical_block_size", "512"),
                            ("sdd/dev", "8:32"), ("sdd/device/state", "offline"),
                            ("sdd/device/power/runtime_status", "suspended")):
            with self.subTest(path=path):
                field = self.block / path
                original = field.read_text()
                try:
                    field.write_text(value + "\n")
                    self.refused(DISKS.index(path[:3]))
                finally:
                    field.write_text(original)

    def test_read_failure_after_three_successes(self):
        self.refused(4, fail_disk="sdd")

    def test_read_length_independent_of_disk_activity(self):
        for length in (0, 4095, 4097):
            with self.subTest(length=length):
                (self.root / "dev/sdd").write_bytes(b"x" * length)
                self.refused(4)

    def test_require_completed_io_and_eight_sectors(self):
        for stats in ("10 0 88 0", "11 0 87 0"):
            with self.subTest(stats=stats):
                (self.root / "after/sdd").write_text(stats + "\n")
                self.refused(4)


if __name__ == "__main__":
    unittest.main()
