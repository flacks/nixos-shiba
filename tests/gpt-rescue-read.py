"""Run the rescue shell against harmless files and modeled device operations."""

import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
from tempfile import TemporaryDirectory


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--busybox")
args = parser.parse_args()
repo = Path(__file__).resolve().parents[1]
source = repo / "tools/gpt-rescue-read.sh"
assert source.is_file(), "Missing rescue capture command"
geometry = json.loads((repo / "tests/fixtures/shiba-storage-256gb.json").read_bytes())
blocks = geometry["inventory"]["blocks"]
rows = sorted(f"{b['name']} {b['ro']} {b['start512']} {b['size512']} {b['partname']}\n"
              for b in blocks)

with TemporaryDirectory(prefix="gpt-rescue-read-") as temp:
    root = Path(temp)

    def write(name, text):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    for folder in ("run", "dt/shiba-ufs-handoff/ufs@13200000", "drivers/exynos-ufshc"):
        (root / folder).mkdir(parents=True)
    controller = root / "controller"
    controller.mkdir()
    (controller / "of_node").symlink_to(root / "dt/shiba-ufs-handoff/ufs@13200000")
    (controller / "driver").symlink_to(root / "drivers/exynos-ufshc")
    cls = root / "sys/class/block"
    cls.mkdir(parents=True)
    for lun, disk in enumerate(("sda", "sdb", "sdc", "sdd")):
        scsi = controller / f"host3/target3:0:0/3:0:0:{lun}"
        node = scsi / "block" / disk
        node.mkdir(parents=True)
        (node / "device").symlink_to(scsi)
        (cls / disk).symlink_to(node)
        for key in ("logical_block_size", "physical_block_size"):
            write(f"sys/class/block/{disk}/queue/{key}", "4096\n")
    write("sys/class/scsi_disk/3:0:0:0/shiba_gpt_rollback", "0\n")
    write("proc/cmdline", "console=ttySAC0 gpt shiba_trial=mainline-gpt-rescue-v1\n")
    write("proc/self/mountinfo", "25 1 0:1 / / rw - rootfs rootfs rw\n")
    for block in blocks:
        name = block["name"]
        node = cls / name
        if block["partname"] != "-":
            disk = (cls / name[:3]).resolve()
            (disk / name).mkdir()
            node.symlink_to(disk / name)
            write(f"sys/class/block/{name}/partition", name[3:] + "\n")
            write(f"sys/class/block/{name}/uevent", "PARTNAME=" + block["partname"] + "\n")
            write(f"sys/class/block/{name}/start", str(block["start512"]) + "\n")
        write(f"sys/class/block/{name}/ro", "1\n")
        write(f"sys/class/block/{name}/size", str(block["size512"]) + "\n")
    for name, devt in (("sda", "8:0"), ("sda13", "8:13"), ("sda23", "259:7")):
        write(f"sys/class/block/{name}/dev", devt + "\n")
        write(f"dev/{name}", "")
    body = source.read_text()
    for old, new in (("/sys/firmware/devicetree/base", "/dt"),
                     ("/sys/bus/platform/drivers", "/drivers"),
                     ("/sys/", "/sys/"), ("/dev/", "/dev/"), ("/proc/", "/proc/"),
                     ("/run", "/run")):
        body = body.replace(old, "@fixture@" + new)
    body = body.replace("@fixture@@fixture@", "@fixture@").replace("@fixture@", str(root))
    body = body.replace("test -b ", "test -f ")
    applet = shlex.quote(args.busybox) if args.busybox else "command"
    wrapper = """bb() {
    case "$1" in
        uname) printf '7.3.0-rc7-shiba-gpt-rollback1\\n';;
        id) printf '0\\n';;
        stat)
            case "$*" in
                *'%t:%T'*sda13) printf '8:d\\n';;
                *'%t:%T'*sda23) printf '103:7\\n';;
                *'%t:%T'*sda) printf '8:0\\n';;
                *'%t'*) printf '1021994\\n';;
                *) exit 90;;
            esac;;
        dd) printf '%s\\n' "$*" >>@log@; printf 'fixture payload';;
        *) @applet@ "$@";;
    esac
}""".replace("@log@", shlex.quote(str(root / "reads"))).replace("@applet@", applet)
    assert body.count('bb() { /bin/busybox "$@"; }') == 1
    body = body.replace('bb() { /bin/busybox "$@"; }', wrapper)
    body = body.replace("export PATH=/bin", "export PATH=\"$SHIBA_TEST_PATH\"")
    shell = [args.busybox, "sh"] if args.busybox else ["/bin/sh"]

    def invoke(*argv):
        return subprocess.run([*shell, "-c", body, "gpt-rescue-read", *argv],
                              env={**os.environ, "SHIBA_TEST_PATH": os.environ["PATH"]},
                              capture_output=True, text=True, timeout=8)

    inventory = invoke("inventory")
    assert inventory.returncode == 0, inventory.stderr
    assert inventory.stdout.splitlines(keepends=True)[1:] == rows
    assert "grant=0" in inventory.stdout.splitlines()[0]
    for name, device, skip, count in (
        ("gpt-primary", "sda", 0, 6), ("gpt-backup", "sda", 62436347, 5),
        ("boot-a", "sda13", 0, 16384), ("boot-b", "sda23", 0, 16384),
    ):
        for copy in ("1", "2"):
            capture = invoke("read", name, copy)
            assert capture.returncode == 0 and capture.stdout == "fixture payload", capture.stderr
            assert (root / "reads").read_text().splitlines()[-1] == (
                f"dd if={root}/dev/{device} bs=4096 skip={skip} count={count} iflag=direct")
    before = (root / "reads").read_bytes()
    assert invoke("read", "boot-b", "2").returncode != 0
    assert invoke("read", "/dev/sda", "1").returncode != 0
    assert invoke("read", "boot-a", "3").returncode != 0
    for path, bad, original in (
        ("sys/class/scsi_disk/3:0:0:0/shiba_gpt_rollback", "primary\n", "0\n"),
        ("sys/class/block/sda23/start", "2082232\n", "2082224\n"),
        ("sys/class/block/sdc/ro", "0\n", "1\n"),
        ("proc/self/mountinfo", "25 1 259:7 / /mnt ro - ext4 /dev/sda23 ro\n",
         "25 1 0:1 / / rw - rootfs rootfs rw\n"),
        ("proc/cmdline", "shiba_trial=mainline-gpt-rescue-v1\n",
         "console=ttySAC0 gpt shiba_trial=mainline-gpt-rescue-v1\n"),
    ):
        write(path, bad)
        assert invoke("inventory").returncode != 0, path
        write(path, original)
    assert (root / "reads").read_bytes() == before

print("Rescue shell passed 8 fixed stream cases and 8 refusal cases")
