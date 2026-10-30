"""Real parser and progress rules; synthetic UART-free target response bytes."""
from pathlib import Path
import importlib.util
import sys

path = Path(__file__).resolve().parents[1] / 'tools/shiba_watchdog_observe.py'
assert path.is_file(), 'sustained watchdog observer is missing'
sys.path.insert(0, str(path.parent))
spec = importlib.util.spec_from_file_location('observe', path)
o = importlib.util.module_from_spec(spec); spec.loader.exec_module(o)

def sample(uptime=20000, feeds=40, left=58, stable=1):
    fields = dict(release=o.RELEASE, uptime=f'{uptime//100}.{uptime%100:02d}',
                  fd3='/dev/watchdog0', identity='S3C2410 Watchdog', nowayout=1,
                  timeout=60, state='active', timeleft=left, stable=stable,
                  owner_pid=1, owned=1, feeding=1, feeds=feeds,
                  uptime_cs=uptime-100, deadline_cs=90000,
                  timeleft_before=55, timeleft_after=60, reason='running')
    return fields

def frame(fields):
    return ('SHIBA_WATCHDOG_SAMPLE_BEGIN\n' +
            ''.join(f'{k}={v}\n' for k, v in fields.items()) +
            'SHIBA_WATCHDOG_SAMPLE_END\n')

a = sample(); b = sample(20200, 40, 56)
parsed = o.parse_pair(frame(a) + frame(b))
assert len(parsed) == 2 and parsed[0]['observed_cs'] == 20000
assert o.countdown_pair(*parsed)
checks = 1
for field, value in [('release', 'old'), ('fd3', '/dev/null'), ('owner_pid', '2'),
                     ('owned', '0'), ('feeding', '0'), ('nowayout', '0'),
                     ('timeout', '30'), ('state', 'inactive'), ('timeleft', '0'),
                     ('timeleft', '061'), ('feeds', '-1'), ('reason', 'deadline'),
                     ('deadline_cs', '0'), ('uptime_cs', '1'), ('uptime', '200.0')]:
    changed = dict(a); changed[field] = value
    try: o.parse_pair(frame(changed) + frame(b))
    except ValueError: pass
    else: raise AssertionError(('accepted invalid field', field, value))
    checks += 1
for bad in [frame(a), frame(a)+frame(b).rstrip('\n'), frame(a)+frame(b)+frame(b),
            frame(a).replace('feeding=1\n', 'feeding=1\nfeeding=1\n')+frame(b),
            frame(a).replace('feeding=1\n', 'unknown=1\n')+frame(b)]:
    try: o.parse_pair(bad)
    except ValueError: pass
    else: raise AssertionError('accepted malformed frame')
    checks += 1
for separator in ['\v', '\f', '\x1e']:
    try: o.parse_pair((frame(a)+frame(b)).rstrip('\n').replace('\n', separator)+'\n')
    except ValueError: pass
    else: raise AssertionError('non-LF forged records accepted')
flat = o.parse_pair(frame(a)+frame(sample(20200, 40, 58)))
try: o.countdown_pair(*flat)
except ValueError: pass
else: raise AssertionError('nonmoving counter accepted without a user feed')
assert not o.countdown_pair(*o.parse_pair(frame(a)+frame(sample(20200, 41, 60))))
assert not o.countdown_pair(*o.parse_pair(frame(a)+frame(sample(20200, 40, 58, 0))))
assert o.sustained([parsed[0], dict(parsed[1], observed_cs=80100, uptime_cs=80000, feeds=161)], True)
assert not o.sustained(parsed, True)
assert not o.sustained([parsed[0], dict(parsed[1], observed_cs=80100, uptime_cs=80000, feeds=161)], False)
for bad in [frame(dict(a, uptime='900.00', uptime_cs=89900)) + frame(dict(b, uptime='902.00', uptime_cs=89900)),
            (frame(a)+frame(b)).replace('timeleft_before=55', 'timeleft_before=59').replace('timeleft_after=60', 'timeleft_after=58')]:
    try: o.parse_pair(bad)
    except ValueError: pass
    else: raise AssertionError('expired or impossible PID1 feed status accepted')
print(f'watchdog observation: {checks} field/framing controls, real countdown and sustained-window rules passed')
