#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the diagnostic UFS queue, completion and one-shot probe in memory."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import ufs_queue


def geometry_outcome(log):
    """Report cached properties only for a single, unmixed geometry trial."""
    prefix = b"shiba-ufs-geometry: "
    trials = set(re.findall(rb"shiba_trial=(\S*)", log))
    marks = set(re.findall(rb"shiba\.ufs_(\w+)=(\S*)", log))
    if trials != {b"usb-reconnect-2"} or marks != {(b"geometry", b"1")}:
        return "inconclusive"
    if (b"shiba-ufs-ready:" in log or log.count(prefix) != 1 or
            log.index(b"shiba.ufs_geometry=1") > log.index(prefix)):
        return "inconclusive"
    match = re.fullmatch(
        rb"region0=(0|[1-9]\d{0,2}) advanced=([01]) mcq=([01]) byte_units=([01]) aligned512=([01])",
        log.partition(prefix)[2].split(b"\n", 1)[0].rstrip(b"\r"))
    if not match or int(match[1]) > 255:
        return "inconclusive"
    units, advanced, mcq, byte_units, aligned = map(int, match.groups())
    if not 1 <= units <= 128 or advanced or mcq or byte_units:
        return "unsupported cached geometry"
    mapping = ("512-byte alignment allowed" if aligned else
               "512-byte alignment or padding check failed")
    return f"legacy region zero, {units * 512} data blocks, single queue, {mapping}"


def test_geometry(exe):
    marker = b"Kernel command line: shiba_trial=usb-reconnect-2 shiba.ufs_geometry=1\r\n"
    records = subprocess.check_output([exe, "geometry"], timeout=5).splitlines()
    assert len(records) == 261
    line = b"[2] " + records[64] + b"\r\n"
    log = marker + line
    assert "32768 data blocks" in geometry_outcome(log)
    assert "512-byte alignment allowed" in geometry_outcome(log)
    for units in range(256):
        value = geometry_outcome(marker + records[units])
        if 1 <= units <= 128:
            assert f"{units * 512} data blocks" in value
        else:
            assert value == "unsupported cached geometry"
    for record in records[256:259]:
        assert geometry_outcome(marker + record) == "unsupported cached geometry"
    for record in records[259:]:
        assert "alignment or padding check failed" in geometry_outcome(marker + record)
        assert geometry_outcome(marker + record.replace(b"mcq=0", b"mcq=1")) == "unsupported cached geometry"
    for bad in (line, marker, line + marker, log + line, log[:-3], log.replace(b"=64", b"=256"),
                log.replace(b"usb-reconnect-2", b"usb-reconnect-1"),
                log + b"shiba.ufs_ready=1\n", log + b"shiba-ufs-ready: begin=1\n"):
        assert geometry_outcome(bad) == "inconclusive"
    print("Shiba cached geometry passed 256 sizes, five queue controls and three exclusions")


def outcome(log):
    """Require one controller completion and one matching result per request."""
    prefix = b"shiba-ufs-ready: "
    lines = [line.partition(prefix)[2].strip() for line in log.splitlines() if prefix in line]
    ok = b" result=0 resid=0 sense=00/00/00/00"
    if len(lines) != 7 or lines[-1] != b"closed" or lines[0] != b"begin=1" or lines[3:6] != [
            b"begin=2", b"completion result=0", b"end=2" + ok]:
        return "inconclusive"
    if lines[1:3] == [b"completion result=0", b"end=1" + ok]:
        return "ready twice without startup attention"
    if lines[1] == b"completion result=2" and lines[2] in (
            b"end=1 result=2 resid=0 sense=70/06/29/00",
            b"end=1 result=2 resid=0 sense=72/06/29/00"):
        return "startup attention followed by ready"
    return "inconclusive"


