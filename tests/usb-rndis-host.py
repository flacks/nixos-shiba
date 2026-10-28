"""Exercise USB parent/serial/MAC selection without touching host networking."""
from pathlib import Path
import importlib.util
import tempfile

source = Path(__file__).parents[1] / 'tools/shiba_rndis_host.py'
if source.exists():
    spec = importlib.util.spec_from_file_location('host', source)
    host = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(host)
    discover = host.find_interface
else:
    discover = lambda root: None
with tempfile.TemporaryDirectory(prefix='shiba-rndis-host-') as tmp:
    root = Path(tmp)
    net = root / 'class/net'
    net.mkdir(parents=True)
    def add(name, serial='shiba-rndis67', mac='02:67:00:00:00:01', vendor='1d6b'):
        iface = net / name
        iface.mkdir()
        (iface / 'address').write_text(mac+'\n')
        usb = root / 'devices' / name
        (usb / (name+':1.0')).mkdir(parents=True)
        for key,value in [('serial',serial),('idVendor',vendor),('idProduct','0104')]:
            (usb / key).write_text(value+'\n')
        (iface / 'device').symlink_to(usb / (name+':1.0'))
        return iface
    assert discover(net) is None
    wanted = add('usb-shiba')
    assert discover(net) == wanted, 'exact Shiba RNDIS interface was not selected'
    add('usb-decoy', serial='oneplus-other')
    assert discover(net) == wanted
    add('wrong-mac', mac='02:00:00:00:00:00')
    add('wrong-vendor', vendor='18d1')
    assert discover(net) == wanted
    add('duplicate')
    try:
        discover(net)
    except RuntimeError:
        pass
    else:
        raise AssertionError('ambiguous candidate interface accepted')
print('USB interface selection: absent, exact, three decoys and ambiguity pass; no network writes')
