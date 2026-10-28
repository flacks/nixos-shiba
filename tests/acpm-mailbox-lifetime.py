#!/usr/bin/env python3
"""Replay actual ACPM + Exynos provider + mailbox core with modeled hardware.

OF lookup/module ownership and firmware response are boundaries; queueing,
submission, ACK, free, bind and ACPM TX serialization are the actual C.
"""
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from contextlib import nullcontext

root = Path(sys.argv[1])
acpm = (root / 'drivers/firmware/samsung/exynos-acpm.c').read_text()
provider = (root / 'drivers/mailbox/exynos-mailbox.c').read_text()
core = (root / 'drivers/mailbox/mailbox.c').read_text()
header = (root / 'include/linux/mailbox/exynos-message.h').read_text()
controller_header = (root / 'include/linux/mailbox_controller.h').read_text()


def function(source, name):
    match = re.search(r'^(?:static )?(?:int|void|bool|unsigned int)\s+' + name + r'\([^;]*?\)\n\{', source, re.M)
    if not match:
        raise SystemExit(f'missing actual function: {name}')
    end = source.index('{', match.start()) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[match.start():end]


def struct(source, name):
    return re.search(r'^struct ' + name + r' \{.*?^\};', source, re.M | re.S).group()


body = Path(__file__).with_suffix('.c').read_text()
body = body.replace('/* ACTUAL CORE CONSTANTS */', '\n'.join(re.findall(
    r'^#define MBOX_(?:NO_MSG|TX_QUEUE_LEN|TXDONE_BY_\w+)\s+[^\n]+', controller_header, re.M)))
body = body.replace('/* ACTUAL MESSAGE */', struct(header, 'exynos_mbox_msg') +
                    ('\n#define HAS_RESULT 1' if 'int result;' in header else ''))
body = body.replace('/* ACTUAL ACPM STRUCTS */', '\n'.join(
    struct(acpm, n) for n in ['acpm_queue', 'acpm_rx_data', 'acpm_chan', 'acpm_info']))
body = body.replace('/* ACTUAL PROVIDER */', '\n'.join(
    struct(provider, n) for n in ['exynos_mbox_driver_data', 'exynos_mbox']) + '\n' +
    '\n'.join(function(provider, n) for n in ['exynos_mbox_polling_ready',
        'exynos_mbox_rx_retire', 'exynos_mbox_send_data']
        if re.search(r'\b' + n + r'\(', provider)))
body = body.replace('/* ACTUAL CORE */', '\n'.join(function(core, n) for n in [
    'add_to_rbuf', 'msg_submit', 'tx_tick', 'mbox_client_txdone',
    'mbox_chan_tx_slots_available', 'mbox_send_message', 'mbox_clean_and_put_channel',
    '__mbox_bind_client', 'mbox_bind_client', 'mbox_free_channel']))
helpers = ['acpm_rx_fail_locked', 'acpm_publish_index', 'acpm_enqueue_bounded', 'acpm_close_mbox', 'acpm_request_mbox', 'acpm_send_doorbell']
body = body.replace('/* ACTUAL ACPM */', '\n'.join(
    function(acpm, n) for n in helpers if re.search(r'\b' + n + r'\(', acpm)) + '\n' +
    '\n'.join(function(acpm, n) for n in [
        'acpm_wait_for_queue_slots', 'acpm_do_xfer', 'acpm_free_mbox_chans']))
out = Path(sys.argv[sys.argv.index('--output-dir') + 1]) if '--output-dir' in sys.argv else None
if out:
    out.mkdir(parents=True, exist_ok=False)
with nullcontext(str(out)) if out else tempfile.TemporaryDirectory(prefix='acpm-core-') as tmp:
    c = Path(tmp) / 'actual.c'
    binary = Path(tmp) / 'actual'
    c.write_text(body)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-unused-function', '-Wno-sign-compare',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all', '-pthread',
                    str(c), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True, timeout=15)
