# SPDX-License-Identifier: GPL-2.0-only
"""Add four read-only checkpoints to a private, pinned kernel/reboot.c."""
from hashlib import sha256
import sys


def instrument(code):
    for anchor, replacement in (
        ("void kernel_restart_prepare(char *cmd)\n{",
         '#include "shutdown-observer.h"\n\n'
         'void kernel_restart_prepare(char *cmd)\n{\n\tshiba_off_sample(cmd, "enter");'),
        ("\tblocking_notifier_call_chain(&reboot_notifier_list, SYS_RESTART, cmd);",
         '\tblocking_notifier_call_chain(&reboot_notifier_list, SYS_RESTART, cmd);\n'
         '\tshiba_off_sample(cmd, "notifiers");'),
        ("\tkernel_restart_prepare(cmd);\n\tdo_kernel_restart_prepare();",
         '\tkernel_restart_prepare(cmd);\n\tshiba_off_sample(cmd, "devices");\n'
         '\tdo_kernel_restart_prepare();'),
        ("\tsyscore_shutdown();\n\tif (!cmd)",
         '\tsyscore_shutdown();\n\tshiba_off_sample(cmd, "syscore");\n\tif (!cmd)'),
    ):
        if code.count(anchor) != 1:
            raise ValueError("Unexpected restart context")
        code = code.replace(anchor, replacement)
    return code


if __name__ == "__main__":
    source = sys.stdin.buffer.read()
    if sha256(source).hexdigest() != "609126e518a8c17a69492899fe9bdbe5e59522cb5dd18c673c78119c20d27c55":
        raise SystemExit("Expected kernel/reboot.c from Android common 514632557abd")
    sys.stdout.write(instrument(source.decode()))
