#!/usr/bin/env python3
"""Assess one bounded Shiba UART window; no device I/O or ownership inference."""
import re

TRIAL = 'mainline-mailbox-handoff-55'
RELEASE = '7.3.0-rc7-shiba-mboxobs1'
PREFIX = 'shiba-mailbox-handoff: '
OFFSETS = (0x800, 0x1000, 0x1004, 0x1808, 0x20d4, 0x211c, 0x30c8)


def supported(s):
    return ((s[0] & 0x30000000) == 0x30000000 and s[1:4] == [1, 0, 0]
            and s[6] == 2 and all(v & (1 << 21) and
                (v & (1 << 20) or not v & (1 << 28)) for v in s[4:6]))


def handoff(text):
    rows, states, keys = {}, {}, []
    record_lines = [line for line in text.splitlines() if line.startswith(PREFIX)]
    failure = text.count('shiba-mailbox-handoff') != len(record_lines)
    complete = None
    for line in text.splitlines():
        if not line.startswith(PREFIX):
            continue
        line = line[len(PREFIX):]
        status = re.fullmatch(r'sample=([01]) uptime_ms=([0-9]{1,6}) result=(-?[0-9]{1,5}) words=([0-4]) mask=([0-9a-f]{8}) raw=([0-9a-f]{8}) masked=([0-9a-f]{8}) mask_after=([0-9a-f]{8})', line)
        clock = re.fullmatch(r'sample=([01]) phase=(before|after) offset=([0-9a-f]{4}) value=([0-9a-f]{8})', line)
        end = re.fullmatch(r'complete result=(-?[0-9]{1,5}); sequential observations only; no writes or IRQ owner', line)
        if status:
            g = status.groups(); n = int(g[0]); key = ('s', n)
            rows[n] = dict(sample=n, uptime_ms=int(g[1]), result=int(g[2]), words=int(g[3]),
                           **{k:int(v,16) for k,v in zip(('mask','raw','masked','mask_after'),g[4:])})
            failure |= rows[n]['result'] != 0 or rows[n]['words'] != 4
        elif clock:
            n, phase, off, value = clock.groups(); key = ('c', int(n), phase, int(off,16))
            states[key] = int(value,16)
        elif end:
            key = ('end',); complete = int(end[1])
        else:
            failure = True; continue
        if key in keys:
            failure = True
        keys.append(key)
    expected = []
    for n in range(2):
        expected += [('s', n)] + [('c', n, phase, off) for phase in ('before','after') for off in OFFSETS]
    expected += [('end',)]
    valid = keys == expected and complete == 0 and not failure
    if valid:
        for n in range(2):
            before = [states[('c',n,'before',o)] for o in OFFSETS]
            after = [states[('c',n,'after',o)] for o in OFFSETS]
            valid &= rows[n]['result'] == 0 and rows[n]['words'] == 4 and before == after and supported(before)
        valid &= 100 <= rows[1]['uptime_ms'] - rows[0]['uptime_ms'] < 1000
    return dict(capture_valid=bool(valid), observation_failure=bool(failure or (complete is not None and not valid)),
                complete_result=complete, samples=[rows[n] for n in sorted(rows)],
                mask_stable_within_samples=bool(len(rows)==2 and all(r['mask']==r['mask_after'] for r in rows.values())),
                mask_stable_between_samples=bool(len(rows)==2 and rows[0]['mask']==rows[1]['mask']))