def upiu_outcome(log):
    """Cross-check the two no-data response headers against the SCSI records."""
    result = outcome(log)
    entries = re.findall(rb"shiba-ufs-(ready|upiu): ([^\r\n]*)", log)
    if result == "inconclusive" or [kind for kind, _ in entries] != [
            b"ready", b"upiu", b"ready", b"ready",
            b"ready", b"upiu", b"ready", b"ready", b"ready"]:
        return "inconclusive"
    for start in (0, 4):
        raw, scsi, end = (fields for _, fields in entries[start + 1:start + 4])
        match = re.fullmatch(
            rb"ocs=0 type=21 lun=1 tag=1 set=0 ehs=0 code=([01]) status=([02]) "
            rb"flags=0 resid=0 segment=([0-9]{1,5}) sense=([0-9]{1,5})", raw)
        if not match or scsi != b"completion result=" + match[2]:
            return "inconclusive"
        code, status, segment, sense = map(int, match.groups())
        if not status:
            if code or segment or sense:
                return "inconclusive"
        else:
            fixed = b"sense=70/" in end
            if code and (start or not fixed or sense != 18):
                return "inconclusive"
            minimum = 14 if fixed else 8
            if not minimum <= sense <= 18 or segment != 2 + sense:
                return "inconclusive"
    return result


def length_outcome(log):
    """Compare raw descriptor fields with two different declared response sizes."""
    if upiu_outcome(log) != "startup attention followed by ready":
        return "inconclusive"
    events = re.findall(rb"shiba-ufs-(ready|upiu|length): ([^\r\n]*)", log)
    command = [b"ready", b"length", b"length", b"upiu", b"ready", b"ready"]
    if [kind for kind, _ in events] != command * 2 + [b"ready"]:
        return "inconclusive"
    rows = []
    for start in (0, 6):
        issue, done, upiu = (text for _, text in events[start + 1:start + 4])
        before = re.fullmatch(rb"issue mcq=([01]) unit=([14]) utrd=(\d{1,5}) cds=0 ldbc=0", issue)
        after = re.fullmatch(rb"done utrd=(\d{1,5}) cqe=(-1|\d{1,5}) cds=0 ldbc=0", done)
        if not before or not after:
            return "inconclusive"
        mcq, unit, capacity = map(int, before.groups())
        utrd, cqe = map(int, after.groups())
        if unit * capacity != 512 or mcq != (cqe != -1):
            return "inconclusive"
        size = 32 + int(re.search(rb" segment=(\d+) ", upiu)[1])
        rows.append((mcq, unit, capacity, utrd, cqe, size))
    if rows[0][:3] != rows[1][:3]:
        return "inconclusive"
    mcq, unit, capacity = rows[0][:3]

    def classify(column):
        if all(row[column] == capacity for row in rows):
            return "unchanged"
        if all(row[column] * unit == row[5] for row in rows):
            return "matches declared lengths"
        return None

    utrd = classify(3)
    cqe = classify(4) if mcq else "absent"
    if not utrd or not cqe:
        return "inconclusive"
    return (f"declared {rows[0][5]}/{rows[1][5]} bytes, "
            f"UTRD {capacity} x {unit} bytes {utrd}, CQE {cqe}")


def marker_outcome(log):
    """Match each change count to its own validated legacy command."""
    if length_outcome(log) != "declared 52/32 bytes, UTRD 128 x 4 bytes unchanged, CQE absent":
        return "inconclusive"
    events = re.findall(rb"shiba-ufs-(ready|upiu|length|marker):([^\r\n]*)", log)
    command = [b"ready", b"length", b"marker", b"length", b"upiu", b"ready", b"ready"]
    if [kind for kind, _ in events] != command * 2 + [b"ready"]:
        return "inconclusive"
    if b"sense=70/" not in events[6][1] or b" code=1 " not in events[4][1]:
        return "inconclusive"
    if events[9][1] != b" declared=32 prefix=32 holes=0 tail=0 changed=32":
        return "inconclusive"
    if events[2][1] == b" declared=52 prefix=52 holes=0 tail=0 changed=52":
        return "52/32 changed bytes, both match declared sizes"
    if events[2][1] == b" declared=52 prefix=64 holes=0 tail=12 changed=64":
        return "64/32 changed bytes, 12 beyond the first declared size"
    return "inconclusive"


