#!/usr/bin/env python3
"""Run actual ACPM request/wait/RX functions with modeled MMIO/mailbox."""
from contextlib import nullcontext
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
source = (root / 'drivers/firmware/samsung/exynos-acpm.c').read_text()


def function(name):
    match = re.search(r'^(?:static )?(?:int|void)\s+' + name + r'\([^;]*?\)\n\{', source, re.M)
    if not match:
        raise SystemExit(f'missing actual function: {name}')
    end = source.index('{', match.start()) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[match.start():end]


body = Path(__file__).with_suffix('.c').read_text()
if '--cases' in sys.argv:
    cases = Path(sys.argv[sys.argv.index('--cases') + 1]).read_text()
    body = body.split('int main(void)')[0] + cases
limits = re.search(r'^struct acpm_rx_limits \{.*?^\};', source, re.M | re.S)
body = body.replace('/* ACTUAL RX LIMITS */', limits.group() if limits else
    'struct acpm_rx_limits { u32 max_qlen, max_message_words, max_batch_messages, max_batch_words; };')
rx_guard = re.search(r'^DEFINE_LOCK_GUARD_1\(acpm_rx,.*?^\);', source, re.M | re.S)
body = body.replace('/* ACTUAL RX GUARD */', '\n'.join(function(n) for n in ['acpm_rx_lock', 'acpm_rx_unlock']) + '\n' + rx_guard.group() + ('\n' + function('acpm_rx_fail_locked') if 'static int acpm_rx_fail_locked(' in source else '') if rx_guard else '')
if 'int rx_error;' in source:
    body = '#define HAS_RX_RETIREMENT 1\n' + body
helpers = ['acpm_publish_index', 'acpm_get_saved_rx', 'acpm_capture_rx']
body = body.replace('/* ACTUAL acpm_get_rx */', '\n'.join(
    function(n) for n in helpers if re.search(r'\b' + n + r'\(', source)) + '\n' + function('acpm_get_rx'))
for name in ['acpm_wait_for_queue_slots', 'acpm_do_xfer']:
    actual = function(name)
    if name == 'acpm_do_xfer' and 'static int acpm_enqueue_bounded(' in source:
        actual = function('acpm_enqueue_bounded') + '\n' + actual
    body = body.replace(f'/* ACTUAL {name} */', actual)
if '--real-prepare' in sys.argv:
    a = body.index('static int acpm_prepare_xfer_locked(')
    b = body.index('static int mbox_send_message(', a)
    body = body[:a] + (function('acpm_prepare_xfer_locked') + '\n' if 'static int acpm_prepare_xfer_locked(' in source else '') + function('acpm_prepare_xfer') + '\n\n' + body[b:]
if '--real-response' in sys.argv:
    a = body.index('static int acpm_wait_for_message_response(')
    b = body.index('\n}', a) + 2
    body = body[:a] + function('acpm_wait_for_message_response') + body[b:]
body = body.replace('/* ACTUAL POLLING */', ('\n'.join(function(n) for n in ['acpm_complete_rx_locked', 'acpm_dequeue_bounded']) + '\n' if 'static int acpm_dequeue_bounded(' in source else '') + function('acpm_dequeue_by_polling'))
body = body.replace('/* ACTUAL MESSAGE */', re.search(
    r'^struct exynos_mbox_msg \{.*?^\};',
    (root / 'include/linux/mailbox/exynos-message.h').read_text(), re.M | re.S).group())
body = body.replace('/* ACTUAL TRANSPORT HELPERS */', '\n'.join(function(n)
    for n in ['acpm_close_mbox', 'acpm_request_mbox', 'acpm_send_doorbell']))
output = Path(sys.argv[sys.argv.index('--output-dir') + 1]) if '--output-dir' in sys.argv else None
if output:
    output.mkdir(parents=True, exist_ok=False)
with nullcontext(str(output)) if output else tempfile.TemporaryDirectory(prefix='acpm-bounds-') as tmp:
    c = Path(tmp) / 'actual.c'
    binary = Path(tmp) / 'actual'
    c.write_text(body)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-unused-function',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all', '-pthread',
                    str(c), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True, timeout=20)
