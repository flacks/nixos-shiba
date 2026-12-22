#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compile the diagnostic driver's service and packet checks against a fake channel."""
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).parent / "keymint-reference"))
import rpmb_reader

source = (Path(sys.argv[1]) / "drivers/trusty/trusty-ipc.c").read_text()


def extract(start, end):
    offset = source.index(start)
    return source[offset:source.index(end, offset)]


assert "capable(CAP_SYS_ADMIN)" in extract("static int tipc_open(", "static int dn_connect_ioctl(")
assert "TIPC_IOC_SEND_MSG" not in source and "TIPC_IOC32_SEND_MSG" not in source
with tempfile.TemporaryDirectory() as tmp:
    header = Path(tmp) / "driver.h"
    header.write_text(extract("static int dn_connect_ioctl(", "static long tipc_ioctl(")
                      + extract("static ssize_t tipc_write_iter(", "static __poll_t tipc_poll("))
    exe = Path(tmp) / "keymint"
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all", "-I", tmp,
                    Path(__file__).with_suffix(".c"), "-o", exe], check=True)
    subprocess.run([exe], timeout=10, check=True)
    # Exercise the separate AES test filter with messages from the actual
    # diagnostic client. Keep the hardware-info profile tests above unchanged.
    storage = (Path(sys.argv[1]) / "drivers/trusty/shiba-storage-first.h").read_text()
    begin = storage.index("bool shiba_storage_generate_claim(")
    (Path(tmp) / "claim.h").write_text(storage[begin:storage.index("\n}", begin) + 2])
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all",
                    "-DFILTER_TEST", "-I", tmp, "-I", Path(sys.argv[1]) / "drivers/trusty",
                    Path(__file__).with_name("shiba-keymint-test.c"), "-o", exe], check=True)
    subprocess.run([exe], cwd=tmp, timeout=12, check=True)
    trusty = Path(sys.argv[1]) / "drivers/trusty"
    # The probe uses a private kernel channel. No storage request, response
    # or caller-supplied port name crosses the character device.
    probe = (trusty / "shiba-storage-probe.h").read_text()
    assert 'tipc_chan_connect(chan, "com.android.trusty.storage.proxy")' in probe
    assert 'DEVICE_ATTR_ADMIN_RW(storage_probe)' in probe
    assert not any(word in probe for word in ("tipc_chan_queue_msg", "scsi_", "filp_open", "pr_info"))
    boundary = probe.index("static DEFINE_MUTEX(storage_lock)")
    rpmb_reader.storage_headers(Path(tmp), Path(sys.argv[1]))
    (Path(tmp) / "storage-kind.h").write_text(probe[probe.index("static const char *shiba_storage_kind"):boundary])
    (Path(tmp) / "probe.h").write_text(probe[boundary:probe.index("static DEVICE_ATTR_ADMIN_RW")])
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2", "-Wno-unused-parameter",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all", "-I", tmp, "-I", trusty,
                    Path(__file__).with_name("handheld-storage-probe.c"), "-o", exe], check=True)
    subprocess.run([exe], timeout=10, check=True)
    reader = (trusty / "shiba-keymint-log.c").read_text()
    assert "DEVICE_ATTR(keymint_counts, 0400" in reader and "capable(CAP_SYS_ADMIN)" in reader
    assert "misc_register" not in reader and "tipc_chan_connect" not in reader
    (Path(tmp) / "sample.h").write_text(
        reader[reader.index("#define SHIBA_LOG_BYTES"):reader.index("struct shiba_log {")])
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all", "-I", tmp, "-I", trusty,
                    Path(__file__).with_name("handheld-keymint-log.c"), "-o", exe], check=True)
    subprocess.run([exe], timeout=10, check=True)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all",
                    "-DCONFIG_SHIBA_STORAGE_GENERATE_TEST=1", "-I", tmp,
                    "-I", Path(sys.argv[1]) / "drivers/trusty",
                    Path(__file__).with_suffix(".c"), "-o", exe], check=True)
    subprocess.run([exe], timeout=10, check=True)

    # The tracking tag lives in Linux descriptor metadata. Use the actual
    # callbacks so a returned TX buffer cannot masquerade as a received reply.
    assert "DEVICE_ATTR(keymint_ipc_counts, 0400" in source
    assert "DEVICE_ATTR(keymint_rx_ring, 0400" in source
    assert source.count("vds_queue_txbuf(") == 4
    for fn, kind in (("queue_msg", "DATA"), ("connect", "CONNECT"), ("shutdown", "DISCONNECT")):
        body = extract(f"int tipc_chan_{fn}(", f"EXPORT_SYMBOL(tipc_chan_{fn})")
        assert body.index(f", TIPC_TX_{kind});") < body.index("vds_queue_txbuf(")
    ipc = (trusty.parents[1] / "include/linux/trusty/trusty_ipc.h").read_text()
    start = ipc.index("enum {", ipc.index("struct tipc_msg_buf {"))
    (Path(tmp) / "tx-kind.h").write_text(ipc[start:ipc.index("#endif", start)])
    (Path(tmp) / "counts.h").write_text(extract("struct tipc_counts {", "#else"))
    (Path(tmp) / "ipc.h").write_text(
        extract("static ssize_t keymint_ipc_counts_show(", "static DEVICE_ATTR(keymint_ipc_counts")
        + extract("static ssize_t keymint_rx_ring_show(", "static DEVICE_ATTR(keymint_rx_ring")
        + extract("static int vds_queue_txbuf(", "static int vds_add_channel(")
        + extract("static void _rxvq_cb(", "static int tipc_virtio_probe("))
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2",
                    "-Wno-unused-parameter", "-fsanitize=undefined", "-fno-sanitize-recover=all",
                    "-I", tmp,
                    Path(__file__).with_name("handheld-keymint-ipc.c"), "-o", exe], check=True)
    subprocess.run([exe], timeout=10, check=True)
