#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the pinned AOSP Trusty early storage control flow with no devices."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import rpmb_reader
import simulator
import ufs_queue

REV = "b7230939b7263c4908bacef9b43a98eed4e1424f"
MODEL = Path(__file__).resolve().parents[2] / "tools" / "shiba-storage-model.c"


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


def proxy_test(tmp, inputs, kernel):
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
    observer = Path(__file__).with_name("stock-observer.c").read_text()
    (tmp / "proxy-report.h").write_text(section(observer, "static void report_opens("))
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
    (tmp / "observer-ops.h").write_text(functions(
        observer, "static void report(", "static void ufs_complete(", "static void observe(",
        "static void start(", "static void done(",
        "static void rejected(", "static void timed_out(",
    ))
    if kernel:
        run(tmp, "ufs.c", "-DSHIBA_QUEUE_TEST", ufs_queue.prepare(tmp, kernel))
    else:
        run(tmp, "ufs.c")


def run(tmp, filename, *options, link=(), capture=False):
    subprocess.run([
        "cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2",
        "-Wno-unused-parameter", "-fsanitize=undefined", "-fno-sanitize-recover=all",
        *options, "-I", tmp, Path(__file__).with_name(filename), *link, "-o", tmp / "test",
    ], check=True)
    result = subprocess.run([tmp / "test"], cwd=tmp, timeout=5, text=True,
                            stdout=subprocess.PIPE if capture else None,
                            stderr=subprocess.STDOUT if capture else None)
    if result.returncode and capture:
        print(result.stdout, file=sys.stderr)
    result.check_returncode()
    return result.stdout


def transactions(tmp, inputs, host):
    """Compile unmodified AOSP filesystem sources against their pinned host headers."""
    def export(repo, revision, name, *paths):
        dest = tmp / name
        dest.mkdir()
        archive = tmp / "sources.tar"
        subprocess.run(["git", "--no-replace-objects", "-C", repo, "archive",
                        "-o", archive, revision, *paths], check=True)
        subprocess.run(["tar", "-xf", archive, "-C", dest], check=True)
        return dest

    ta = export(inputs / "ta", REV, "ta")
    (tmp / "write-result.h").write_text(
        section(source(inputs, "block_device_tipc.c"), "static inline enum block_write_error translate_write_error(")
    )
    common = export(host / "common", "88d7c8506ad3ef8fc8d80f82fd6259916728e67e",
                    "common", "include/shared")
    kernel = export(host / "trusty", "a73ac68f8e38ad281a3dac5361c9360b0c89cf52",
                    "trusty", "include/shared", "include/uapi", "lib/libc-ext/include")
    lib = export(host / "lib", "c5cb02566cde974ce617a6e4f9ca815901e333ea",
                 "lib", "lib/system_state/include", "interface/system_state/include")
    interface = tmp / "interface/storage"
    interface.mkdir(parents=True)
    (interface / "storage.h").symlink_to(tmp / "storage.h")
    includes = [ta, ta / "lib_internal/include", tmp, common / "include/shared",
                kernel / "include/shared", kernel / "include/uapi", kernel / "lib/libc-ext/include",
                lib / "lib/system_state/include", lib / "interface/system_state/include"]
    flags = ["-DBUILD_STORAGE_TEST=1", "-DTRUSTY_SHIPPING_API_LEVEL=202504",
             "-DTRUSTY_API_LEVEL=202604", *(f"-I{path}" for path in includes)]
    link = []
    if "OPENSSL_INCLUDE_DIR" in os.environ:
        flags.append("-I" + os.environ["OPENSSL_INCLUDE_DIR"])
    if "OPENSSL_LIB_DIR" in os.environ:
        link.append("-L" + os.environ["OPENSSL_LIB_DIR"])
    run(tmp, "rpmb-auth.c", *flags, "-Wno-deprecated-declarations",
        link=[*link, "-lcrypto"])
    units = ("block_allocator block_cache block_mac block_map block_set block_tree "
             "checkpoint crypt file super transaction client").split()
    subprocess.run([
        "cc", "-std=gnu11", "-O1", "-fsanitize=undefined", "-fno-sanitize-recover=all",
        "-Wno-deprecated-declarations", "-Wno-attributes", *flags, "-c",
        *(ta / f"{unit}.c" for unit in units),
    ], cwd=tmp, check=True)
    here = Path(__file__).parent
    log = run(tmp, "transactions.c", *flags, "-Wno-attributes", here / "readonly.c", MODEL,
              here / "readonly-test.c", *(tmp / f"{unit}.o" for unit in units),
              link=[*link, "-lcrypto", "-lm"], capture=True)
    # The reserve guard and a refused flush both return STORAGE_ERR_TRANSACT.
    # Only the small disk control should trigger the former.
    small, marker, rest = log.partition("Trusty read-only small disk")
    guard = "transaction would leave fs too full"
    if not marker or small.count(guard) != 1 or guard in rest:
        sys.exit(f"unexpected free-space check in transaction tests\n{log}")
    for line in log.splitlines():
        if line.startswith("Trusty read-only "):
            print(line)


