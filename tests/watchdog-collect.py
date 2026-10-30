"""Actual collector lifecycle with an isolated transport/clock model."""
from pathlib import Path
import importlib.util
import json
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
import shiba_watchdog_observe as o
assert hasattr(o, 'collect'), 'bounded sustained collector is missing'

def frame(seconds):
    cs = int(seconds*100)
    fields = dict(release=o.RELEASE, uptime=f'{cs//100}.{cs%100:02d}',
                  fd3='/dev/watchdog0', identity='S3C2410 Watchdog', nowayout=1,
                  timeout=60, state='active', timeleft=59-int(seconds)%5,
                  stable=1, owner_pid=1, owned=1, feeding=1, feeds=int(seconds)//5,
                  uptime_cs=(int(seconds)//5)*500, deadline_cs=90000,
                  timeleft_before=55, timeleft_after=60, reason='running')
    return o.BEGIN+'\n'+''.join(f'{k}={v}\n' for k,v in fields.items())+o.END+'\n'

checks = []
with tempfile.TemporaryDirectory(prefix='watchdog-observer-') as temporary:
    for name in ['success', 'ssh-failure', 'identity-changed', 'deadline', 'stale-status',
                 'malformed', 'identity-lost-during-validation', 'deadline-during-validation', 'duplicate-attempt']:
        directory = Path(temporary)/name; directory.mkdir()
        clock = [200.0]; calls = []; identity = [True]
        real_parse = o.parse_pair
        def parse(raw):
            pair = real_parse(raw)
            if pair[-1]['observed_cs'] >= 80000:
                if name == 'identity-lost-during-validation': identity[0] = False
                if name == 'deadline-during-validation': clock[0] = 851
            return pair
        o.parse_pair = parse
        if name == 'duplicate-attempt':
            (directory/'watchdog-samples.jsonl').write_text('preserve')
        def runner(argv, timeout, text):
            assert argv == ['ssh-fixture', o.QUERY] and 0 < timeout <= 12
            calls.append(argv)
            output = frame(clock[0])+frame(clock[0]+2)
            clock[0] += 2
            if name == 'stale-status': output = output.replace('feeding=1', 'feeding=0')
            if name == 'malformed': output = output.rstrip('\n')
            return SimpleNamespace(returncode=255 if name == 'ssh-failure' else 0,
                                   stdout=output, stderr='fixture')
        def sleep(seconds):
            assert 0 < seconds <= 30
            clock[0] += seconds
        args = (directory, lambda command: ['ssh-fixture', command],
                lambda: identity[0] and name != 'identity-changed', 201 if name == 'deadline' else 850)
        try:
            result = o.collect(*args, runner=runner, clock=lambda:clock[0], sleeper=sleep)
        except (RuntimeError, ValueError, FileExistsError):
            assert name != 'success', name
            if name == 'duplicate-attempt':
                assert not calls and (directory/'watchdog-samples.jsonl').read_text() == 'preserve'
        else:
            assert name == 'success' and result['accepted'], (name, result)
            assert result['span_cs'] >= 60000 and result['last_uptime_cs'] >= 72000
            assert result['countdown_pairs'] > 0 and len(calls) >= 20
            assert len((directory/'watchdog-samples.jsonl').read_text().splitlines()) == len(calls)
        o.parse_pair = real_parse
        checks.append(name)
print(json.dumps(dict(accepted=True, cases=checks, scope='actual collector; clock, USB identity and SSH boundary modeled')))
