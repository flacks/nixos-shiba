#!/usr/bin/env python3
"""Exercise exact three-operation masked selector UPDATE transcripts without a phone."""
from pathlib import Path
import importlib.util
p=Path(__file__).resolve().parents[1]/'tools/pmic_update_observe.py'
spec=importlib.util.spec_from_file_location('observer',p)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
TRIAL='mainline-pmic-update-61';RELEASE='7.3.0-rc7-shiba-pmicupdate1';P='shiba-pmic-update: '
COMMANDS=(0x0035013d,0x0036013d,0x0037013d)
CONTROLS=(0,0x3f3c02,0)
REGS=(0x3d,0x3d,0x3d);VALUES=(0xfc,0xfc,0xfc)
OFFSETS=(0x800,0x1000,0x1004,0x1808,0x20d4,0x211c,0x30c8)
ROUTE=(0xf11ff03f,1,0,0,0x200000,0x200000,2)
def fixture(values=VALUES, times=(705,706,707)):
    lines=[f'Linux version {RELEASE} (synthetic host fixture)',
        'shiba-wdt-handoff: armed duration_ms=60000 interval_ms=5000; CL0 WTCNT writes only',
        'shiba-wdt-handoff: feed=1 uptime_ms=549 before=0000f7af after=0000ffaf deadline_ms=60548']
    for i,(cmd,reg,value) in enumerate(zip(COMMANDS,REGS,values)):
        timestamp=times[i]
        lines += [P+f'sample={i} type=1 reg={reg:02x} function={2 if i==1 else 0}',
            P+f'transaction result=0 phase=9 uptime_ms={timestamp} words=4 writes=8 published=1 doorbell=1 consumed=1 ack=1 mask=00000000 mask_after=00000000 status_after=00000000',
            P+f'request={cmd:08x},{CONTROLS[i]:08x},00000000,{timestamp:08x} response={cmd:08x},{0 if i==1 else value<<8:08x},00000000,{timestamp:08x}']
        lines += [P+f'route offset={o:04x} before={v:08x} after={v:08x}' for o,v in zip(OFFSETS,ROUTE)]
        if i==1:
            lines += [P+f'sample_complete sample=1 result=0 channel=2 speedy=0 type=1 reg=3d ack_valid=1 requested_value={value&0x3f:02x} requested_mask=3f firmware_return=00']
        else:
            lines += [P+f'sample_complete sample={i} result=0 channel=2 speedy=0 type=1 reg={reg:02x} value_valid=1 value={value:02x} firmware_return=00']
    lines += [P+'complete result=0 requested=3 attempted=3 completed=3 writes=24 write_published=1; same-value LDO19 selector update, no retry',
        f'SHIBA_MAINLINE_INIT_REACHED trial={TRIAL} release={RELEASE}',
        f'SHIBA_PMIC_UPDATE_INIT trial={TRIAL}',f'SHIBA_MAINLINE_ALIVE trial={TRIAL} uptime=1.03']
    return '\n'.join(lines)+'\n'
good=fixture()
assert m.assess(good.encode())['accepted']
cases=1
for separator in ('\x0b','\x0c','\x1e'):
    lines=good.split('\n')
    malformed='\n'.join(lines[:3])+'\n'+separator.join(lines[3:37])+'\n'+'\n'.join(lines[37:])
    assert not m.assess(malformed.encode())['accepted'],repr(separator)
    cases+=1
v=m.assess(good.encode())['rails']['ldo19']
assert (v['selector'],v['selector_microvolts'],v['requested_mode'])==(60,3300000,3);cases+=1
for i in (0,2):
    for value in range(256):
        if value==0xfc:continue
        values=list(VALUES);values[i]=value
        assert not m.assess(fixture(tuple(values)).encode())['accepted'];cases+=1
for field,expected in [('requested_value',0x3c),('requested_mask',0x3f)]:
    for value in range(256):
        if value==expected:continue
        assert not m.assess(good.replace(f'{field}={expected:02x}',f'{field}={value:02x}').encode())['accepted'];cases+=1
