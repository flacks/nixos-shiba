#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compare one private Shiba UART capture with independent SSH public records.

Offline only. Never print key material, set trust, or interact with the phone.
"""

import argparse
import base64
import hashlib
import os
import re
import stat
import sys

TRIALS = ("handheld-1", "handheld-2", "slot-maintenance-1", "keymint-info-1", "keymint-test-1",
          "usb-reconnect-1", "usb-reconnect-2", "ufs-ready-1", "ufs-geometry-1", "storage-probe-1", "storage-first-1",
          "storage-counter-1", "storage-third-1", "storage-last-1", "storage-pair-1", "storage-walk-1", "storage-open-1", "storage-missing-1", "storage-fallback-1", "storage-ready-1", "storage-generate-1", "storage-follow-1", "storage-follow-2", "storage-follow-3", "storage-follow-4", "storage-follow-5", "storage-follow-6", "storage-follow-7")
PREFIX = b"172.16.88.2 "
STAGE2 = b"SHIBA_STAGE2_SSH_HOST_KEY "
BANNER = b"<<< NixOS Stage 2 >>>"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def private_file(path, limit=4096):
    # Inspect the inode without opening a device if given the serial path by mistake.
    fd = os.open(path, os.O_PATH | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                and not info.st_mode & 0o077, "expected a private regular file")
        with open(f"/proc/self/fd/{fd}", "rb") as source:
            data = source.read(limit + 1)
        require(0 < len(data) <= limit and data.endswith(b"\n"), "incomplete or oversized file")
        return data.replace(b"\r\n", b"\n")
    finally:
        os.close(fd)


def public(line):
    match = re.fullmatch(rb"ssh-ed25519 ([A-Za-z0-9+/]{68})(?: [ -~]+)?", line)
    require(match, "invalid public key line")
    blob = base64.b64decode(match[1], validate=True)
    require(blob.startswith(b"\0\0\0\x0bssh-ed25519\0\0\0\x20"), "invalid Ed25519 wire format")
    return blob


def known(path):
    line = private_file(path)
    require(re.fullmatch(re.escape(PREFIX) + rb"ssh-ed25519 [A-Za-z0-9+/]{68}\n", line),
            "expected a single Shiba known-hosts entry")
    return public(line[len(PREFIX):-1])


def stage1(record):
    lines = record.split(b"\n")
    require(len(lines) == 4 and lines[0] == b"Public key portion is:" and not lines[3],
            "incomplete Dropbear record")
    key = public(lines[1])
    digest = base64.b64encode(hashlib.sha256(key).digest()).rstrip(b"=")
    require(lines[2] == b"Fingerprint: SHA256:" + digest, "Dropbear fingerprint mismatch")
    return key


def check(args):
    log = private_file(args.capture, 16 * 1024 * 1024)
    installed = known(args.installed_known_hosts)
    if args.boot_record is not None:
        return check_capture(log, installed, args.trial, boot_record=private_file(args.boot_record))
    return check_capture(log, installed, args.trial, locked_known_hosts=args.locked_known_hosts)


def check_capture(log, installed, trial, *, boot_record=None, locked_known_hosts=None):
    require((boot_record is None) != (locked_known_hosts is None), "expected one SSH record")
    markers = [b"Linux version ", b"* Mobile NixOS stage-1 *", b"Public key portion is:\n"]
    if boot_record is not None:
        markers.extend([BANNER, STAGE2])
    else:
        require(BANNER not in log and STAGE2 not in log, "capture has reached stage 2")
    require(all(log.count(m) == 1 for m in markers), "missing or repeated boot marker")
    offsets = [log.index(m) for m in markers]
    require(offsets == sorted(offsets), "boot markers out of order")
    trials = re.findall(rb"shiba_trial=(\S*)", log)
    diagnostic = {"ufs-ready-1": b"ufs_ready", "ufs-geometry-1": b"ufs_geometry",
                  "storage-probe-1": b"storage_probe", "storage-first-1": b"storage_first",
                  "storage-counter-1": b"storage_counter", "storage-third-1": b"storage_third",
                  "storage-last-1": b"storage_last", "storage-pair-1": b"storage_pair",
                  "storage-walk-1": b"storage_walk", "storage-open-1": b"storage_open", "storage-missing-1": b"storage_missing", "storage-fallback-1": b"storage_fallback", "storage-ready-1": b"storage_ready", "storage-generate-1": b"storage_generate", "storage-follow-1": b"storage_follow", "storage-follow-2": b"storage_follow", "storage-follow-3": b"storage_follow", "storage-follow-4": b"storage_follow", "storage-follow-5": b"storage_follow", "storage-follow-6": b"storage_follow", "storage-follow-7": b"storage_follow"}.get(trial)
    expected = b"usb-reconnect-2" if diagnostic else trial.encode()
    require(trials and all(t == expected for t in trials)
            and offsets[0] < log.index(b"shiba_trial=") < offsets[1], "unexpected trial")
    markers = re.findall(rb"shiba\.(ufs_ready|ufs_geometry|storage_probe|storage_first|storage_counter|storage_third|storage_last|storage_pair|storage_walk|storage_open|storage_missing|storage_fallback|storage_ready|storage_generate|storage_follow)=(\S*)", log)
    revision = trial.rsplit("-", 1)[1].encode() if diagnostic == b"storage_follow" else b"1"
    require(bool(markers) == bool(diagnostic) and all(m == (diagnostic, revision) for m in markers),
            "unexpected diagnostic marker")
    if diagnostic:
        require(offsets[0] < log.index(b"shiba." + diagnostic + b"=") < offsets[1],
                "misplaced diagnostic marker")
    if diagnostic in (b"storage_probe", b"storage_first", b"storage_counter", b"storage_third", b"storage_last", b"storage_pair", b"storage_walk", b"storage_open", b"storage_missing", b"storage_fallback", b"storage_ready", b"storage_generate", b"storage_follow"):
        require(set(re.findall(rb"kvm-arm\.mode=(\S*)", log)) == {b"protected"} and
                offsets[0] < log.index(b"kvm-arm.mode=protected") < offsets[1],
                "missing or ambiguous protected KVM mode")

    record = log[offsets[2]:].split(b"\n", 3)
    require(len(record) == 4, "truncated stage 1 record")
    early = stage1(b"\n".join(record[:3]) + b"\n")
    require(early != installed, "reused installed identity")
    # Dropbear also logs the client's fingerprint on every successful login.
    # Keep counting unexpected public keys, including duplicates.
    keys = len(re.findall(rb"ssh-ed25519 (?!key SHA256:[A-Za-z0-9+/]{43}\s)", log))
    if boot_record is not None:
        require(keys == 2 and b"\n" + STAGE2 in log, "ambiguous stage 2 key")
        require(early == stage1(boot_record), "stage 1 record mismatch")
        final = log.split(STAGE2, 1)[1].split(b"\n", 1)[0]
        require(public(final) == installed, "installed host mismatch")
        return "stage 1 record and installed SSH pin match UART"
    require(keys == 1 and early == known(locked_known_hosts), "stage 1 SSH candidate mismatch")
    return "stage 1 SSH candidate matches UART and differs from installed pin"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", help="private UART log or complete prefix from this boot")
    parser.add_argument("--trial", choices=TRIALS, required=True)
    parser.add_argument("--installed-known-hosts", required=True, help="independent installed pin")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--locked-known-hosts", help="candidate SSH public key while locked")
    mode.add_argument("--boot-record", help="/run/boot/ssh-host-key retrieved using the installed pin")
    try:
        print(check(parser.parse_args()))
    except (OSError, ValueError) as error:
        detail = str(error) if isinstance(error, ValueError) else "cannot open private input"
        print("UART check failed at " + detail, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
