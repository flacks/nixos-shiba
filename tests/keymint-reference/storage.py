#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the pinned AOSP Trusty early storage control flow with no devices."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

REV = "b7230939b7263c4908bacef9b43a98eed4e1424f"


def source(inputs, name):
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-C", inputs / "ta", "show", f"{REV}:{name}"],
        text=True,
    )


def section(text, start, end="\n}"):
    pos = text.index(start)
    return text[pos:text.index(end, pos) + len(end)] + "\n"


def functions(text, *signatures):
    return "".join(section(text, sig) for sig in signatures)


def proxy_test(tmp, inputs):
    # Only compile public sources matching the documented AOSP snapshots.
    def verified(name, expected):
        data = (inputs / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            sys.exit(f"unexpected AOSP source digest for {name}")
        return data

    proxy = verified(
        "storage.c", "ed6fc9515bd9eb4229fc688be41859cd3bfa1f418ffa3d3da96728861ef2a2dd"
    ).decode()
    (tmp / "storage.h").write_bytes(
        verified("storage.h", "4ee66aa7ea280344154f40dcdc97ddd8edc5fc84a61e6653f14db782f8fb11cc")
    )
    (tmp / "proxy-ops.h").write_text(
        section(proxy, "static uint64_t max_file_size =", ";")
        + functions(
            proxy, "static enum storage_err translate_errno(", "static ssize_t read_with_retry(",
            "int storage_file_open(", "int storage_file_read(", "int storage_file_get_max_size(",
        )
    )
    (tmp / "ns-ops.h").write_text(functions(
        source(inputs, "tipc_ns.c"),
        "static inline int translate_error(", "static inline int check_response(",
        "int ns_open_file(", "int ns_get_max_size(", "int ns_read_pos(",
    ))
    run(tmp, "proxy.c")

    ufs = verified(
        "rpmb.c", "fe8050f6ae2eac92a0194cae018a3c07093d33256cc6527a7db61f2ab04f2dc2"
    ).decode()
    (tmp / "ufs-ops.h").write_text(
        section(ufs, "#define UFS_RPMB_WRITE_RETRY_COUNT ", "#define UFS_RPMB_READ_RETRY_COUNT 3")
        + "#define __packed __attribute__((packed))\n"
        + section(ufs, "struct sec_proto_cdb {", "} __packed;")
        + section(ufs, "enum scsi_result {", "\n};")
        + functions(ufs, "static enum scsi_result check_scsi_sense(",
                    "static enum scsi_result check_sg_io_hdr(")
        + section(ufs, "static int send_ufs_rpmb_req(")
    )
    observer = Path(__file__).with_name("stock-observer.c").read_text()
    (tmp / "observer-ops.h").write_text(functions(
        observer, "static void report(", "static void observe(", "static void start(", "static void done(",
        "static void rejected(", "static void timed_out(",
    ))
    run(tmp, "ufs.c")


def run(tmp, filename, *options):
    subprocess.run([
        "cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2",
        "-Wno-unused-parameter", "-fsanitize=undefined", "-fno-sanitize-recover=all",
        *options, "-I", tmp, Path(__file__).with_name(filename), "-o", tmp / "test",
    ], check=True)
    subprocess.run([tmp / "test"], cwd=tmp, check=True, timeout=5)


def wire_headers(tmp, inputs):
    protocol = source(inputs, "rpmb_protocol.h")
    (tmp / "frames.h").write_text(
        section(source(inputs, "rpmb.h"), "struct rpmb_key {", "\n};")
        + section(source(inputs, "rpmb.c"), "#define MAX_PACKET_COUNT ", "\n")
        + section(protocol, "struct rpmb_nonce {", "    RPMB_RESP_DATA_READ = 0x0400,\n};")
        + functions(protocol, "static inline struct rpmb_u16 rpmb_u16(",
                    "static inline uint16_t rpmb_get_u16(")
    )
    (tmp / "wire-client.h").write_text(functions(
        source(inputs, "tipc_ns.c"), "static inline int translate_error(",
        "static inline int check_response(", "int rpmb_send(", "int ns_open_file(",
    ))


def mount_header(tmp, inputs):
    # Begin after superblock selection. Only test the decision to stage a write.
    mount = source(inputs, "super.c")
    (tmp / "mount-ops.h").write_text(
        section(source(inputs, "fs.h"), "typedef uint32_t fs_init_flags32_t;",
                "#define FS_INIT_FLAGS_AUTO_CHECKPOINT (1U << 5)")
        + section(mount, "#define SUPER_BLOCK_FLAGS_VERSION_MASK ",
                  "    (SUPER_BLOCK_REQUIRED_FLAGS_MAIN_REPAIRED)")
        + section(mount, "static int fs_init_from_super(")
    )


def headers(tmp, inputs):
    block = source(inputs, "block_device_tipc.c")
    ports = source(inputs, "tipc_service.c")
    # Use the reference branch decisions verbatim. Leave all transport,
    # cryptography, filesystem contents and block operations out of the build.
    declarations = (
        section(block, "const char file_system_id_td[]", 'const char nsp_filename[] = "persist/nsp";')
        + section(block, "struct rpmb_span {", "uint16_t rpmb_start;\n};")
        + section(block, "enum ns_init_result {", "\n};")
        + section(source(inputs, "fs.h"), "#define FS_INIT_FLAGS_NONE ",
                  "#define FS_INIT_FLAGS_ALTERNATE_DATA (1U << 2)")
    )
    (tmp / "declarations.h").write_text(declarations)
    initialization = [
        "static int set_storage_size(", "static bool block_device_tipc_has_ns(",
        "static int init_rpmb_fs(", "static void destroy_rpmb_fs(",
        "static int block_device_ns_open_file(", "static int block_device_ns_open_file_with_alternate(",
        "static int init_ns_fs(", "static void destroy_ns_fs(",
    ]
    dispatch = [
        "static void block_device_ns_disconnect(", "static int init_ns_backed_filesystems(",
        "static uint16_t rpmb_span_end(", "static void calculate_rpmb_spans(",
        "int block_device_tipc_init(", "struct fs* block_device_tipc_get_fs(",
    ]
    (tmp / "reference.h").write_text(
        functions(block, *initialization)
        + "#if HAS_FS_TDP\n" + section(block, "static int init_tdp_fs(")
        + section(block, "static void destroy_tdp_fs(") + "#endif\n"
        + functions(block, *dispatch)
        + section(ports, "static int client_port_context_init(")
        + section(ports, "static void client_port_context_destroy(")
        + section(ports, "int storage_tipc_service_init(")
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(f"usage: {sys.argv[0]} aosp-storage-sources")
    inputs = Path(sys.argv[1])
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        proxy_test(tmp, inputs)
        wire_headers(tmp, inputs)
        mount_header(tmp, inputs)
        headers(tmp, inputs)
        here = Path(__file__).parent
        for dedicated, early in [(0, 0), (1, 0), (1, 1)]:
            run(tmp, "startup.c", here / "readonly.c", here / "readonly-test.c", here / "mount.c",
                f"-DHAS_FS_TDP={dedicated}", f"-DUSE_EARLY_TDP={early}")