def wire_headers(tmp, inputs):
    protocol = source(inputs, "rpmb_protocol.h")
    (tmp / "frames.h").write_text(
        section(source(inputs, "rpmb.h"), "struct rpmb_key {", "\n};")
        + section(source(inputs, "rpmb.c"), "#define MAX_PACKET_COUNT ", "\n")
        + section(protocol, "struct rpmb_nonce {",
                  "    RPMB_RES_WRITE_COUNTER_EXPIRED = 0x0080,\n};")
        + functions(protocol, "static inline struct rpmb_u16 rpmb_u16(",
                    "static inline uint16_t rpmb_get_u16(",
                    "static inline uint32_t rpmb_get_u32(")
    )
    (tmp / "rpmb-auth.h").write_text(
        functions(source(inputs, "rpmb.c"), "static int rpmb_check_response(")
    )
    key_derive = section(source(inputs, "rpmb_key.c"), "static int rpmb_key_derive(")
    assert key_derive.index("rpmb_read_no_mac(") < key_derive.index("hwkey_derive_rpmb_key(")
    assert key_derive.index("hwkey_derive_rpmb_key(") < key_derive.index("rpmb_verify(")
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
                  "#define FS_INIT_FLAGS_ALLOW_TAMPERING (1U << 3)")
    )
    (tmp / "declarations.h").write_text(declarations)
    initialization = [
        "static int rpmb_check(", "static uint32_t rpmb_search_size(",
        "static int set_storage_size(", "static bool block_device_tipc_has_ns(",
        "static int init_rpmb_fs(", "static void destroy_rpmb_fs(",
        "static int block_device_ns_open_file(", "static int block_device_ns_open_file_with_alternate(",
        "static int init_ns_fs(", "static void destroy_ns_fs(",
    ]
    dispatch = [
        "static void block_device_ns_disconnect(", "static int init_ns_backed_filesystems(",
        "static uint16_t rpmb_span_end(", "static void calculate_rpmb_spans(",
        "int block_device_tipc_init(", "void block_device_tipc_destroy(",
        "struct fs* block_device_tipc_get_fs(",
    ]
    (tmp / "reference.h").write_text(
        functions(block, *initialization)
        + "#if HAS_FS_TDP\n" + section(block, "static int init_tdp_fs(")
        + section(block, "static void destroy_tdp_fs(") + "#endif\n"
        + "#if HAS_FS_NSP\n" + section(block, "static int init_nsp_fs(")
        + section(block, "static void destroy_nsp_fs(") + "#endif\n"
        + functions(block, *dispatch)
        + section(ports, "static int client_port_context_init(")
        + section(ports, "static void client_port_context_destroy(")
        + section(ports, "int storage_tipc_service_init(")
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, metavar="aosp-storage-sources")
    parser.add_argument("--models", type=Path, metavar="new-directory")
    parser.add_argument("--kernel", type=Path, metavar="linux-shiba-tree")
    args = parser.parse_args()
    models, inputs = args.models, args.inputs
    if models:
        models.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        proxy_test(tmp, inputs, args.kernel)
        wire_headers(tmp, inputs)
        mount_header(tmp, inputs)
        headers(tmp, inputs)
        here = Path(__file__).parent
        exe = simulator.executable(tmp)
        reader = rpmb_reader.build(tmp, args.kernel) if args.kernel else []
        if args.kernel:
            run(tmp, "open-probe.c", "-I", tmp / "reader", "-I", args.kernel / "drivers/trusty")
            run(tmp, "command-probe.c", "-I", tmp / "reader", "-I", args.kernel / "drivers/trusty")
        if models:
            shutil.copy(exe, models / "shiba-storage-proxy-test")
            shutil.copy(here / "simulator.py", models)
        # Retain the five original layouts as controls. The Pixel also tried
        # alternate/0 before /data. Use that configuration for both TA tests.
        layouts = [(0, 0, 0, 0), (1, 0, 0, 0), (1, 1, 0, 0), (1, 0, 1, 0),
                   (1, 1, 1, 0), (1, 0, 1, 1), (1, 1, 1, 1)]
        for dedicated, early, nsp, alternate in layouts:
            queue = []
            link = []
            direct = args.kernel and alternate and os.environ.get("SHIBA_TRUSTY_STORAGE_HOST")
            if args.kernel and alternate:
                queue = ["-DSHIBA_QUEUE_TEST", "-DSHIBA_QUEUE_CLIENT", "-pthread",
                         here / "ufs-queue.c", here / "ufs.c", *reader]
            if direct:
                queue.extend(["-DSHIBA_ADAPTER_AUTH", here / "rpmb-auth.c"])
                if "OPENSSL_INCLUDE_DIR" in os.environ:
                    queue.append("-I" + os.environ["OPENSSL_INCLUDE_DIR"])
                if "OPENSSL_LIB_DIR" in os.environ:
                    link.append("-L" + os.environ["OPENSSL_LIB_DIR"])
                link.append("-lcrypto")
            run(tmp, "startup.c", here / "readonly.c", MODEL, here / "readonly-test.c", here / "mount.c",
                *queue,
                f"-DHAS_FS_TDP={dedicated}", f"-DUSE_EARLY_TDP={early}", f"-DHAS_FS_NSP={nsp}",
                f"-DSTORAGE_NS_ALTERNATE_SUPERBLOCK_ALLOWED={alternate}", link=link)
            if alternate:
                if direct:
                    for scenario in ("first-read", "first-underflow"):
                        subprocess.run([tmp / "test", "--ufs-adapter", scenario], timeout=10, check=True)
                    print("Shiba kernel bridge passed first single read, malformed messages, write refusal and first underflow")
                    sizes = ("one", "three")
                    for scenario in (*sizes, "io-only", *simulator.FAULTS):
                        status = subprocess.check_output([tmp / "test", "--ufs-adapter", scenario],
                                                         timeout=5)
                        expected = b"TP\n" if not early and scenario in sizes else b"unavailable\n"
                        assert status == expected
                    print(f"Shiba UFS direct early TDP={early} passed 65536 and 32768 blocks and four underflows")
                simulator.check_startup(exe, tmp / "test", early)
                if queue:
                    status = subprocess.check_output([tmp / "test", "queue"], timeout=5)
                    assert status == b"unavailable\n"
                    print(f"Shiba UFS early TDP={early} denial stopped discovery at the first OUT")
                if models:
                    shutil.copy(tmp / "test", models / ("early" if early else "deferred"))
        if host := os.environ.get("SHIBA_TRUSTY_STORAGE_HOST"):
            transactions(tmp, inputs, Path(host))