def assess(raw):
    text = raw.decode(errors='replace')
    tail_pending = bool(text[text.rfind('\n') + 1:].strip())
    text = text[:text.rfind('\n') + 1]
    banner = re.search(r'^Linux version ' + re.escape(RELEASE) + r'(?=\s|$)', text, re.M)
    if not banner:
        return dict(kernel_seen=False, accepted=False)
    text = text[banner.start():]
    result = handoff(text)
    init_line = 'SHIBA_MAINLINE_INIT_REACHED trial=' + TRIAL + ' release=' + RELEASE
    capture_line = 'SHIBA_MAILBOX_HANDOFF_INIT trial=' + TRIAL
    init = len(re.findall('^' + re.escape(init_line) + r'\r?$', text, re.M)) == 1
    capture = len(re.findall('^' + re.escape(capture_line) + r'\r?$', text, re.M)) == 1
    marker_failure = (text.count('SHIBA_MAINLINE_INIT_REACHED') != int(init) or
                      text.count('SHIBA_MAILBOX_HANDOFF_INIT') != int(capture))
    heartbeat_matches = list(re.finditer(r'^SHIBA_MAINLINE_ALIVE trial=' + TRIAL + r' uptime=([0-9]{1,6}(?:\.[0-9]{1,3})?)\r?$', text, re.M))
    heartbeats = [m.group(1) for m in heartbeat_matches]
    ordered = (init and capture and text.find(PREFIX + 'complete result=0;') < text.find(init_line) <
               text.find(capture_line) and bool(heartbeat_matches) and
               text.find(capture_line) < heartbeat_matches[0].start())
    malformed = len(heartbeats) != text.count('SHIBA_MAINLINE_ALIVE')
    armed = re.findall(r'^shiba-wdt-handoff: armed duration_ms=60000 interval_ms=5000; CL0 WTCNT writes only\r?$', text, re.M)
    feed = re.findall(r'^shiba-wdt-handoff: feed=1 uptime_ms=([0-9]{1,6}) before=[0-9a-f]{8} after=0000ffaf deadline_ms=([0-9]{1,6})\r?$', text, re.M)
    feed_ok = (len(feed) == 1 and int(feed[0][0]) < int(feed[0][1]) and
               60000 <= int(feed[0][1]) <= 120000)
    if feed_ok:
        feed_ok = len(armed) == 1 and text.find('shiba-wdt-handoff: armed') < text.find('shiba-wdt-handoff: feed=1 ')
        first_sample = text.find(PREFIX + 'sample=0 ')
        if first_sample >= 0:
            feed_ok &= text.find('shiba-wdt-handoff: feed=1 ') < first_sample
    # Later evidence can still be pending after a valid feed prefix. It gates
    # acceptance without turning that prefix into an error/early stop.
    later_heartbeat = bool(feed_ok and result['samples'] and any(
        int(value.partition('.')[0])*1000 + int((value.partition('.')[2]+'000')[:3]) >=
        max(int(feed[0][0]), result['samples'][-1]['uptime_ms']) for value in heartbeats))
    watchdog_failure = (text.count('shiba-wdt-handoff: armed') != len(armed) or len(armed) > 1 or
                        len(re.findall(r'shiba-wdt-handoff: feed=1(?![0-9])',text)) != len(feed) or
                        len(feed) > 1 or (bool(feed) and not feed_ok))
    panic = bool(re.search(r'Kernel panic|Internal error:|Unable to handle kernel|Oops:', text))
    reset = bool(re.search(r'APC Breadcrumbs|welcome to lk/MP|ABL start|\bBL[12]: |Booting Linux|Linux version ', text.split('\n',1)[-1]))
    handoff_failure = bool(re.search(r'shiba-wdt-handoff: (?:refused|stopped|expired)', text))
    result.update(kernel_seen=True, init=init, capture_init=capture, heartbeat_count=len(heartbeats),
                  heartbeat_malformed=malformed, watchdog_armed=len(armed)==1, first_watchdog_feed=feed_ok,
                  panic=panic, reset=reset, handoff_failure=handoff_failure, marker_failure=marker_failure,
                  watchdog_record_failure=watchdog_failure, partial_tail_pending=tail_pending)
    result['accepted'] = bool(result['capture_valid'] and ordered and later_heartbeat and
                              len(armed)==1 and feed_ok and all(int(feed[0][0]) <= s['uptime_ms'] < int(feed[0][1])-5000 for s in result['samples']) and not (malformed or panic or reset or handoff_failure or
                              marker_failure or watchdog_failure or tail_pending))
    return result


def capture_should_stop(result, elapsed):
    return bool(result['accepted'] or any(result.get(key) for key in (
        'observation_failure','panic','reset','handoff_failure','heartbeat_malformed',
        'marker_failure','watchdog_record_failure')) or elapsed >= 35)
