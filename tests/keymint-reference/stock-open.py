#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Generate the temporary Shiba reference kernel's fs/open.c on stdout."""
import hashlib
import sys


def overlay(source):
    if hashlib.sha256(source).hexdigest() != "dce053c94a479dfc1f485f76e56f97bbd06e0c0a4287c1efa34efc365e94d876":
        raise ValueError("expected unmodified ACK 514632557abd fs/open.c")
    text = source.decode()
    begin = text.index("static long do_sys_openat2(")
    end = text.index("\n}", begin)
    body = text[begin:end]
    call = "struct file *f = do_filp_open(dfd, tmp, &op);"
    if body.count(call) != 1 or body.count("fsnotify_open(f);") != 1:
        raise ValueError("unexpected open path")
    body = body.replace(call, "enum shiba_backing id = shiba_proxy_start(tmp->name, op.open_flag);\n\t\t" + call)
    body = body.replace("\n\t\tif (IS_ERR(f)) {",
                        "\n\t\tif (id)\n\t\t\tshiba_proxy_end(id, PTR_ERR_OR_ZERO(f));\n\t\tif (IS_ERR(f)) {")
    if body.count("shiba_proxy_end(") != 1:
        raise ValueError("missing open result")
    return text[:begin] + "#include <linux/shiba-proxy-open.h>\n\n" + body + text[end:]


if __name__ == "__main__":
    sys.stdout.write(overlay(sys.stdin.buffer.read()))
