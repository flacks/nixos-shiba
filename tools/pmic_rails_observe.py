#!/usr/bin/env python3
"""Assess four fixed PMIC rail reads and decode programmed selectors; no device I/O."""
import re

TRIAL = 'mainline-pmic-rails-57'
RELEASE = '7.3.0-rc7-shiba-pmicrails1'
PREFIX = 'shiba-pmic-rails: '
OFFSETS = (0x800, 0x1000, 0x1004, 0x1808, 0x20d4, 0x211c, 0x30c8)
REGS = (0x3d, 0x33, 0x32, 0x44)
COMMANDS = (0x003c013d, 0x003d0133, 0x003e0132, 0x003f0144)

def supported(s):
    return ((s[0] & 0x30000000) == 0x30000000 and s[1:4] == [1, 0, 0]
            and s[6] == 2 and all(v & (1 << 21) and
                (v & (1 << 20) or not v & (1 << 28)) for v in s[4:6]))


def decode(values):
    if len(values) != 4 or any(not isinstance(v, int) or not 0 <= v <= 255 for v in values):
        raise ValueError('Need four byte values')
    labels = ('disable-request', 'standby', 'PWREN_MIF', 'normal')
    rails = {}
    for name, value, mask, minimum, step, mode_value, shift in (
        ('ldo19', values[0], 0x3f, 1800000, 25000, values[0], 6),
        ('ldo9', values[1], 0x3f, 725000, 12500, values[1], 6),
        ('ldo8', values[2], 0x7f, 300000, 12500, values[3], 0)):
        selector, mode = value & mask, (mode_value >> shift) & 3
        rails[name] = dict(raw_voltage_control=value, raw_mode_control=mode_value,
            selector=selector, selector_microvolts=minimum+selector*step,
            requested_mode=mode, requested_mode_label=labels[mode])
    return rails