def test_lengths(exe):
    for mode, expected in enumerate((
            "UTRD 128 x 4 bytes unchanged, CQE absent",
            "UTRD 512 x 1 bytes unchanged, CQE absent",
            "UTRD 128 x 4 bytes unchanged, CQE unchanged",
            "UTRD 128 x 4 bytes unchanged, CQE matches declared lengths",
            "UTRD 128 x 4 bytes matches declared lengths, CQE absent")):
        log = subprocess.check_output([exe, "1", str(mode)], timeout=5)
        assert length_outcome(log) == "declared 52/32 bytes, " + expected
        for line in re.findall(rb"shiba-ufs-length: [^\r\n]+", log):
            assert length_outcome(log.replace(line, b"", 1)) == "inconclusive"
            assert length_outcome(log.replace(line, line + b"\n" + line, 1)) == "inconclusive"
            for field in line.split()[2:]:
                changed = line.replace(field, field.split(b"=")[0] + b"=77")
                assert length_outcome(log.replace(line, changed, 1)) == "inconclusive"
        if mode == 0:
            assert length_outcome(log.replace(b"cqe=-1", b"cqe=0")) == "inconclusive"
            assert length_outcome(log.replace(b"done utrd=128", b"done utrd=13", 1)) == "inconclusive"
            assert length_outcome(log.replace(b"unit=4", b"unit=1", 1)) == "inconclusive"


def test_markers(log):
    lines = log.splitlines()
    assert len(lines) == 15
    for i, line in enumerate(lines):
        assert marker_outcome(b"\n".join(lines[:i] + lines[i+1:])) == "inconclusive"
        assert marker_outcome(b"\n".join(lines[:i+1] + lines[i:])) == "inconclusive"
    for old, new in ((b"ocs=0", b"ocs=4"), (b"code=1", b"code=0"),
                     (b"utrd=128", b"utrd=13"), (b"tag=1", b"tag=0")):
        assert marker_outcome(log.replace(old, new, 1)) == "inconclusive"
    assert marker_outcome(b"\n".join(lines[2::7])) == "inconclusive"
    lines[2], lines[3] = lines[3], lines[2]
    assert marker_outcome(b"\n".join(lines)) == "inconclusive"
    for record in re.findall(rb"shiba-ufs-marker: [^\r\n]+", log):
        assert marker_outcome(log.replace(record, record + b" extra", 1)) == "inconclusive"
        for field in record.split()[1:]:
            name, value = field.split(b"=")
            changed = record.replace(field, name + b"=" + str(int(value) + 1).encode(), 1)
            assert marker_outcome(log.replace(record, changed, 1)) == "inconclusive"


def test_upiu(log):
    for record in re.findall(rb"shiba-ufs-upiu: [^\r\n]+", log):
        assert upiu_outcome(log.replace(record, b"", 1)) == "inconclusive"
        assert upiu_outcome(log.replace(record, record + b"\n" + record, 1)) == "inconclusive"
        for field in record.split()[1:]:
            name, value = field.split(b"=")
            wrong = name + b"=" + (b"1" if value == b"0" else b"0")
            if field == b"code=1":
                wrong = b"code=2"
            changed = record.replace(field, wrong, 1)
            assert upiu_outcome(log.replace(record, changed, 1)) == "inconclusive", field


def test_outcome():
    def check(lines):
        return outcome(b"\n".join(b"[ 0.1] shiba-ufs-ready: " + line for line in lines))

    clean = [b"begin=1", b"completion result=0", b"end=1 result=0 resid=0 sense=00/00/00/00",
             b"begin=2", b"completion result=0", b"end=2 result=0 resid=0 sense=00/00/00/00",
             b"closed"]
    assert check(clean) == "ready twice without startup attention"
    for sense in (b"70", b"72"):
        sample = [clean[0], b"completion result=2",
                  b"end=1 result=2 resid=0 sense=" + sense + b"/06/29/00", *clean[3:]]
        assert check(sample) == "startup attention followed by ready"
        for i in range(len(sample)):
            assert check(sample[:i] + sample[i+1:]) == "inconclusive"
            assert check(sample[:i+1] + sample[i:]) == "inconclusive"
        for i in (1, 2):
            assert check(sample[:i] + [clean[i]] + sample[i+1:]) == "inconclusive"
        assert check(sample[:3] + [clean[3], sample[1], sample[2]]) == "inconclusive"
        sample[2] = sample[2][:-1] + b"1"
        assert check(sample) == "inconclusive"


