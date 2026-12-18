#!/usr/bin/env python3
"""Execute actual ACPM probe/discovery with modeled OF/MMIO/devres/mailbox."""
from contextlib import nullcontext
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
source = (root / 'drivers/firmware/samsung/exynos-acpm.c').read_text()


def function(name):
    match = re.search(r'^(?:static )?(?:int|void|bool)\s+' + name + r'\([^;]*?\)\n\{', source, re.M)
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
if '--memory-size' in sys.argv:
    size = int(sys.argv[sys.argv.index('--memory-size') + 1], 0)
    body = body.replace('static u32 memory[0x20000 / 4];', f'static u32 memory[{size} / 4];')
structs = '\n'.join(re.search(r'^struct ' + name + r' \{.*?^\};', source, re.M | re.S).group()
                    for name in ['acpm_shmem', 'acpm_chan_shmem'])
body = body.replace('/* ACTUAL STRUCTS */', structs)
body = body.replace('/* ACTUAL MESSAGE */', re.search(
    r'^struct exynos_mbox_msg \{.*?^\};',
    (root / 'include/linux/mailbox/exynos-message.h').read_text(), re.M | re.S).group())
policy = re.search(r'^struct acpm_channel_policy \{.*?^\};', source, re.M | re.S)
body = body.replace('/* ACTUAL POLICY */', '#define HAS_CHANNEL_POLICY 1\n' + policy.group()
                    if policy else 'struct acpm_channel_policy { u32 mask; };')
limits = re.search(r'^struct acpm_rx_limits \{.*?^\};', source, re.M | re.S)
body = body.replace('/* ACTUAL RX LIMITS */', limits.group() if limits else
    'struct acpm_rx_limits { u32 max_qlen, max_message_words, max_batch_messages, max_batch_words; };')
match_data = re.search(r'^struct acpm_match_data \{.*?^\};', source, re.M | re.S).group()
if not limits:
    match_data = match_data.replace('\n};', '\n const struct acpm_rx_limits *rx_limits;\n};')
body = body.replace('/* ACTUAL MATCH DATA */', match_data)
legacy = re.search(r'^static const struct acpm_match_data acpm_gs101 = \{.*?^\};', source, re.M | re.S).group()
base = re.search(r'^#define ACPM_GS101_INITDATA_BASE\s+.*$', source, re.M).group()
doorbell = re.search(r'^#define ACPM_ZUMA_APM_INTGR\s+.*$', source, re.M).group()
body = body.replace('/* ACTUAL LEGACY PROFILE */', '\n'.join((base, doorbell, legacy)))
# The bounded descriptor dump is a logging helper around the table reads.
def strip_dump(text):
    start = text.find('\t/*\n\t * Bounded read-only dump')
    if start < 0:
        return text
    end = text.find('\tif (acpm->channel_policy &&', start)
    return text[:start] + text[end:]

source = strip_dump(source)
names = (['acpm_rx_fail_locked'] if 'static int acpm_rx_fail_locked(' in source else []) + ['acpm_chan_shmem_get_params', 'acpm_achan_alloc_cmds',
         'acpm_close_mbox', 'acpm_request_mbox',
         'acpm_free_mbox_chans', 'acpm_channels_init', 'acpm_clk_pdev_unregister', 'acpm_probe']
helper = function('acpm_sram_range') if 'static bool acpm_sram_range(' in source else ''
if 'static int acpm_validate_rx_limits(' in source:
    helper += '\n' + function('acpm_validate_rx_limits')
if 'static int acpm_chan_admission(' in source:
    helper += '\n' + function('acpm_chan_admission')
span = re.search(r'^struct acpm_sram_span \{.*?^\};', source, re.M | re.S)
if span:
    helper += '\n#define HAS_DISJOINT_LAYOUT 1\n' + span.group()
    helper += '\n' + '\n'.join(function(n) for n in [
        'acpm_spans_overlap', 'acpm_chan_spans', 'acpm_validate_layout'])
body = body.replace('/* ACTUAL FUNCTIONS */', helper + '\n' + '\n'.join(function(n) for n in names))
body = body.replace('/* RANGE ORACLE */', '#define HAS_RANGE_HELPER 1' if helper else '')
output = Path(sys.argv[sys.argv.index('--output-dir') + 1]) if '--output-dir' in sys.argv else None
if output:
    output.mkdir(parents=True, exist_ok=False)
with nullcontext(str(output)) if output else tempfile.TemporaryDirectory(prefix='acpm-sram-') as tmp:
    c = Path(tmp) / 'actual.c'
    binary = Path(tmp) / 'actual'
    c.write_text(body)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-unused-function',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all',
                    str(c), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
