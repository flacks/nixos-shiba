"""Parse a closed stage79 UART capture without any device or network access.

Records describe issued Linux writes and sampled counters. They do not prove
physical write acceptance, delivered clock rates or the instant of reset.
"""
import re

RELEASE = '7.3.0-rc7-shiba-watchdog-trace1'
VARIANT = 'mainline-watchdog-expiry-79'
DEVICE = 's3c2410-wdt 10060000.watchdog_cl0: '
UINT = r'(?:0|[1-9][0-9]*)'
PRINTK_PREFIX = r'(?:\[[ ]*[0-9]+\.[0-9]{6}\](?:\[[ ]*[TC][0-9]+\])?[ ])?'
SCHEMAS = {
    'SHIBA_WDT_PING_WRITE': [('boottime_ns',64),('sequence',64),('pid',31),('reload',32),('timeout',32),('max_hw_ms',32),('min_hw_ms',32),('active',1)],
    'SHIBA_WDT_SAMPLE': [('boottime_ns',64),('pid',31),('frequency',64),('control','hex'),('count',32),('timeleft',32),('valid',1)],
    'SHIBA_WDT_SOURCE_REFUSED': [('boottime_ns',64),('pid',31),('present',1),('frequency',64)],
    'SHIBA_WATCHDOG_OPEN': [('owner',1),('fd',32),('timeout',32),('nowayout',1),('timeleft',32),('deadline_cs',64)],
    'SHIBA_WATCHDOG_FEED': [('owner',1),('feeds',32),('uptime_cs',64),('before',32),('after',32)],
    'SHIBA_WATCHDOG_STOP': [('owner',1),('owned',1),('feeds',32),('reason','word')],
    'SHIBA_WATCHDOG_OBSERVE': [('owner',1),('owned',1),('feeding',1),('feeds',32),('sample',32),('uptime_cs',64),('timeleft',32)],
    'SHIBA_WATCHDOG_OBSERVE_ERROR': [('owner',1),('phase','word'),('samples',32)],
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def record(line):
    kernel = 'SHIBA_WDT' in line
    if kernel:
        line = re.sub('^'+PRINTK_PREFIX, '', line)
        require(line.startswith(DEVICE), 'Unexpected watchdog diagnostic producer')
        line = line[len(DEVICE):]
    tag = line.split(' ', 1)[0]
    require(tag in SCHEMAS, 'Unknown watchdog record')
    require(kernel == tag.startswith('SHIBA_WDT_'), 'Incorrect watchdog record framing')
    fields = SCHEMAS[tag]
    pattern = re.escape(tag)
    for name, kind in fields:
        value = '[0-9a-f]{8}' if kind == 'hex' else '[a-z]+(?:-[a-z]+)*' if kind == 'word' else UINT
        pattern += ' ' + name + '=(?P<' + name + '>' + value + ')'
    match = re.fullmatch(pattern, line)
    require(match is not None, 'Malformed watchdog record')
    result = {}
    for name, kind in fields:
        value = match[name]
        if kind != 'word':
            value = int(value, 16 if kind == 'hex' else 10)
            if isinstance(kind, int):
                require(value < 2**kind, 'Watchdog integer exceeds producer width')
        result[name] = value
    return tag, result


def parse(raw):
    require(isinstance(raw, bytes), 'UART capture must be bytes')
    split = raw.decode(errors='replace').split('\n')
    tail = split[-1]
    lines = [line.removesuffix('\r') for line in split[:-1]]
    banners = [i for i,line in enumerate(lines) if re.match('^'+PRINTK_PREFIX+'Linux version '+re.escape(RELEASE)+r'(?=[ ]|$)',line)]
    require(len(banners) == 1, 'Missing or repeated trace kernel')
    start = banners[0]
    end = next((i for i in range(start+1,len(lines)) if re.match('^'+PRINTK_PREFIX+'Linux version ',lines[i])),len(lines))
    require(not tail or end < len(lines), 'Incomplete trace window')
    lines = lines[start:end]
    variant = 'SHIBA_MAINLINE_VARIANT variant='+VARIANT
    init = 'SHIBA_MAINLINE_INIT_REACHED trial=mainline-ufs-read-only-71 release='+RELEASE
    for marker, expected in [('SHIBA_MAINLINE_VARIANT',variant),('SHIBA_MAINLINE_INIT_REACHED',init)]:
        require(sum(marker in line for line in lines) == 1 and lines.count(expected) == 1,'Ambiguous trace init identity')
    require(lines.index(variant) < lines.index(init),'Trace variant follows init')
    groups = {tag:[] for tag in SCHEMAS}
    positions = {tag:[] for tag in SCHEMAS}
    for index,line in enumerate(lines):
        if 'SHIBA_WDT' not in line and 'SHIBA_WATCHDOG' not in line:
            continue
        tag,item = record(line)
        groups[tag].append(item); positions[tag].append(index)
    opened = groups['SHIBA_WATCHDOG_OPEN']
    stopped = groups['SHIBA_WATCHDOG_STOP']
    require(len(opened) == len(stopped) == 1,'Missing or repeated owner/stop')
    opened, stopped = opened[0], stopped[0]
    require(all(opened[k] == v for k,v in dict(owner=1,fd=3,timeout=60,nowayout=1).items()) and
            55 <= opened['timeleft'] <= 60 and opened['deadline_cs'] >= 90000,'Invalid admitted owner')
    stop_at = positions['SHIBA_WATCHDOG_STOP'][0]
    open_at = positions['SHIBA_WATCHDOG_OPEN'][0]
    require(lines.index(init) < open_at < stop_at and stopped['owner'] == stopped['owned'] == 1,'Unowned or misordered stop')
    feeds = groups['SHIBA_WATCHDOG_FEED']
    require([f['feeds'] for f in feeds] == list(range(1,len(feeds)+1)) and stopped['feeds'] == len(feeds),'Missing or repeated userspace feed')
    for index,item in zip(positions['SHIBA_WATCHDOG_FEED'],feeds):
        require(open_at < index < stop_at and item['owner'] == 1 and item['uptime_cs'] < opened['deadline_cs'] and
                1 <= item['before'] <= 60 and 55 <= item['after'] <= 60 and
                (item['after'] >= 59 or item['after'] > item['before']),'Invalid userspace feed')
    require(all(a['uptime_cs'] <= b['uptime_cs'] for a,b in zip(feeds,feeds[1:])),'Userspace feed time regressed')
    pings = sorted(groups['SHIBA_WDT_PING_WRITE'],key=lambda item:item['sequence'])
    require([p['sequence'] for p in pings] == list(range(1,len(pings)+1)),'Missing or repeated issued ping')
    for item in pings:
        require(item['reload'] <= 65535 and item['timeout'] == 60 and item['max_hw_ms'] == 60000 and item['min_hw_ms'] == 0,'Unexpected ping policy')
    require(all(a['boottime_ns'] <= b['boottime_ns'] for a,b in zip(pings,pings[1:])),'Serialized ping timestamps regressed')
    samples = sorted(groups['SHIBA_WDT_SAMPLE'],key=lambda item:item['boottime_ns'])
    for item in samples:
        control = item['control']; count = item['count']
        valid = (control & ((1<<5)|1|4|(1<<20))) == 33 and count <= 65535
        left = count*(((control>>8)&255)+1)*(16<<((control>>3)&3))//24576000 if valid else 0
        require(item['frequency'] == 24576000 and item['valid'] == valid and item['timeleft'] == left,'Contradictory raw watchdog sample')
    refusals = groups['SHIBA_WDT_SOURCE_REFUSED']
    for item in refusals:
        require(item['frequency'] != 24576000 and (item['present'] or item['frequency'] == 0),'Contradictory refused source')
    observations = groups['SHIBA_WATCHDOG_OBSERVE']
    require(len(observations) <= 36 and [o['sample'] for o in observations] == list(range(1,len(observations)+1)),'Invalid post-stop observation sequence')
    for index,item in zip(positions['SHIBA_WATCHDOG_OBSERVE'],observations):
        require(index > stop_at and stopped['reason'] == 'deadline' and
                item['owner'] == item['owned'] == 1 and item['feeding'] == 0 and
                item['feeds'] == stopped['feeds'] and item['uptime_cs'] >= opened['deadline_cs'] and item['timeleft'] <= 60,'Invalid post-stop observation')
    require(all(a['uptime_cs'] <= b['uptime_cs'] for a,b in zip(observations,observations[1:])),'Observation time regressed')
    errors = groups['SHIBA_WATCHDOG_OBSERVE_ERROR']
    require(len(errors) <= 1,'Repeated latched observation error')
    if errors:
        error = errors[0]
        require(positions['SHIBA_WATCHDOG_OBSERVE_ERROR'][0] > max([stop_at,*positions['SHIBA_WATCHDOG_OBSERVE']]) and
                stopped['reason'] == 'deadline' and error['owner'] == 1 and error['samples'] == len(observations)+1 and
                error['samples'] <= 36 and error['phase'] in ('uptime','regression','class','read','value','emit'),'Invalid latched observation error')
    require(pings and samples,'Trace lacks issued ping or raw counter evidence')
    return dict(controlled_stop=stopped['reason']=='deadline',deadline_cs=opened['deadline_cs'],
                last_feed_uptime_cs=feeds[-1]['uptime_cs'] if feeds else None,
                pings=pings,samples=samples,source_refusals=refusals,observations=observations,observation_errors=errors,
                pid1_observation_reports_zero=any(o['timeleft']==0 for o in observations),
                valid_raw_zero_samples=[s for s in samples if s['valid'] and s['count']==0],
                zero_facts_correlated=False,
                scope='Issued-write and sampled-counter evidence; no timer accuracy or reset qualification')
