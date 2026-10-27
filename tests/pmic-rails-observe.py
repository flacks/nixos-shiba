#!/usr/bin/env python3
"""Exercise exact four-read rail transcripts without a phone."""
from pathlib import Path
import importlib.util
p=Path(__file__).resolve().parents[1]/'tools/pmic_rails_observe.py'
spec=importlib.util.spec_from_file_location('observer',p)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
TRIAL='mainline-pmic-rails-57';RELEASE='7.3.0-rc7-shiba-pmicrails1';P='shiba-pmic-rails: '
COMMANDS=(0x003c013d,0x003d0133,0x003e0132,0x003f0144)
REGS=(0x3d,0x33,0x32,0x44);VALUES=(0xfc,0xca,0x2c,0x97)
OFFSETS=(0x800,0x1000,0x1004,0x1808,0x20d4,0x211c,0x30c8)
ROUTE=(0xf11ff03f,1,0,0,0x200000,0x200000,2)
def fixture(values=VALUES, times=(705,706,707,708)):
    lines=[f'Linux version {RELEASE} (synthetic host fixture)',
        'shiba-wdt-handoff: armed duration_ms=60000 interval_ms=5000; CL0 WTCNT writes only',
        'shiba-wdt-handoff: feed=1 uptime_ms=549 before=0000f7af after=0000ffaf deadline_ms=60548']
    for i,(cmd,reg,value) in enumerate(zip(COMMANDS,REGS,values)):
        timestamp=times[i]
        lines += [P+f'sample={i} type=1 reg={reg:02x}',
            P+f'transaction result=0 phase=9 uptime_ms={timestamp} words=4 writes=8 published=1 doorbell=1 consumed=1 ack=1 mask=00000000 mask_after=00000000 status_after=00000000',
            P+f'request={cmd:08x},00000000,00000000,{timestamp:08x} response={cmd:08x},{value<<8:08x},00000000,{timestamp:08x}']
        lines += [P+f'route offset={o:04x} before={v:08x} after={v:08x}' for o,v in zip(OFFSETS,ROUTE)]
        lines += [P+f'sample_complete sample={i} result=0 channel=2 speedy=0 type=1 reg={reg:02x} value_valid=1 value={value:02x} firmware_return=00']
    lines += [P+'complete result=0 requested=4 attempted=4 completed=4 writes=32; fixed rail reads, no retry',
        f'SHIBA_MAINLINE_INIT_REACHED trial={TRIAL} release={RELEASE}',
        f'SHIBA_PMIC_RAILS_INIT trial={TRIAL}',f'SHIBA_MAINLINE_ALIVE trial={TRIAL} uptime=1.03']
    return '\n'.join(lines)+'\n'
good=fixture()
assert m.assess(good.encode())['accepted']
cases=1
for separator in ('\x0b','\x0c','\x1e'):
    lines=good.split('\n')
    malformed='\n'.join(lines[:3])+'\n'+separator.join(lines[3:48])+'\n'+'\n'.join(lines[48:])
    assert not m.assess(malformed.encode())['accepted'],repr(separator)
    cases+=1
expected={'ldo19':(60,3300000,3),'ldo9':(10,850000,3),'ldo8':(44,850000,3)}
for name,(selector,uv,mode) in expected.items():
    v=m.assess(good.encode())['rails'][name]
    assert (v['selector'],v['selector_microvolts'],v['requested_mode'])==(selector,uv,mode);cases+=1
for raw,uvs in [(0,(1800000,725000,300000)),(255,(3375000,1512500,1887500))]:
    result=m.assess(fixture((raw,raw,raw,raw)).encode());assert result['accepted']
    assert tuple(result['rails'][n]['selector_microvolts'] for n in expected)==uvs;cases+=1
for mode in range(4):
    decoded=m.decode((0xfc,0xca,0x80,0xfc|mode))
    assert decoded['ldo8']['selector_microvolts']==300000 and decoded['ldo8']['requested_mode']==mode;cases+=1