def batch(text):
    keys, samples, complete = [], [dict(transaction={}, request=[], response=[], routes={}, end={}) for _ in REGS], {}
    current_sample = None
    records = [line.removesuffix('\r') for line in text.split('\n') if line.startswith(PREFIX)]
    failure = text.count('shiba-pmic-rails') != len(records)
    for raw in records:
        line = raw[len(PREFIX):]
        start = re.fullmatch(r'sample=([0-3]) type=1 reg=([0-9a-f]{2})', line)
        status = re.fullmatch(r'transaction result=(-?[0-9]{1,5}) phase=([0-9]{1,2}) uptime_ms=([0-9]{1,6}) words=([0-4]) writes=([0-8]) published=([01]) doorbell=([01]) consumed=([01]) ack=([01]) mask=([0-9a-f]{8}) mask_after=([0-9a-f]{8}) status_after=([0-9a-f]{8})', line)
        packet = re.fullmatch(r'request=([0-9a-f]{8}(?:,[0-9a-f]{8}){3}) response=([0-9a-f]{8}(?:,[0-9a-f]{8}){3})', line)
        route = re.fullmatch(r'route offset=([0-9a-f]{4}) before=([0-9a-f]{8}) after=([0-9a-f]{8})', line)
        end = re.fullmatch(r'sample_complete sample=([0-3]) result=(-?[0-9]{1,5}) channel=2 speedy=0 type=1 reg=([0-9a-f]{2}) value_valid=([01]) value=([0-9a-f]{2}) firmware_return=([0-9a-f]{2})', line)
        finish = re.fullmatch(r'complete result=(-?[0-9]{1,5}) requested=([0-4]) attempted=([0-4]) completed=([0-4]) writes=([0-9]{1,2}); fixed rail reads, no retry', line)
        if start:
            current_sample = int(start[1])
            failure |= int(start[2], 16) != REGS[current_sample]
            key = (current_sample, 'sample')
        elif finish:
            complete = dict(zip(('result','requested','attempted','completed','writes'),map(int,finish.groups())))
            failure |= complete['result'] != 0
            key = ('batch',)
        elif current_sample is None:
            failure = True
            continue
        elif status:
            names = ('result','phase','uptime_ms','words','writes','published','doorbell','consumed','ack','mask','mask_after','status_after')
            tx = {k:int(v,16 if i>=9 else 10) for i,(k,v) in enumerate(zip(names,status.groups()))}
            samples[current_sample]['transaction'] = tx
            failure |= tx['result'] != 0 or tx['words'] != 4
            key = (current_sample,'tx')
        elif packet:
            samples[current_sample]['request'], samples[current_sample]['response'] = [[int(v,16) for v in group.split(',')] for group in packet.groups()]
            key = (current_sample,'packet')
        elif route:
            off, before, after = [int(v,16) for v in route.groups()]
            samples[current_sample]['routes'][off] = [before,after]
            key = (current_sample,'route',off)
        elif end:
            result = dict(result=int(end[2]),value_valid=int(end[4]),value=int(end[5],16),firmware_return=int(end[6],16))
            samples[current_sample]['end'] = result
            failure |= int(end[1]) != current_sample or int(end[3],16) != REGS[current_sample] or result['result'] != 0
            key = (current_sample,'end')
        else:
            failure = True
            continue
        failure |= key in keys
        keys.append(key)
    expected = []
    for i in range(4):
        expected += [(i,'sample'),(i,'tx'),(i,'packet')] + [(i,'route',o) for o in OFFSETS] + [(i,'end')]
    expected += [('batch',)]
    valid = keys == expected and not failure
    if valid:
        first = samples[0]
        baseline_mask = first['transaction']['mask']
        baseline_route = [first['routes'][o][0] for o in OFFSETS]
        first_ms, previous = first['transaction']['uptime_ms'], 0
        valid = complete == dict(result=0,requested=4,attempted=4,completed=4,writes=32) and supported(baseline_route)
        for i, sample in enumerate(samples):
            tx, request, response, end = (sample[k] for k in ('transaction','request','response','end'))
            valid &= (tx['phase']==9 and tx['writes']==8 and
                all(tx[k]==1 for k in ('published','doorbell','consumed','ack')) and
                tx['mask']==tx['mask_after']==baseline_mask and not tx['status_after'] & 4 and
                request[:3]==[COMMANDS[i],0,0] and
                previous<=tx['uptime_ms']<=request[3]<first_ms+250 and
                response[0]==request[0] and response[2:]==request[2:] and
                not response[1] & 0xffff00ff and end['result']==0 and
                end['value_valid']==1 and end['firmware_return']==0 and
                end['value']==(response[1]>>8)&0xff and
                all(sample['routes'][o]==[v,v] for o,v in zip(OFFSETS,baseline_route)))
            previous = request[3]
    values = [s['end'].get('value') for s in samples]
    return dict(capture_valid=bool(valid),observation_failure=bool(failure or (complete and not valid)),
        complete_result=complete.get('result'),samples=samples,batch_complete=complete,
        values=values,rails=decode(values) if valid else {})


