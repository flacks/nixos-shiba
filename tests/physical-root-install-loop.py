"""Run the actual installer on an owned sparse loop extent and reopen it."""

import argparse
import errno
from hashlib import file_digest
import json
import os
from pathlib import Path
import pty
import re
import secrets
import select
import signal
import stat
import subprocess
import tempfile
import time


SOURCE = Path(__file__).resolve().parents[1] / "tools/shiba-physical-root-install.sh"
BLOCK = 4096
EDGE = 4 * 1024 * 1024
LUKS_OFFSET = 16 * 1024 * 1024
CLOCK = time.monotonic
PROMPT = re.compile(rb"(?:Enter passphrase[^\r\n]*|Verify passphrase): $")


def run(*command, **kwargs):
    return subprocess.run(command, check=True, capture_output=True, timeout=180, **kwargs)


def launch_installer(environment, secret, expected_prompts):
    pid, terminal = pty.fork()
    if pid == 0:
        os.execvpe("sh", ["sh", "-eu", "-c", '. "$1"; install_root', "fixture", SOURCE], environment)
    transcript = bytearray()
    handled = 0
    exited = False
    deadline = CLOCK() + 600
    try:
        while CLOCK() < deadline:
            if not select.select([terminal], [], [], 1)[0]:
                continue
            try:
                chunk = os.read(terminal, 8192)
            except OSError as error:
                if error.errno != errno.EIO:  # Linux reports EIO at PTY close.
                    raise
                break
            if not chunk:
                break
            transcript.extend(chunk)
            if PROMPT.search(transcript[handled:]):
                os.write(terminal, secret + b"\n")
                handled = len(transcript)
                expected_prompts -= 1
                assert expected_prompts >= 0, "Unexpected extra passphrase prompt"
        else:
            raise TimeoutError("Loop installation timed out")
        _, status = os.waitpid(pid, 0)
        exited = True
        output = bytes(transcript)
        assert secret not in output, "Cryptsetup echoed the passphrase"
        assert status == 0, output.decode(errors="replace")[-2500:]
        assert expected_prompts == 0, output.decode(errors="replace")[-2000:]
        return output
    finally:
        if not exited:
            os.killpg(pid, signal.SIGTERM)
            os.waitpid(pid, 0)
        os.close(terminal)


def populated_extent(args, workspace):
    seed = args.seed
    if seed is None:
        seed = workspace / "seed.ext4"
        seed.touch()
        os.truncate(seed, 64 * 1024**2)
        fixture = workspace / "source"
        fixture.mkdir()
        (fixture / "identity").write_text("Shiba installer loop fixture\n")
        run("mkfs.ext4", "-q", "-b", str(BLOCK), "-E", "nodiscard", "-d", fixture, seed)
    with seed.open("rb") as stream:
        digest = file_digest(stream, "sha256").hexdigest()
    assert args.seed_sha256 in (None, digest)
    assert args.device_bytes - LUKS_OFFSET > seed.stat().st_size
    assert not args.device_bytes % BLOCK

    backing = workspace / "disk.raw"
    original_edge = os.urandom(BLOCK)
    other_edge = os.urandom(BLOCK)
    with backing.open("xb") as stream:
        stream.truncate(2 * EDGE + args.device_bytes)
        stream.seek(EDGE - BLOCK)
        stream.write(original_edge)
        stream.seek(EDGE + args.device_bytes)
        stream.write(other_edge)
    device = run("losetup", "--find", "--show", "--nooverlap", "--sector-size", str(BLOCK),
                 "--offset", str(EDGE), "--sizelimit", str(args.device_bytes), backing).stdout.decode().strip()
    assert re.fullmatch(r"/dev/loop[0-9]+", device)
    name = f"shiba-install-test-{secrets.token_hex(6)}"
    reopened = f"{name}-reopen"
    try:
        verify_extent(device, backing, args.device_bytes)
        environment = {
            **os.environ, "LC_ALL": "C", "state": str(workspace / "state"),
            "seed_bytes": str(seed.stat().st_size), "seed_sha256": digest,
            "target": device, "map_name": name, "root_bytes": str(args.device_bytes),
            "probe_command": "blkid",
        }
        with seed.open("rb") as stream:
            result = run("sh", "-eu", "-c", '. "$1"; receive_seed', "fixture", SOURCE,
                         env=environment, stdin=stream)
        assert b"SHIBA_ROOT_SEED_READY" in result.stdout

        secret = secrets.token_urlsafe(24).encode()
        started = CLOCK()
        report = launch_installer(environment, secret, expected_prompts=3)
        assert b"SHIBA_ROOT_INSTALLED" in report
        assert not Path(f"/dev/mapper/{name}").exists()
        run("cryptsetup", "open", "--readonly", "--type", "luks2", "--key-file", "-", device,
            reopened, input=secret)
        mapping = f"/dev/mapper/{reopened}"
        run("e2fsck", "-f", "-n", mapping)
        report = run("dumpe2fs", "-h", mapping, env={**os.environ, "LC_ALL": "C"}).stdout
        blocks = int(re.search(rb"(?m)^Block count:\s+(\d+)$", report)[1])
        assert blocks * BLOCK == args.device_bytes - LUKS_OFFSET
        query = "cat /nix-path-registration" if args.generation else "cat /identity"
        data = run("debugfs", "-R", query, mapping).stdout
        assert data.splitlines() if args.generation else data == b"Shiba installer loop fixture\n"
        if args.generation:
            first = next(line for line in data.splitlines() if re.match(
                rb"^/nix/store/[a-z0-9]+-nixos-system-", line))
            assert first == os.fsencode(args.generation)

        with backing.open("rb") as stream:
            stream.seek(EDGE - BLOCK)
            assert stream.read(BLOCK) == original_edge
            stream.seek(EDGE + args.device_bytes)
            assert stream.read(BLOCK) == other_edge
        return {"root_bytes": args.device_bytes, "seed_bytes": seed.stat().st_size,
                "seed_sha256": digest, "filesystem_bytes": blocks * BLOCK,
                "luks2_reopened_read_only": True, "adjacent_canaries_match": True,
                "elapsed_seconds": round(CLOCK() - started, 2)}
    finally:
        for owned_name in (reopened, name):
            if Path(f"/dev/mapper/{owned_name}").exists():
                run("cryptsetup", "close", owned_name)
        verify_extent(device, backing, args.device_bytes)
        run("losetup", "--detach", device)


