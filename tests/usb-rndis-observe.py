"""UART attribution tests; these do not prove USB traffic on a phone."""
from pathlib import Path
import importlib.util

path = Path(__file__).parents[1] / 'tools/usb_rndis_observe.py'
if path.exists():
    spec=importlib.util.spec_from_file_location('observe',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    assess=module.assess
else:
    assess=lambda raw: {'accepted':False}
valid='''Linux version 7.3.0-rc7-shiba-rndis1 (nix@builder)
shiba-usb-handoff: topology installed; inherited rails/repeater/HSI0 clocks; nominal ref=19200000; peripheral high-speed only
shiba-wdt-handoff: armed duration_ms=60000 interval_ms=5000; CL0 WTCNT writes only
shiba-wdt-handoff: feed=1 uptime_ms=1000 before=0000f000 after=0000ffaf deadline_ms=61000
SHIBA_MAINLINE_INIT_REACHED trial=mainline-usb-rndis-67 release=7.3.0-rc7-shiba-rndis1
SHIBA_USB_RNDIS_INIT trial=mainline-usb-rndis-67
SHIBA_RNDIS_BOUND trial=mainline-usb-rndis-67 udc=11210000.usb
SHIBA_RNDIS_ADDRESS trial=mainline-usb-rndis-67 netif=usb0 target=172.16.88.2/30 host=172.16.88.1
SHIBA_MAINLINE_ALIVE trial=mainline-usb-rndis-67 uptime=3.5
SHIBA_RNDIS_STATE trial=mainline-usb-rndis-67 udc=configured rx=8 tx=10 uptime=3.5
'''
result=assess(valid.encode());assert result['accepted'], 'complete attributed UART link evidence rejected'
for token in ['Linux version 7.3.0-rc7-shiba-rndis1', 'shiba-wdt-handoff: feed=1 ', 'SHIBA_RNDIS_BOUND', 'SHIBA_RNDIS_ADDRESS', 'SHIBA_MAINLINE_INIT_REACHED']:
    assert not assess(valid.replace(token,'MISSING').encode())['accepted'],token
assert not assess(valid.replace('udc=configured','udc=not-attached').encode())['accepted']
assert not assess(valid.replace('rx=8 tx=10','rx=0 tx=0').encode())['accepted']
assert not assess(valid.rstrip().encode())['accepted'], 'unterminated final record accepted'
assert not assess((valid+'Kernel panic - not syncing: test\n').encode())['accepted']
assert not assess((valid+'SHIBA_RNDIS_ERROR trial=mainline-usb-rndis-67 phase=address\n').encode())['accepted']
assert result['rndis_traffic_proven'] is False, 'UART alone proves host traffic'
assert not assess((valid+'Kernel panic').encode())['accepted'], 'partial panic tail accepted'
assert not assess(valid.replace('\n','\v').encode())['accepted'], 'VT records accepted as newline records'
assert not assess(valid.replace('\n','\f').encode())['accepted'], 'FF records accepted as newline records'
assert not assess((valid+'SHIBA_RNDIS_STATE malformed\n').encode())['accepted'], 'malformed producer record ignored'
assert not assess((valid+'SHIBA_RNDIS_BOUND trial=mainline-usb-rndis-67 udc=11210000.usb\n').encode())['accepted']
assert not assess(valid.replace('rx=8','rx='+'9'*5000).encode())['accepted'], 'unbounded counter accepted'
assert not assess(valid.replace('topology installed; inherited rails/repeater/HSI0 clocks; nominal ref=19200000; peripheral high-speed only','topology installed; garbled').encode())['accepted'], 'garbled topology accepted'
assert not assess(valid.replace('shiba-wdt-handoff: armed duration_ms=60000 interval_ms=5000; CL0 WTCNT writes only\n','').encode())['accepted'], 'missing armed marker accepted'
reordered='\n'.join([valid.splitlines()[0],valid.splitlines()[-1],*valid.splitlines()[1:-1]])+'\n'
assert not assess(reordered.encode())['accepted'], 'configured state before init/bind accepted'
assert not assess((valid+'shiba-wdt-handoff: feed=1 broken\n').encode())['accepted'], 'malformed first-feed duplicate accepted'
rows=valid.splitlines();rows[2],rows[3]=rows[3],rows[2]
assert not assess(('\n'.join(rows)+'\n').encode())['accepted'], 'feed1 before armed accepted'
transition=valid.replace('SHIBA_RNDIS_STATE trial=mainline-usb-rndis-67 udc=configured',
    'SHIBA_RNDIS_STATE trial=mainline-usb-rndis-67 udc=not attached rx=0 tx=0 uptime=3.5\nSHIBA_RNDIS_STATE trial=mainline-usb-rndis-67 udc=configured')
assert assess(transition.encode())['accepted'], 'real not-attached to configured transition rejected'
assert not assess(transition.replace('udc=not attached','udc=made up').encode())['accepted']
print('UART attribution, framing, bounded fields and ordering controls pass; host traffic remains separate')