def assess(raw):
    text = raw.decode(errors='replace')
    tail_pending = bool(text[text.rfind('\n')+1:].strip())
    text = text[:text.rfind('\n')+1]
    banner = re.search(r'^Linux version '+re.escape(RELEASE)+r'(?=\s|$)',text,re.M)
    if not banner:
        return dict(kernel_seen=False,accepted=False)
    text = text[banner.start():]
    result = batch(text)
    init_line = 'SHIBA_MAINLINE_INIT_REACHED trial='+TRIAL+' release='+RELEASE
    capture_line = 'SHIBA_PMIC_RAILS_INIT trial='+TRIAL
    init = len(re.findall('^'+re.escape(init_line)+r'\r?$',text,re.M))==1
    capture = len(re.findall('^'+re.escape(capture_line)+r'\r?$',text,re.M))==1
    marker_failure = (text.count('SHIBA_MAINLINE_INIT_REACHED')!=int(init) or
                      text.count('SHIBA_PMIC_RAILS_INIT')!=int(capture))
    heartbeat_matches = list(re.finditer(r'^SHIBA_MAINLINE_ALIVE trial='+TRIAL+r' uptime=([0-9]{1,6}(?:\.[0-9]{1,3})?)\r?$',text,re.M))
    heartbeats = [m.group(1) for m in heartbeat_matches]
    malformed = len(heartbeats)!=text.count('SHIBA_MAINLINE_ALIVE')
    ordered = (init and capture and text.find(PREFIX+'complete result=0 ')<text.find(init_line)<
               text.find(capture_line) and bool(heartbeat_matches) and
               text.find(capture_line)<heartbeat_matches[0].start())
    armed = re.findall(r'^shiba-wdt-handoff: armed duration_ms=60000 interval_ms=5000; CL0 WTCNT writes only\r?$',text,re.M)
    feed = re.findall(r'^shiba-wdt-handoff: feed=1 uptime_ms=([0-9]{1,6}) before=[0-9a-f]{8} after=0000ffaf deadline_ms=([0-9]{1,6})\r?$',text,re.M)
    feed_ok = (len(feed)==1 and int(feed[0][0])<int(feed[0][1]) and
               60000<=int(feed[0][1])<=120000)
    if feed_ok:
        feed_ok = len(armed)==1 and text.find('shiba-wdt-handoff: armed')<text.find('shiba-wdt-handoff: feed=1 ')
        tx_pos = text.find(PREFIX+'transaction ')
        if tx_pos>=0:
            feed_ok &= text.find('shiba-wdt-handoff: feed=1 ')<tx_pos
    times = []
    for sample in result['samples']:
        if 'uptime_ms' in sample['transaction']:
            times.append(sample['transaction']['uptime_ms'])
        if sample['request']:
            times.append(sample['request'][3])
    times_complete = len(times) == 8
    later_heartbeat = bool(feed_ok and times_complete and any(
        int(v.partition('.')[0])*1000+int((v.partition('.')[2]+'000')[:3]) >=
        max(int(feed[0][0]),*times) for v in heartbeats))
    watchdog_failure = (text.count('shiba-wdt-handoff: armed')!=len(armed) or len(armed)>1 or
        len(re.findall(r'shiba-wdt-handoff: feed=1(?![0-9])',text))!=len(feed) or len(feed)>1 or
        (bool(feed) and not feed_ok))
    panic = bool(re.search(r'Kernel panic|Internal error:|Unable to handle kernel|Oops:',text))
    reset = bool(re.search(r'APC Breadcrumbs|welcome to lk/MP|ABL start|\bBL[12]: |Booting Linux|Linux version ',text.split('\n',1)[-1]))
    handoff_failure = bool(re.search(r'shiba-wdt-handoff: (?:refused|stopped|expired)',text))
    result.update(kernel_seen=True,init=init,capture_init=capture,heartbeat_count=len(heartbeats),
        heartbeat_malformed=malformed,watchdog_armed=len(armed)==1,first_watchdog_feed=feed_ok,
        panic=panic,reset=reset,handoff_failure=handoff_failure,marker_failure=marker_failure,
        watchdog_record_failure=watchdog_failure,partial_tail_pending=tail_pending)
    result['accepted'] = bool(result['capture_valid'] and ordered and later_heartbeat and feed_ok and
        times_complete and all(int(feed[0][0])<=t<int(feed[0][1])-5000 for t in times) and
        not (malformed or panic or reset or handoff_failure or marker_failure or watchdog_failure or tail_pending))
    return result


def capture_should_stop(result,elapsed):
    return bool(result['accepted'] or any(result.get(key) for key in (
        'observation_failure','panic','reset','handoff_failure','heartbeat_malformed',
        'marker_failure','watchdog_record_failure')) or elapsed>=35)
