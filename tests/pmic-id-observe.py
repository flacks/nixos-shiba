#!/usr/bin/env python3
"""Exercise exact PMIC canary UART acceptance without a phone."""
from pathlib import Path
import importlib.util

p = Path(__file__).resolve().parents[1] / 'tools/pmic_id_observe.py'
spec = importlib.util.spec_from_file_location('observer', p)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
trial = 'mainline-pmic-id-56'
release = '7.3.0-rc7-shiba-pmicid1'
lines = [f'Linux version {release} (synthetic host fixture)',
    'shiba-wdt-handoff: armed duration_ms=60000 interval_ms=5000; CL0 WTCNT writes only',
    'shiba-wdt-handoff: feed=1 uptime_ms=557 before=0000f785 after=0000ffaf deadline_ms=60556',
    'shiba-pmic-id: transaction result=0 phase=9 uptime_ms=713 words=4 writes=8 published=1 doorbell=1 consumed=1 ack=1 mask=00000000 mask_after=00000000 status_after=00000000',
    'shiba-pmic-id: request=003f000b,00000000,00000000,000002ca response=003f000b,00000800,00000000,000002ca']
offsets = (0x800, 0x1000, 0x1004, 0x1808, 0x20d4, 0x211c, 0x30c8)
values = (0xf11ff03f, 1, 0, 0, 0x200000, 0x200000, 2)
lines += [f'shiba-pmic-id: route offset={o:04x} before={v:08x} after={v:08x}' for o,v in zip(offsets,values)]
lines += ['shiba-pmic-id: complete result=0 channel=2 speedy=0 type=0 reg=0b value_valid=1 value=08 firmware_return=00; one request, no retry',
    f'SHIBA_MAINLINE_INIT_REACHED trial={trial} release={release}',
    f'SHIBA_PMIC_ID_INIT trial={trial}',
    f'SHIBA_MAINLINE_ALIVE trial={trial} uptime=1.03']
good = '\n'.join(lines) + '\n'
assert m.assess(good.encode())['accepted']
cases = 1
for old,new in [
    ('transaction result=0','transaction result=-62'),('phase=9','phase=8'),
    ('words=4','words=3'),('writes=8','writes=7'),('published=1','published=0'),
    ('doorbell=1','doorbell=0'),('consumed=1','consumed=0'),('ack=1','ack=0'),
    ('mask_after=00000000','mask_after=00000002'),('status_after=00000000','status_after=00000004'),
    ('request=003f000b','request=003f0000'),('000002ca response','000012ca response'),
    ('response=003f000b','response=003e000b'),('response=003f000b,00000800','response=003f000b,01000800'),
    ('response=003f000b,00000800','response=003f000b,00000801'),
    ('before=00000001 after=00000001','before=00000001 after=00000000'),
    ('before=00000002 after=00000002','before=00000000 after=00000000'),
    ('channel=2','channel=3'),('reg=0b','reg=00'),('value_valid=1','value_valid=0'),
    ('value=08','value=09'),('firmware_return=00','firmware_return=01'),
    ('deadline_ms=60556','deadline_ms=6055'),('uptime_ms=557 before','uptime_ms=999 before'),
    ('after=0000ffaf','after=00000000'),('uptime=1.03','uptime=0.7'),
    ('SHIBA_PMIC_ID_INIT','SHIBA_OTHER_INIT'),(f'release={release}','release=wrong'),
    ('Linux version ','junk Linux version '),
]:
    assert not m.assess(good.replace(old,new,1).encode())['accepted'],(old,new)
    cases += 1
for extra in ['Kernel panic - synthetic',f'Linux version {release} (second kernel)',
    lines[3],lines[4],lines[5],lines[-4],'shiba-pmic-id: broken',
    'junk shiba-pmic-id: complete result=-5','shiba-pmic-id:complete result=-5',
    'shiba-pmic-id complete result=-5']:
    assert not m.assess((good+extra+'\n').encode())['accepted'],extra
    cases += 1
for line in [lines[3],lines[4],lines[5],lines[-4],lines[-3],lines[-2],lines[-1]]:
    assert not m.assess(good.replace(line+'\n','').encode())['accepted']
    cases += 1
assert not m.assess(good[:-1].encode())['accepted'];cases += 1
assert not m.assess((good+'pending').encode())['accepted'];cases += 1
assert m.assess(good.replace('\n','\r\n').encode())['accepted'];cases += 1
changed = good.replace('mask=00000000','mask=00004797').replace('mask_after=00000000','mask_after=00004797').replace('status_after=00000000','status_after=00000020')
assert m.assess(changed.encode())['accepted'];cases += 1
for tx_time,request_time,heartbeat in [(713,900,'0.8'),(55550,55664,'55.7')]:
    impossible = good.replace('uptime_ms=713 words',f'uptime_ms={tx_time} words').replace('000002ca',f'{request_time:08x}').replace('uptime=1.03',f'uptime={heartbeat}')
    assert not m.assess(impossible.encode())['accepted'],(tx_time,request_time,heartbeat)
    cases += 1
reordered = '\n'.join([lines[0]]+lines[3:-4]+lines[1:3]+lines[-4:])+'\n'
assert not m.assess(reordered.encode())['accepted'];cases += 1
negative = (lines[0]+'\n'+lines[3].replace('result=0','result=-5')+'\n').encode()
assert m.capture_should_stop(m.assess(negative),1);cases += 1
for n in range(len(good)):
    assert not m.assess(good[:n].encode())['accepted']
print(f'PMIC-ID UART observer: {cases} cases and {len(good)} truncated prefixes pass')
