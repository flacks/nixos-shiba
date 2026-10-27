#!/usr/bin/env python3
"""Assess a bounded PMIC-ID canary transcript; no device I/O."""
import re

TRIAL = 'mainline-pmic-id-56'
RELEASE = '7.3.0-rc7-shiba-pmicid1'
PREFIX = 'shiba-pmic-id: '
OFFSETS = (0x800, 0x1000, 0x1004, 0x1808, 0x20d4, 0x211c, 0x30c8)


def supported(s):
    return ((s[0] & 0x30000000) == 0x30000000 and s[1:4] == [1, 0, 0]
            and s[6] == 2 and all(v & (1 << 21) and
                (v & (1 << 20) or not v & (1 << 28)) for v in s[4:6]))


def transaction(text):
    keys, routes, tx, request, response, complete = [], {}, {}, [], [], {}
    records = [line for line in text.splitlines() if line.startswith(PREFIX)]
    failure = text.count('shiba-pmic-id') != len(records)
    for raw in records:
        line = raw[len(PREFIX):]
        status = re.fullmatch(r'transaction result=(-?[0-9]{1,5}) phase=([0-9]{1,2}) uptime_ms=([0-9]{1,6}) words=([0-4]) writes=([0-8]) published=([01]) doorbell=([01]) consumed=([01]) ack=([01]) mask=([0-9a-f]{8}) mask_after=([0-9a-f]{8}) status_after=([0-9a-f]{8})', line)
        packet = re.fullmatch(r'request=([0-9a-f]{8}(?:,[0-9a-f]{8}){3}) response=([0-9a-f]{8}(?:,[0-9a-f]{8}){3})', line)
        route = re.fullmatch(r'route offset=([0-9a-f]{4}) before=([0-9a-f]{8}) after=([0-9a-f]{8})', line)
        end = re.fullmatch(r'complete result=(-?[0-9]{1,5}) channel=2 speedy=0 type=0 reg=0b value_valid=([01]) value=([0-9a-f]{2}) firmware_return=([0-9a-f]{2}); one request, no retry', line)
        if status:
            names = ('result','phase','uptime_ms','words','writes','published','doorbell','consumed','ack','mask','mask_after','status_after')
            tx = {k:int(v,16 if i>=9 else 10) for i,(k,v) in enumerate(zip(names,status.groups()))}
            failure |= tx['result'] != 0 or tx['words'] != 4
            key = ('tx',)
        elif packet:
            request, response = [[int(v,16) for v in group.split(',')] for group in packet.groups()]
            key = ('packet',)
        elif route:
            off, before, after = [int(v,16) for v in route.groups()]
            routes[off] = [before,after]
            key = ('route',off)
        elif end:
            complete = dict(result=int(end[1]),value_valid=int(end[2]),value=int(end[3],16),firmware_return=int(end[4],16))
            key = ('end',)
        else:
            failure = True
            continue
        failure |= key in keys
        keys.append(key)
    expected = [('tx',),('packet',)] + [('route',o) for o in OFFSETS] + [('end',)]
    valid = keys == expected and not failure
    if valid:
        valid = (tx['phase']==9 and tx['writes']==8 and
                 all(tx[k]==1 for k in ('published','doorbell','consumed','ack')) and
                 tx['mask']==tx['mask_after'] and not tx['status_after'] & 4 and
                 request[:3]==[0x3f000b,0,0] and
                 tx['uptime_ms'] <= request[3] < tx['uptime_ms']+250 and
                 response[0]==request[0] and response[2:]==request[2:] and
                 not response[1] & 0xffff00ff and complete['result']==0 and
                 complete['value_valid']==1 and complete['firmware_return']==0 and
                 complete['value']==(response[1]>>8)&0xff and
                 all(before==after for before,after in routes.values()) and
                 supported([routes[o][0] for o in OFFSETS]))
    return dict(capture_valid=bool(valid),observation_failure=bool(failure or (complete and not valid)),
                complete_result=complete.get('result'),transaction=tx,request=request,
                response=response,value=complete.get('value'))


def assess(raw):
    text = raw.decode(errors='replace')
    tail_pending = bool(text[text.rfind('\n')+1:].strip())
    text = text[:text.rfind('\n')+1]
    banner = re.search(r'^Linux version '+re.escape(RELEASE)+r'(?=\s|$)',text,re.M)
    if not banner:
        return dict(kernel_seen=False,accepted=False)
    text = text[banner.start():]
    result = transaction(text)
    init_line = 'SHIBA_MAINLINE_INIT_REACHED trial='+TRIAL+' release='+RELEASE
    capture_line = 'SHIBA_PMIC_ID_INIT trial='+TRIAL
    init = len(re.findall('^'+re.escape(init_line)+r'\r?$',text,re.M))==1
    capture = len(re.findall('^'+re.escape(capture_line)+r'\r?$',text,re.M))==1
    marker_failure = (text.count('SHIBA_MAINLINE_INIT_REACHED')!=int(init) or
                      text.count('SHIBA_PMIC_ID_INIT')!=int(capture))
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
    tx = result['transaction']
    tx_time = tx.get('uptime_ms')
    request_time = result['request'][3] if result['request'] else None
    later_heartbeat = bool(feed_ok and tx_time is not None and request_time is not None and any(
        int(v.partition('.')[0])*1000+int((v.partition('.')[2]+'000')[:3])>=
        max(int(feed[0][0]),tx_time,request_time) for v in heartbeats))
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
        int(feed[0][0])<=tx_time<int(feed[0][1])-5000 and
        request_time<int(feed[0][1])-5000 and
        not (malformed or panic or reset or handoff_failure or marker_failure or watchdog_failure or tail_pending))
    return result


def capture_should_stop(result,elapsed):
    return bool(result['accepted'] or any(result.get(key) for key in (
        'observation_failure','panic','reset','handoff_failure','heartbeat_malformed',
        'marker_failure','watchdog_record_failure')) or elapsed>=35)