def verify_extent(device, backing, size):
    location = Path("/sys/class/block") / Path(device).name / "loop"
    assert Path((location / "backing_file").read_text().strip()).resolve() == backing
    assert int((location / "offset").read_text()) == EDGE
    assert int((location / "sizelimit").read_text()) == size


def verify_gpt_partition_probe(workspace):
    def require_block_node(device, sysfs):
        info = device.lstat()
        assert stat.S_ISBLK(info.st_mode)
        device_number = f"{os.major(info.st_rdev)}:{os.minor(info.st_rdev)}"
        assert (sysfs / "dev").read_text().strip() == device_number

    backing = workspace / "signature-gpt.raw"
    with backing.open("xb") as stream:
        stream.truncate(64 * 1024**2)
    run("sfdisk", "--sector-size", str(BLOCK), backing,
        input=b'label: gpt\nunit: sectors\n\nstart=256, size=8192, type=linux, name="nixos-root"\n')
    disk = Path(run("losetup", "--find", "--show", "--nooverlap", "--partscan",
                    "--sector-size", str(BLOCK), backing).stdout.decode().strip())
    assert re.fullmatch(r"/dev/loop[0-9]+", str(disk))
    sysfs = Path("/sys/class/block") / disk.name
    loop_backing = sysfs / "loop/backing_file"
    try:
        assert Path(loop_backing.read_text().strip()).resolve() == backing
        partition = disk.with_name(disk.name + "p1")
        deadline = CLOCK() + 5
        while not partition.is_block_device() and CLOCK() < deadline:
            time.sleep(0.1)
        child = (Path("/sys/class/block") / partition.name).resolve(strict=True)
        assert partition.is_block_device() and child.parent == sysfs.resolve(strict=True)
        assert (child / "start").read_text().strip() == "2048"
        assert (child / "size").read_text().strip() == "65536"

        details = run("blkid", "-p", "-o", "export", partition).stdout.splitlines()
        assert b"PART_ENTRY_NAME=nixos-root" in details
        assert not any(line.startswith((b"TYPE=", b"PTTYPE=")) for line in details)
        command = ["sh", "-eu", "-c", '. "$1"; check_storage_signatures', "fixture", SOURCE]
        environment = {**os.environ, "target": str(partition), "probe_command": "blkid"}
        empty = subprocess.run(command, env=environment, capture_output=True, timeout=10)
        assert empty.returncode == 0, empty.stderr.decode(errors="replace")

        require_block_node(partition, child)
        run("mkfs.ext4", "-q", "-b", str(BLOCK), partition)
        populated = subprocess.run(command, env=environment, capture_output=True, timeout=10)
        assert populated.returncode != 0
        assert b"recognized storage signature" in populated.stderr
    finally:
        assert Path(loop_backing.read_text().strip()).resolve() == backing
        require_block_node(disk, sysfs)
        run("losetup", "--detach", disk)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=Path)
    parser.add_argument("--seed-sha256")
    parser.add_argument("--generation")
    parser.add_argument("--device-bytes", type=int, default=192 * 1024**2)
    args = parser.parse_args()
    assert os.getuid() == 0, "The private loop and device-mapper fixture needs root"
    assert (args.seed is None) == (args.seed_sha256 is None) == (args.generation is None)
    with tempfile.TemporaryDirectory(prefix="shiba-root-install-loop-", dir="/var/tmp") as directory:
        workspace = Path(directory)
        verify_gpt_partition_probe(workspace)
        print(json.dumps(populated_extent(args, workspace), sort_keys=True))


if __name__ == "__main__":
    main()
