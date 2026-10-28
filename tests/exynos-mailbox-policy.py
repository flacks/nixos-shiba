#!/usr/bin/env python3
"""Execute actual Exynos mailbox probe/send/xlate C with modeled boundaries."""
from contextlib import nullcontext
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
source = (root / 'drivers/mailbox/exynos-mailbox.c').read_text()


def function(name):
    match = re.search(r'^(?:static )?(?:(?:int|void|bool|irqreturn_t)\s+|struct\s+\w+\s+\*)'
                      + re.escape(name) + r'\([^;]*?\)\n\{', source, re.M)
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
irq_header = (root / 'include/linux/interrupt.h').read_text()
body = body.replace('/* ACTUAL IRQ FLAGS */', '\n'.join(re.findall(
    r'^#define IRQF_(?:ONESHOT|NO_AUTOEN|NO_THREAD|PERCPU)\s+[^\n]+', irq_header, re.M)))
if '/* ACTUAL FORCED THREADING */' in body:
    provider = source
    source = (root / 'kernel/irq/manage.c').read_text()
    body = body.replace('/* ACTUAL FORCED THREADING */', function('irq_setup_forced_threading'))
    internal = (root / 'kernel/irq/internals.h').read_text()
    body = body.replace('/* ACTUAL THREAD FLAGS */', next(
        m.group() for m in re.finditer(r'^enum \{.*?^\};', internal, re.M | re.S)
        if 'IRQTF_FORCED_THREAD' in m.group()))
    source = provider
body = body.replace('/* RX POLICY PRESENT */', '#define HAS_RX_LIFECYCLE 1'
                    if 'u32 rx_mask;' in source else '')
body = body.replace('/* ACTUAL MESSAGE */', re.search(
    r'^struct exynos_mbox_msg \{.*?^\};',
    (root / 'include/linux/mailbox/exynos-message.h').read_text(), re.M | re.S).group())
header = (root / 'include/linux/mailbox/exynos-message.h').read_text()
rx_phase = re.search(r'^enum exynos_mbox_rx_phase \{.*?^\};', header, re.M | re.S)
rx_msg = re.search(r'^struct exynos_mbox_rx_msg \{.*?^\};', header, re.M | re.S)
body = body.replace('/* RX CLIENT RESULT PRESENT */', '#define HAS_RX_CLIENT_RESULT 1'
                    if rx_msg and 'int client_result;' in rx_msg.group() else '')
body = body.replace('/* ACTUAL RX MESSAGE */', '#define HAS_RX_EVENTS 1\n' + rx_phase.group() + '\n' + rx_msg.group()
                    if rx_phase and rx_msg else '')
core = (root / 'drivers/mailbox/mailbox.c').read_text()
controller_header = (root / 'include/linux/mailbox_controller.h').read_text()
body = body.replace('/* ACTUAL CORE CONSTANTS */', '\n'.join(re.findall(
    r'^#define MBOX_(?:NO_MSG|TX_QUEUE_LEN|TXDONE_BY_\w+)\s+[^\n]+', controller_header, re.M)))
provider_source = source
source = core
body = body.replace('/* ACTUAL CORE */', '\n'.join(function(n) for n in [
    'mbox_chan_received_data', 'mbox_clean_and_put_channel', '__mbox_bind_client',
    'mbox_free_channel']))
source = provider_source
constants = '\n'.join(re.findall(r'^#define EXYNOS[^\n]+', source, re.M))
structs = '\n'.join(re.search(r'^struct ' + n + r' \{.*?^\};', source, re.M | re.S).group()
                    for n in ['exynos_mbox_driver_data', 'exynos_mbox'])
profiles = '\n'.join(re.search(r'^static const struct exynos_mbox_driver_data ' + n +
                              r' = \{.*?^\};', source, re.M | re.S).group()
                     for n in ['exynos850_mbox_data', 'exynos_gs101_mbox_data'])
body = body.replace('/* ACTUAL DATA */', constants + '\n' + structs + '\n' + profiles)
body = body.replace('/* POLICY PRESENT */', '#define HAS_POLLING_POLICY 1'
                    if 'bool preserve_irq_mask;' in source else '')
helpers = ''.join(function(n) + '\n' for n in ['exynos_mbox_validate_data', 'exynos_mbox_polling_ready']
                  if re.search(r'^static [^\n]*\b' + n + r'\(', source, re.M))
helpers += ''.join(function(n) + '\n' for n in [
    'exynos_mbox_rx_retire',
    'exynos_mbox_rx_startup', 'exynos_mbox_rx_shutdown', 'exynos_mbox_rx_stop',
    'exynos_mbox_rx_irq', 'exynos_mbox_rx_thread']
    if re.search(r'^static [^\n]*\b' + n + r'\(', source, re.M))
body = body.replace('/* ACTUAL HELPERS */', helpers)
for name in ['exynos_mbox_send_data', 'exynos_mbox_of_xlate', 'exynos_mbox_probe']:
    body = body.replace(f'/* ACTUAL {name} */', function(name))
ops = re.search(r'^static const struct mbox_chan_ops exynos_mbox_chan_ops = \{.*?^\};',
                source, re.M | re.S).group()
body = body.replace('/* ACTUAL OPS */', ops)
rx_ops = re.search(r'^static const struct mbox_chan_ops exynos_mbox_rx_chan_ops = \{.*?^\};',
                   source, re.M | re.S)
body = body.replace('/* ACTUAL RX OPS */', rx_ops.group() if rx_ops else '')
output = Path(sys.argv[sys.argv.index('--output-dir') + 1]) if '--output-dir' in sys.argv else None
if output:
    output.mkdir(parents=True, exist_ok=False)
with nullcontext(str(output)) if output else tempfile.TemporaryDirectory(prefix='exynos-mbox-') as tmp:
    c = Path(tmp) / 'actual.c'
    binary = Path(tmp) / 'actual'
    c.write_text(body)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-unused-function',
                    '-Wno-sign-compare',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all',
                    '-pthread', str(c), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True, timeout=20)