for i in range(3):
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
        (f'{(0 if i==1 else VALUES[i]<<8):08x}',f'{(0 if i==1 else VALUES[i]<<8)|0x1000000:08x}'),
        (f'{(0 if i==1 else VALUES[i]<<8):08x}',f'{(0 if i==1 else VALUES[i]<<8)|2:08x}')]:
        lines=good.splitlines();lines[start+2]=lines[start+2].replace(old,new)
        assert not m.assess(('\n'.join(lines)+'\n').encode())['accepted'],(i,old,new);cases+=1
    lines=good.splitlines();lines[start]=lines[start].replace('type=1','type=0')
    assert not m.assess(('\n'.join(lines)+'\n').encode())['accepted'];cases+=1
    lines=good.splitlines();lines[start+10]=lines[start+10].replace('ack_valid=1' if i==1 else 'value_valid=1','ack_valid=0' if i==1 else 'value_valid=0')
    assert not m.assess(('\n'.join(lines)+'\n').encode())['accepted'];cases+=1
    lines=good.splitlines();lines[start+3]=lines[start+3].replace('after=f11ff03f','after=f11ff03e')
    assert not m.assess(('\n'.join(lines)+'\n').encode())['accepted'];cases+=1
    if i:
        lines=good.splitlines();lines[start+1]=lines[start+1].replace('mask=00000000','mask=00000080').replace('mask_after=00000000','mask_after=00000080')
        assert not m.assess(('\n'.join(lines)+'\n').encode())['accepted'];cases+=1
for old,new in [('requested=3','requested=2'),('attempted=3','attempted=2'),('completed=3','completed=2'),
    ('writes=24','writes=16'),('write_published=1','write_published=0'),('deadline_ms=60548','deadline_ms=6054'),('uptime_ms=549 before','uptime_ms=900 before'),
    ('after=0000ffaf','after=00000000'),('uptime=1.03','uptime=0.706'),('SHIBA_PMIC_UPDATE_INIT','SHIBA_OTHER_INIT'),
    (f'release={RELEASE}','release=wrong'),('Linux version ','junk Linux version ')]:
    assert not m.assess(good.replace(old,new,1).encode())['accepted'],(old,new);cases+=1
for text in [fixture(times=(705,856,1007)).replace('uptime=1.03','uptime=1.1'),
    fixture(times=(705,706,705)),fixture(times=(55546,55547,55548)).replace('uptime=1.03','uptime=55.6'),
    good.replace('000002c3','00000384').replace('uptime=1.03','uptime=0.8'),
    good.replace('000002c3','000002c0')]:
    assert not m.assess(text.encode())['accepted'];cases+=1
for extra in ['Kernel panic - synthetic',f'Linux version {RELEASE} (second kernel)',
    'shiba-pmic-update: broken','junk shiba-pmic-update: complete result=-5',
    'shiba-pmic-update:complete result=-5','shiba-pmic-update complete result=-5',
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
negative=(good.splitlines()[0]+'\n'+P+'complete result=-62 requested=3 attempted=2 completed=1 writes=14 write_published=1; same-value LDO19 selector update, no retry\n').encode()
assert m.capture_should_stop(m.assess(negative),1);cases+=1
for i in range(3):
    lines=good.splitlines();k=3+i*11
    lines[k]=lines[k].replace(f'function={2 if i==1 else 0}',f'function={0 if i==1 else 2}')
    assert not m.assess(('\n'.join(lines)+'\n').encode())['accepted'];cases+=1
    for word in range(8):
        for bit in range(32):
            lines=good.splitlines();pieces=lines[k+2].split(' response=')
            lhs=pieces[0].split('request=')[1].split(',');rhs=pieces[1].split(',')
            values=lhs if word<4 else rhs;j=word%4
            values[j]=f'{int(values[j],16)^(1<<bit):08x}'
            lines[k+2]=P+'request='+','.join(lhs)+' response='+','.join(rhs)
            assert not m.assess(('\n'.join(lines)+'\n').encode())['accepted'],(i,word,bit);cases+=1
for n in range(len(good)):
    assert not m.assess(good[:n].encode())['accepted']
print(f'PMIC UPDATE observer: {cases} cases and {len(good)} truncated prefixes pass')
