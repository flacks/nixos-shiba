"""Closed UART trace parsing; synthetic records exercise emitted field contracts."""
from pathlib import Path
import importlib.util
import sys

path = Path(__file__).resolve().parents[1] / 'tools/shiba_watchdog_trace.py'
assert path.is_file(), 'watchdog trace parser is missing'
spec = importlib.util.spec_from_file_location('trace', path)
t = importlib.util.module_from_spec(spec); spec.loader.exec_module(t)
prefix = 's3c2410-wdt 10060000.watchdog_cl0: '
ping = prefix + 'SHIBA_WDT_PING_WRITE boottime_ns=895000000000 sequence=1 pid=1 reload=65455 timeout=60 max_hw_ms=60000 min_hw_ms=0 active=1'
sample = prefix + 'SHIBA_WDT_SAMPLE boottime_ns=901000000000 pid=1 frequency=24576000 control=0000af39 count=60000 timeleft=55 valid=1'
observe = 'SHIBA_WATCHDOG_OBSERVE owner=1 owned=1 feeding=0 feeds=1 sample=1 uptime_cs=90100 timeleft=55'
opened = 'SHIBA_WATCHDOG_OPEN owner=1 fd=3 timeout=60 nowayout=1 timeleft=60 deadline_cs=90000'
feed = 'SHIBA_WATCHDOG_FEED owner=1 feeds=1 uptime_cs=89500 before=54 after=60'
stop = 'SHIBA_WATCHDOG_STOP owner=1 owned=1 feeds=1 reason=deadline'
header = ['Linux version 7.3.0-rc7-shiba-watchdog-trace1 test',
          'SHIBA_MAINLINE_VARIANT variant=mainline-watchdog-expiry-79',
          'SHIBA_MAINLINE_INIT_REACHED trial=mainline-ufs-read-only-71 release=7.3.0-rc7-shiba-watchdog-trace1']

def raw(lines, ending='\n'):
    return (ending.join(lines)+ending).encode()

lines = [*header, opened, ping, feed, stop, sample, observe]
result = t.parse(raw(lines))
assert result['controlled_stop'] and result['last_feed_uptime_cs'] == 89500
assert len(result['pings']) == len(result['samples']) == len(result['observations']) == 1
assert not result['pid1_observation_reports_zero'] and not result['valid_raw_zero_samples']
assert t.parse(raw(lines, '\r\n')) == result
assert t.parse(raw([*lines, 'Linux version 6.1 stock', ping])) == result
assert t.parse(raw([*lines, 'Linux version 6.1 stock', 'partial stock line'])[:-1]) == result
assert t.parse(raw([*lines, '[    0.000000][    T0] Linux version 6.1 stock', 'partial stock line'])[:-1]) == result
assert t.parse(raw([*lines[:-2], sample.replace('count=60000 timeleft=55', 'count=0 timeleft=0'),
                        observe.replace('timeleft=55', 'timeleft=0')]))['pid1_observation_reports_zero']
uncorrelated = t.parse(raw([*lines[:-1],observe.replace('timeleft=55','timeleft=0')]))
assert uncorrelated['pid1_observation_reports_zero'] and not uncorrelated['valid_raw_zero_samples']
assert not uncorrelated['zero_facts_correlated'] and 'post_stop_timeleft_zero_observed' not in uncorrelated
for zero_sample in [sample.replace('901000000000','899000000000'),sample.replace('pid=1','pid=42')]:
    zero_sample = zero_sample.replace('count=60000 timeleft=55','count=0 timeleft=0')
    separate = t.parse(raw([*lines[:-1],zero_sample,observe.replace('timeleft=55','timeleft=0')]))
    assert len(separate['valid_raw_zero_samples']) == 1 and not separate['zero_facts_correlated']
