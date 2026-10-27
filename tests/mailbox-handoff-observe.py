#!/usr/bin/env python3
"""Exercise the UART acceptance boundary without a phone."""
import importlib.util
from pathlib import Path

p = Path(__file__).resolve().parents[1] / 'tools/mailbox_handoff_observe.py'
spec = importlib.util.spec_from_file_location('observer', p)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
trial = 'mainline-mailbox-handoff-55'
release = '7.3.0-rc7-shiba-mboxobs1'
offsets = (0x800, 0x1000, 0x1004, 0x1808, 0x20d4, 0x211c, 0x30c8)
values = (0x30000000, 1, 0, 0, 0x200000, 0x200000, 2)
lines = [f'Linux version {release} (synthetic host fixture)',
         'shiba-wdt-handoff: armed duration_ms=60000 interval_ms=5000; CL0 WTCNT writes only',
         'shiba-wdt-handoff: feed=1 uptime_ms=549 before=0000abcd after=0000ffaf deadline_ms=60000']
for n, t in enumerate((705, 808)):
    lines += [f'shiba-mailbox-handoff: sample={n} uptime_ms={t} result=0 words=4 mask=00004797 raw=00000008 masked=00000008 mask_after=00004797']
    for phase in ('before', 'after'):
        lines += [f'shiba-mailbox-handoff: sample={n} phase={phase} offset={off:04x} value={val:08x}'
                  for off, val in zip(offsets, values)]
lines += ['shiba-mailbox-handoff: complete result=0; sequential observations only; no writes or IRQ owner',
          f'SHIBA_MAINLINE_INIT_REACHED trial={trial} release={release}',
          f'SHIBA_MAILBOX_HANDOFF_INIT trial={trial}',
          f'SHIBA_MAINLINE_ALIVE trial={trial} uptime=1.77']
good = '\n'.join(lines) + '\n'
assert m.assess(good.encode())['accepted']
cases = 1
for old, new in [
    ('result=0 words=4', 'result=-62 words=4'),
    ('result=0 words=4', 'result=0 words=3'),
    ('uptime_ms=808 result', 'uptime_ms=1705 result'),
    ('uptime_ms=549 before', 'uptime_ms=999 before'),
    ('after=0000ffaf', 'after=00000000'),
    ('deadline_ms=60000', 'deadline_ms=808'),
    ('phase=after offset=1000 value=00000001', 'phase=after offset=1000 value=00000000'),
    ('phase=before offset=30c8 value=00000002', 'phase=before offset=30c8 value=00000000'),
    ('words=4 mask=00004797', 'words=4 mask=0000479'),
    (f'release={release}', 'release=wrong'),
    ('SHIBA_MAILBOX_HANDOFF_INIT', 'SHIBA_OTHER_INIT'),
    ('SHIBA_MAINLINE_ALIVE', 'SHIBA_WRONG_ALIVE'),
    ('complete result=0;', 'complete result=-11;'),
]:
    assert not m.assess(good.replace(old, new, 1).encode())['accepted'], (old, new)
    cases += 1
for extra in ['Kernel panic - synthetic', f'Linux version {release} (second kernel)',
              'shiba-mailbox-handoff: broken', lines[3],
              'junk shiba-mailbox-handoff: complete result=-5; sequential observations only; no writes or IRQ owner',
              'shiba-mailbox-handoff:complete result=-5; sequential observations only; no writes or IRQ owner',
              'shiba-mailbox-handoff complete result=-5; sequential observations only; no writes or IRQ owner']:
    assert not m.assess((good + extra + '\n').encode())['accepted'], extra
    cases += 1
for line in [lines[3], lines[4], lines[-4]]:
    assert not m.assess(good.replace(line+'\n', '').encode())['accepted']
    cases += 1
assert not m.assess(good[:-1].encode())['accepted']; cases += 1
assert not m.assess(good.encode() + b'pending')['accepted']; cases += 1
# Arrival/mask changes are evidence to report, not an impossible atomic relation.
for old, new in [('raw=00000008', 'raw=00000028'), ('masked=00000008', 'masked=00000000'),
                 ('mask_after=00004797', 'mask_after=0000479f')]:
    assert m.assess(good.replace(old, new, 1).encode())['accepted']
    cases += 1
assert m.assess(good.replace('\n','\r\n').encode())['accepted']; cases += 1
assert not m.assess(good.replace('Linux version ', 'junk Linux version ', 1).encode())['accepted']; cases += 1
assert not m.assess(good.replace('deadline_ms=60000', 'deadline_ms=6000').encode())['accepted']; cases += 1
reordered = '\n'.join([lines[0]] + lines[3:-4] + lines[1:3] + lines[-4:]) + '\n'
assert not m.assess(reordered.encode())['accepted']; cases += 1
negative = (lines[0]+'\n'+lines[3].replace('result=0','result=-5')+'\n').encode()
assert m.capture_should_stop(m.assess(negative), 1); cases += 1
for n in range(len(good)):
    assert not m.assess(good[:n].encode())['accepted']
print(f'Mailbox handoff UART observer: {cases} cases and {len(good)} truncated prefixes pass')