for i in range(4):
    start=3+i*11
    for old,new in [('result=0','result=-62'),('phase=9','phase=8'),('words=4','words=3'),
        ('writes=8','writes=7'),('published=1','published=0'),('doorbell=1','doorbell=0'),
        ('consumed=1','consumed=0'),('ack=1','ack=0'),('mask_after=00000000','mask_after=00000002'),
        ('status_after=00000000','status_after=00000004')]:
        lines=good.splitlines();lines[start+1]=lines[start+1].replace(old,new)
        assert not m.assess(('\n'.join(lines)+'\n').encode())['accepted'],(i,old,new);cases+=1
    for j in range(11):
        lines=good.splitlines();lines.pop(start+j)
        assert not m.assess(('\n'.join(lines)+'\n').encode())['accepted'],(i,j);cases+=1
    for old,new in [(f'request={COMMANDS[i]:08x}',f'request={COMMANDS[i]^1:08x}'),
        (f'response={COMMANDS[i]:08x}',f'response={COMMANDS[i]^0x10000:08x}'),
        (f'{VALUES[i]<<8:08x}',f'{(VALUES[i]<<8)|0x1000000:08x}'),
        (f'{VALUES[i]<<8:08x}',f'{(VALUES[i]<<8)|1:08x}')]:
        lines=good.splitlines();lines[start+2]=lines[start+2].replace(old,new)
        assert not m.assess(('\n'.join(lines)+'\n').encode())['accepted'],(i,old,new);cases+=1
    lines=good.splitlines();lines[start]=lines[start].replace('type=1','type=0')
    assert not m.assess(('\n'.join(lines)+'\n').encode())['accepted'];cases+=1
    lines=good.splitlines();lines[start+10]=lines[start+10].replace('value_valid=1','value_valid=0')
    assert not m.assess(('\n'.join(lines)+'\n').encode())['accepted'];cases+=1
    lines=good.splitlines();lines[start+3]=lines[start+3].replace('after=f11ff03f','after=f11ff03e')
    assert not m.assess(('\n'.join(lines)+'\n').encode())['accepted'];cases+=1
    if i:
        lines=good.splitlines();lines[start+1]=lines[start+1].replace('mask=00000000','mask=00000080').replace('mask_after=00000000','mask_after=00000080')
        assert not m.assess(('\n'.join(lines)+'\n').encode())['accepted'];cases+=1
for old,new in [('requested=4','requested=3'),('attempted=4','attempted=3'),('completed=4','completed=3'),
    ('writes=32','writes=24'),('deadline_ms=60548','deadline_ms=6054'),('uptime_ms=549 before','uptime_ms=900 before'),
    ('after=0000ffaf','after=00000000'),('uptime=1.03','uptime=0.707'),('SHIBA_PMIC_RAILS_INIT','SHIBA_OTHER_INIT'),
    (f'release={RELEASE}','release=wrong'),('Linux version ','junk Linux version ')]:
    assert not m.assess(good.replace(old,new,1).encode())['accepted'],(old,new);cases+=1
for text in [fixture(times=(705,806,907,1008)).replace('uptime=1.03','uptime=1.1'),
    fixture(times=(705,706,705,708)),fixture(times=(55545,55546,55547,55548)).replace('uptime=1.03','uptime=55.6'),
    good.replace('000002c4','00000384').replace('uptime=1.03','uptime=0.8'),
    good.replace('000002c4','000002c0')]:
    assert not m.assess(text.encode())['accepted'];cases+=1
for extra in ['Kernel panic - synthetic',f'Linux version {RELEASE} (second kernel)',
    'shiba-pmic-rails: broken','junk shiba-pmic-rails: complete result=-5',
    'shiba-pmic-rails:complete result=-5','shiba-pmic-rails complete result=-5',
    good.splitlines()[3],good.splitlines()[4],good.splitlines()[-4]]:
    assert not m.assess((good+extra+'\n').encode())['accepted'],extra;cases+=1
lines=good.splitlines();lines[3:25]=lines[14:25]+lines[3:14]
assert not m.assess(('\n'.join(lines)+'\n').encode())['accepted'];cases+=1
for line in good.splitlines()[-4:]:
    assert not m.assess(good.replace(line+'\n','').encode())['accepted'];cases+=1
assert not m.assess(good[:-1].encode())['accepted'];cases+=1
assert not m.assess((good+'pending').encode())['accepted'];cases+=1
assert m.assess(good.replace('\n','\r\n').encode())['accepted'];cases+=1
changed=good.replace('mask=00000000','mask=00004797').replace('mask_after=00000000','mask_after=00004797').replace('status_after=00000000','status_after=00000020')
assert m.assess(changed.encode())['accepted'];cases+=1
assert m.assess(fixture(times=(705,705,705,705)).encode())['accepted'];cases+=1
lines=good.splitlines();feed=lines.pop(2);lines.insert(-3,feed)
assert not m.assess(('\n'.join(lines)+'\n').encode())['accepted'];cases+=1
negative=(good.splitlines()[0]+'\n'+P+'complete result=-62 requested=4 attempted=2 completed=1 writes=14; fixed rail reads, no retry\n').encode()
assert m.capture_should_stop(m.assess(negative),1);cases+=1
for n in range(len(good)):
    assert not m.assess(good[:n].encode())['accepted']
print(f'PMIC rail observer: {cases} cases and {len(good)} truncated prefixes pass')
