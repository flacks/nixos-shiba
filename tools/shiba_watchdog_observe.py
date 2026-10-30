"""Read-only watchdog observation, separate from feeding and device control."""
from pathlib import Path
import json
import os
import re
import time
from shiba_ufs_backup import run as process_run

RELEASE = '7.3.0-rc7-shiba-watchdog-observe1'
BEGIN = 'SHIBA_WATCHDOG_SAMPLE_BEGIN'
END = 'SHIBA_WATCHDOG_SAMPLE_END'
FIELDS = {'release', 'uptime', 'fd3', 'identity', 'nowayout', 'timeout', 'state',
          'timeleft', 'stable', 'owner_pid', 'owned', 'feeding', 'feeds',
          'uptime_cs', 'deadline_cs', 'timeleft_before', 'timeleft_after', 'reason'}

# These SSH children only read RAM/proc/sysfs. They cannot own or feed FD3.
QUERY = r'''set -eu
sample() {
    status_before=$(cat /run/watchdog/status)
    printf 'SHIBA_WATCHDOG_SAMPLE_BEGIN\nrelease=%s\nfd3=%s\n' "$(uname -r)" "$(readlink /proc/1/fd/3)"
    for field in identity nowayout timeout state timeleft; do
        printf '%s=%s\n' "$field" "$(cat /sys/class/watchdog/watchdog0/$field)"
    done
    read uptime idle </proc/uptime
    printf 'uptime=%s\n%s\n' "$uptime" "$status_before"
    status_after=$(cat /run/watchdog/status)
    if [ "$status_before" = "$status_after" ]; then stable=1; else stable=0; fi
    printf 'stable=%s\nSHIBA_WATCHDOG_SAMPLE_END\n' "$stable"
}
sample
sleep 2
sample'''


def integer(text):
    if not re.fullmatch(r'0|[1-9][0-9]{0,10}', text):
        raise ValueError('Malformed watchdog integer')
    return int(text)


def parse_pair(raw, *, release=None):
    release = RELEASE if release is None else release
    if not raw.endswith('\n') or any(c != '\n' and not 32 <= ord(c) <= 126 for c in raw):
        raise ValueError('Incomplete watchdog frame')
    frames = []; current = None
    for line in raw[:-1].split('\n'):
        if line == BEGIN and current is None:
            current = {}
        elif line == END and current is not None:
            if set(current) != FIELDS:
                raise ValueError('Watchdog frame has missing or extra fields')
            frames.append(current); current = None
        elif current is not None and '=' in line:
            key, value = line.split('=', 1)
            if key in current or key not in FIELDS:
                raise ValueError('Duplicate or unknown watchdog field')
            current[key] = value
        else:
            raise ValueError('Unframed watchdog observation')
    if current is not None or len(frames) != 2:
        raise ValueError('Expected two complete watchdog samples')
    for item in frames:
        for key, expected in dict(release=release, fd3='/dev/watchdog0',
                                  identity='S3C2410 Watchdog', state='active',
                                  reason='running').items():
            if item[key] != expected:
                raise ValueError('Unexpected watchdog '+key)
        if not re.fullmatch(r'(0|[1-9][0-9]{0,8})\.[0-9]{2}', item['uptime']):
            raise ValueError('Malformed observed uptime')
        sec, frac = item['uptime'].split('.')
        item['observed_cs'] = int(sec)*100+int(frac)
        for key in FIELDS - {'release', 'uptime', 'fd3', 'identity', 'state', 'reason'}:
            item[key] = integer(item[key])
        if any(item[key] != 1 for key in ['owner_pid', 'owned', 'feeding', 'nowayout']):
            raise ValueError('PID1 does not report active ownership')
        if (item['timeout'] != 60 or item['stable'] not in (0, 1) or
                not 1 <= item['timeleft'] <= 60 or
                not 0 <= item['timeleft_before'] <= 60 or
                not 55 <= item['timeleft_after'] <= 60):
            raise ValueError('Invalid class or timer value')
        if not (0 <= item['observed_cs']-item['uptime_cs'] <= 1500 and
                item['observed_cs'] < item['deadline_cs'] and
                0 <= item['deadline_cs']-90000 <= item['uptime_cs'] < item['deadline_cs']):
            raise ValueError('Stale or expired PID1 status')
        if item['timeleft_after'] < 59 and item['timeleft_after'] <= item['timeleft_before']:
            raise ValueError('Cached PID1 readback contradicts keepalive policy')
    return frames


def countdown_pair(first, second):
    elapsed = second['observed_cs']-first['observed_cs']
    if elapsed <= 0 or second['feeds'] < first['feeds'] or second['deadline_cs'] != first['deadline_cs']:
        raise ValueError('Watchdog observation regressed')
    if (not first['stable'] or not second['stable'] or first['observed_cs'] < 18000 or
            first['feeds'] != second['feeds'] or elapsed < 150):
        return False
    if second['timeleft'] >= first['timeleft']:
        raise ValueError('Counter did not decline without a recorded user feed')
    return True


def sustained(samples, countdown_seen):
    if len(samples) < 2:
        return False
    first, last = samples[0], samples[-1]
    return bool(countdown_seen and last['observed_cs'] >= 72000 and
                last['observed_cs']-first['observed_cs'] >= 60000 and
                last['feeds']-first['feeds'] >= 100)


def collect(artifacts, make_ssh, still_same, deadline, *, runner=process_run,
            clock=time.monotonic, sleeper=time.sleep):
    samples = []; countdowns = 0
    path = Path(artifacts)/'watchdog-samples.jsonl'
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as journal:
        # One bounded observation attempt. Never feeds, retries a failed SSH
        # command, launches a storage worker or interprets timeout as retirement.
        for index in range(28):
            remaining = deadline-clock()
            if remaining < 12 or not still_same():
                raise RuntimeError('Watchdog observation deadline or USB identity failed')
            response = runner(make_ssh(QUERY), timeout=min(12, remaining), text=True)
            record = dict(index=index, host_monotonic=clock(), exit=response.returncode,
                          stdout=response.stdout, stderr=response.stderr)
            journal.write(json.dumps(record)+'\n'); journal.flush()
            if response.returncode or clock() >= deadline or not still_same():
                raise RuntimeError('Watchdog SSH observation failed')
            pair = parse_pair(response.stdout)
            if samples:
                countdown_pair(samples[-1], pair[0])
            countdowns += int(countdown_pair(*pair))
            samples.extend(item for item in pair if item['stable'])
            if sustained(samples, countdowns > 0):
                if clock() >= deadline or not still_same():
                    raise RuntimeError('Watchdog final identity or deadline gate failed')
                return dict(accepted=True, samples=len(samples), countdown_pairs=countdowns,
                            first_uptime_cs=samples[0]['observed_cs'],
                            last_uptime_cs=samples[-1]['observed_cs'],
                            span_cs=samples[-1]['observed_cs']-samples[0]['observed_cs'],
                            feed_increase=samples[-1]['feeds']-samples[0]['feeds'],
                            scope='PID1 reports ownership; read-only timer and sustained SSH observations; expiry/recovery require separate UART evidence')
            if deadline-clock() <= 30:
                raise RuntimeError('Insufficient remaining sustained observation window')
            sleeper(30)
    raise RuntimeError('Bounded watchdog observation did not establish sustained ownership')