def function(source, signature):
    start = source.index(signature)
    return source[start:source.index("\n}", start) + 2] + "\n"


def marker(kernel):
    header = (kernel / "drivers/ufs/core/shiba-rpmb-ufs.h").read_text()
    return function(header, "static inline u8 shiba_ready_marker(")


def status_header(kernel, core):
    """Build the real conversion from raw UFS completion to SCSI result."""
    host = (kernel / "drivers/ufs/host/ufs-exynos.c").read_text()
    header = (kernel / "include/ufs/ufshcd.h").read_text()
    constants = ["enum {"]
    for name in ("zumapro", "gs101"):
        profile = ufs_queue.between(host, f"static const struct exynos_ufs_drv_data {name}_ufs_drvs = {{", "\n};")
        flags = re.search(r"\.quirks\s*=\s*([^,]+),", profile)[1]
        constants.append(f"{name.upper()}_QUIRKS = {flags},")
    quirks = set(re.findall(r"\bUFSHC[DI]_QUIRK_\w+", "\n".join(constants)))
    for flag in sorted(quirks - {"UFSHCD_QUIRK_PRDT_BYTE_GRAN"}):
        constants.insert(1, re.search(rf"\b{flag}\s*=\s*1 << \d+,", header)[0])
    for source, names in (
            ("scsi_status.h", ("DID_OK", "DID_ERROR", "DID_REQUEUE")),
            ("scsi_proto.h", ("SAM_STAT_GOOD", "SAM_STAT_CHECK_CONDITION", "SAM_STAT_BUSY",
                              "SAM_STAT_TASK_SET_FULL", "SAM_STAT_TASK_ABORTED"))):
        text = (kernel / "include/scsi" / source).read_text()
        constants.extend(re.search(rf"\b{name}\s*=\s*0x[0-9a-fA-F]+,", text)[0] for name in names)
    constants.append("};")
    command = (kernel / "include/scsi/scsi_cmnd.h").read_text()
    constants.append(function(command, "static inline void scsi_set_resid("))
    return "\n".join(constants) + "\n" + "".join(function(core, signature) for signature in (
        "static enum utp_ocs ufshcd_get_tr_ocs(",
        "static inline enum upiu_response_transaction\nufshcd_get_req_rsp(",
        "static inline bool ufshcd_is_exception_event(",
        "static inline void ufshcd_copy_sense_data(",
        "static inline int ufshcd_scsi_cmd_status(",
        "static inline int ufshcd_transfer_rsp_status("))


