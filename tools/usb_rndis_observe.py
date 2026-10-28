"""Attribute complete UART records for the bounded Shiba RNDIS boot."""
import re

TRIAL='mainline-usb-rndis-67'
RELEASE='7.3.0-rc7-shiba-rndis1'

def assess(raw):
    text=raw.decode(errors='replace')
    banner=re.search(r'^Linux version '+re.escape(RELEASE)+r'(?=\s|$)',text,re.M)
    if not banner:
        return dict(kernel_seen=False,accepted=False,rndis_traffic_proven=False)
    text=text[banner.start():]
    later=re.search(r'\nLinux version ',text)
    if later:
        text=text[:later.start()+1]
    pending_tail=bool(text[text.rfind('\n')+1:])
    # UART is newline framed. splitlines() would also accept VT/FF separators.
    complete=text[:text.rfind('\n')+1]
    lines=[l.removesuffix('\r') for l in complete.split('\n')]
    def matches(pattern):
        return [m for line in lines if (m:=re.fullmatch(pattern,line))]
    init=matches(r'SHIBA_MAINLINE_INIT_REACHED trial='+TRIAL+r' release='+re.escape(RELEASE))
    feed=matches(r'shiba-wdt-handoff: feed=1 uptime_ms=([0-9]{1,6}) before=([0-9a-f]{8}) after=([0-9a-f]{8}) deadline_ms=([0-9]{1,6})')
    feed_ok=False
    if len(feed)==1:
        up,before,after,deadline=feed[0].groups()
        feed_ok=(0<int(before,16)<int(after,16)<=0xffaf and
                 int(after,16)>=0xffaf-16 and 0<int(deadline)-int(up)<=60000)
    topologies=matches(r'shiba-usb-handoff: topology installed; inherited rails/repeater/HSI0 clocks; nominal ref=19200000; peripheral high-speed only')
    armed=matches(r'shiba-wdt-handoff: armed duration_ms=60000 interval_ms=5000; CL0 WTCNT writes only')
    topology=len(topologies)==1
    rndis_init=matches(r'SHIBA_USB_RNDIS_INIT trial='+TRIAL)
    bound=matches(r'SHIBA_RNDIS_BOUND trial='+TRIAL+r' udc=11210000\.usb')
    addresses=matches(r'SHIBA_RNDIS_ADDRESS trial='+TRIAL+r' netif=(usb[0-9]+) target=172\.16\.88\.2/30 host=172\.16\.88\.1')
    # Match usb_state_string(), including the two-word initial state.
    states=matches(r'SHIBA_RNDIS_STATE trial='+TRIAL+r' udc=(not attached|attached|powered|reconnecting|unauthenticated|default|addressed|configured|suspended|UNKNOWN) rx=([0-9]{1,20}) tx=([0-9]{1,20}) uptime=([0-9]{1,6}\.[0-9]{1,3})')
    counters_valid=all(int(m[2])<2**64 and int(m[3])<2**64 for m in states)
    configured=any(m[1]=='configured' and int(m[2])>0 and int(m[3])>0 for m in states)
    alive=matches(r'SHIBA_MAINLINE_ALIVE trial='+TRIAL+r' uptime=([0-9]{1,6}\.[0-9]{1,3})')
    http=matches(r'SHIBA_RNDIS_HTTP trial='+TRIAL+r' pid=[0-9]{1,7} proof=/proof\.txt port=8080')
    pings=matches(r'SHIBA_RNDIS_HOST_PING trial='+TRIAL+r' result=(pass|fail) uptime=[0-9]{1,6}\.[0-9]{1,3}')
    producers={'SHIBA_MAINLINE_INIT_REACHED':init,'SHIBA_USB_RNDIS_INIT':rndis_init,
               'SHIBA_RNDIS_BOUND':bound,'SHIBA_RNDIS_ADDRESS':addresses,
               'SHIBA_RNDIS_STATE':states,'SHIBA_MAINLINE_ALIVE':alive,
               'SHIBA_RNDIS_HTTP':http,'SHIBA_RNDIS_HOST_PING':pings}
    framing_failed=any(complete.count(stem)!=len(records) for stem,records in producers.items())
    framing_failed |= complete.count('SHIBA_RNDIS_') != sum(len(producers[k]) for k in producers if k.startswith('SHIBA_RNDIS_'))
    framing_failed |= complete.count('shiba-usb-handoff: topology installed') != len(topologies)
    framing_failed |= complete.count('shiba-wdt-handoff: armed') != len(armed)
    framing_failed |= len(re.findall(r'shiba-wdt-handoff: feed=1(?=\D|$)',complete)) != len(feed)
    failed=bool(re.search(r'Kernel panic|Oops:|BUG:|SMC failed|shiba-usb-handoff: topology refused|SHIBA_RNDIS_ERROR',text))
    failed |= framing_failed or not counters_valid
    ordered=False
    if len(init)==len(rndis_init)==len(bound)==len(addresses)==len(feed)==1 and topology and len(armed)==1:
        positions=[lines.index(m[0]) for m in [topologies[0],init[0],rndis_init[0],bound[0],addresses[0]]]
        ordered=(positions==sorted(positions) and lines.index(armed[0][0])<positions[1] and
                 lines.index(armed[0][0])<lines.index(feed[0][0]) and
                 all(lines.index(m[0])>positions[-1] for m in [*alive,*states]))
    accepted=(len(init)==1 and topology and len(armed)==1 and feed_ok and len(bound)==1 and
              len(rndis_init)==1 and len(addresses)==1 and configured and
              bool(alive) and len(http)<=1 and ordered and not failed and not pending_tail)
    return dict(kernel_seen=True,init=len(init)==1,topology=topology,first_watchdog_feed=feed_ok,
                bound=len(bound)==1,addressed=len(addresses)==1,configured_with_packets=configured,
                states=[dict(udc=m[1],rx=int(m[2]),tx=int(m[3]),uptime=float(m[4])) for m in states],
                heartbeat_count=len(alive),watchdog_armed=len(armed)==1,producer_order_valid=ordered,
                observation_failure=bool(failed),pending_tail=pending_tail,accepted=bool(accepted),
                rndis_traffic_proven=False,scope='Attributed UART only; host ICMP and exact HTTP proof required separately')

def capture_should_stop(result,elapsed):
    return (elapsed>=60 or (elapsed>=45 and result.get('accepted',False)) or
            result.get('observation_failure',False))