invalid = sample.replace('control=0000af39', 'control=0000af3d').replace('timeleft=55 valid=1', 'timeleft=0 valid=0')
assert not t.parse(raw([*lines, invalid]))['samples'][-1]['valid']
refusal = prefix + 'SHIBA_WDT_SOURCE_REFUSED boottime_ns=902000000000 pid=1 present=1 frequency=0'
assert len(t.parse(raw([*lines, refusal]))['source_refusals']) == 1
assert len(t.parse(raw([*lines, refusal.replace('present=1','present=0')]))['source_refusals']) == 1
assert t.parse(raw([*header, opened, '[ 895.123456] '+ping, feed, stop, sample, observe])) == result
error = 'SHIBA_WATCHDOG_OBSERVE_ERROR owner=1 phase=read samples=2'
assert t.parse(raw([*lines, error]))['observation_errors'] == [dict(owner=1,phase='read',samples=2)]
many = [observe.replace('sample=1 uptime_cs=90100',f'sample={i+1} uptime_cs={90100+i*500}') for i in range(37)]
assert len(t.parse(raw([*lines[:-1],*many[:36]]))['observations']) == 36
# Printing is outside the lock, so lines can arrive in a different order from
# the serialized ping sequence; source timestamps/sequence define ordering.
ping2 = ping.replace('895000000000 sequence=1 pid=1', '920000000000 sequence=2 pid=42')
reordered = t.parse(raw([*header, opened, ping2, ping, feed, stop, sample, observe]))
assert [p['sequence'] for p in reordered['pings']] == [1, 2]
checks = 0
mutants = [
    raw(lines).rstrip(b'\n'),
    raw(lines).replace(b'count=60000', b'count=060000'),
    raw(lines).replace(b'timeleft=55 valid=1', b'timeleft=54 valid=1'),
    raw(lines).replace(b'valid=1', b'valid=0'),
    raw(lines).replace(b'frequency=24576000', b'frequency=26000000'),
    raw(lines).replace(b'sequence=1', b'sequence=0'),
    raw(lines).replace(b'sequence=1', b'sequence=2'),
    raw(lines).replace(b'pid=1 reload', b'pid=-1 reload'),
    raw(lines).replace(b'active=1', b'active=2'),
    raw(lines).replace(b'watchdog_cl0: SHIBA_WDT', b'watchdog_cl1: SHIBA_WDT'),
    raw(lines).replace(b'control=0000af39', b'control=000af39'),
    raw(lines).replace(b'count=60000', b'count=4294967296'),
    raw(lines).replace(b'boottime_ns=895000000000', b'boottime_ns=18446744073709551616'),
    raw(lines).replace(b'owned=1 feeding=0', b'owned=0 feeding=0'),
    raw(lines).replace(b'sample=1 uptime', b'sample=2 uptime'),
    raw(lines).replace(b'uptime_cs=90100', b'uptime_cs=89999'),
    raw(lines).replace(b'feeds=1 sample', b'feeds=0 sample'),
    raw([*lines, feed]),
    raw([*lines, ping]),
    raw([*lines, *header]),
    raw(lines).replace(b'control=0000af39', b'control=0000af39 extra=1'),
    raw(lines).replace(b'timeleft=55\n', b'timeleft=55\x0b\n'),
    raw([*lines[:-1],*many]),
    raw([*lines,error,error]),
    raw([*lines,refusal.replace('present=1 frequency=0','present=0 frequency=1')]),
    raw(lines).replace(b'before=54 after=60',b'before=59 after=58'),
    raw([*lines,'SHIBA_WDT']),
    raw([*lines,'SHIBA_WATCHDOG']),
    raw([*lines,'[\v902.123456] '+sample]),
    raw([*lines,'[\t902.123456] '+sample]),
]
for mutant in mutants:
    try: t.parse(mutant)
    except ValueError: checks += 1
    else: raise AssertionError('Malformed or contradictory trace accepted')
print(f'watchdog closed trace: {checks} rejection controls; ordering, zero, refused-source and stock boundary checks passed')