def main(kernel):
    core = (kernel / "drivers/ufs/core/ufshcd.c").read_text()
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        ufs_queue.prepare(tmp, kernel, ready=True)
        (tmp / "ready-status.h").write_text(status_header(kernel, core))
        # Keep the real callback branch and require recovery to invalidate
        # ownership before each reset, abort or teardown primitive.
        for entry, action in (
                ("ufshcd_device_reset", "ufshcd_vops_device_reset("),
                ("ufshcd_schedule_eh_work", "queue_work("),
                ("ufshcd_hba_stop", "ufshcd_disable_irq("),
                ("ufshcd_eh_device_reset_handler", "ufshcd_issue_tm_cmd("),
                ("ufshcd_eh_host_reset_handler", "ufshcd_link_recovery("),
                ("ufshcd_abort", "ufshcd_hold("),
                ("ufshcd_sdev_destroy", "hba->ufs_device_wlun = NULL"),
                ("ufshcd_wl_shutdown", "down(&hba->host_sem)"),
                ("ufshcd_remove", "ufs_rpmb_remove(")):
            signature = re.search(rf"\b{entry}\([^;{{}}]*\)\n{{", core)[0]
            body = function(core, signature)
            assert body.index("shiba_ready_revoke(hba);") < body.index(action), entry
        dispatch = ufs_queue.between(core, "static enum scsi_qc_status ufshcd_queuecommand(",
                                    "ufshcd_send_command(hba, cmd, hwq);")
        issue = dispatch[dispatch.rindex("#if IS_ENABLED(CONFIG_SHIBA_UFS_READY_TEST)"):]
        assert "shiba-ufs-length: issue" in issue and dispatch.index(issue) > dispatch.index("ufshcd_map_sg(")
        (tmp / "ready-issue.h").write_text(issue)
        completion = ufs_queue.between(core, "cmd->result = ufshcd_transfer_rsp_status(",
                                       "ufshcd_release_scsi_cmd(")
        (tmp / "ready-completion.h").write_text(completion[completion.index("#if"):])
        (tmp / "ready-marker.h").write_text(
            marker(kernel)
            + function(core, "static void shiba_ready_init_response(")
            + function(core, "static void shiba_ready_log_marker("))
        (tmp / "ready-ops.h").write_text(
            function(core, "static int shiba_ready_execute(")
            + function(core, "static noinline void shiba_ufs_ready_test("))
        blk = (kernel / "include/linux/blkdev.h").read_text()
        (tmp / "geometry.h").write_text(
            function(blk, "static inline unsigned int\nblk_lim_dma_alignment_and_pad(")
            + function(blk, "static inline bool blk_rq_aligned(")
            + function(core, "static noinline void shiba_ufs_geometry_test("))
        exe = tmp / "ready"
        subprocess.run([
            "cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
            "-O2", "-pthread", "-fsanitize=undefined", "-fno-sanitize-recover=all", "-I", tmp,
            Path(__file__).with_name("ufs-ready.c"), "-o", exe,
        ], check=True)
        count, statuses = map(int, subprocess.check_output([exe], timeout=5).split())
        assert count >= 26 and statuses == 128
        test_geometry(exe)
        test_lengths(exe)
        for mode in range(5, 10):
            log = subprocess.check_output([exe, "1", str(mode)], timeout=5)
            assert length_outcome(log).startswith("declared 52/32 bytes, ")
            if mode == 5:
                assert marker_outcome(log) == "64/32 changed bytes, 12 beyond the first declared size"
                test_markers(log)
            else:
                assert marker_outcome(log) == "inconclusive"
        expected = {0: "ready twice without startup attention",
                    1: "startup attention followed by ready",
                    2: "startup attention followed by ready"}
        for case in range(count):
            log = subprocess.check_output([exe, str(case)], timeout=5)
            assert log.count(b"shiba-ufs-ready: closed\n") == 1
            assert outcome(log) == expected.get(case, "inconclusive"), case
            assert upiu_outcome(log) == expected.get(case, "inconclusive"), case
            if case not in (1, 2):
                assert length_outcome(log) == "inconclusive"
            if case == 2:
                assert length_outcome(log) == (
                    "declared 42/32 bytes, UTRD 128 x 4 bytes unchanged, CQE absent")
            if case in expected:
                test_upiu(log)
            if case == 1:
                assert b"code=1 status=2 flags=0 resid=0 segment=20 sense=18" in log
                assert upiu_outcome(log.replace(b"code=1", b"code=0")) == expected[case]
                shorter = log.replace(b"segment=20 sense=18", b"segment=16 sense=14")
                assert upiu_outcome(shorter) == "inconclusive"
                assert marker_outcome(log) == "52/32 changed bytes, both match declared sizes"
                test_markers(log)
        print(f"Shiba readiness passed {count} cases and 100 concurrent claim/reset trials")
        print("Shiba descriptor comparisons passed five legacy and multiqueue controls")
        print(f"Shiba UFS passed {statuses} raw and translated status checks on zumapro and gs101")


if __name__ == "__main__":
    checks = {"--check-geometry": geometry_outcome, "--check-log": outcome, "--check-upiu": upiu_outcome,
              "--check-lengths": length_outcome, "--check-markers": marker_outcome}
    if len(sys.argv) == 2 and sys.argv[1] in checks:
        result = checks[sys.argv[1]](sys.stdin.buffer.read())
        print(result)
        sys.exit(int(result in ("inconclusive", "unsupported cached geometry")))
    if len(sys.argv) != 2:
        sys.exit("usage: ufs_ready.py linux-shiba-tree | " + " | ".join(checks))
    test_outcome()
    main(Path(sys.argv[1]))
