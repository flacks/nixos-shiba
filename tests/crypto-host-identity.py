"""Qualify shared host helpers with the crypto image's distinct UART/USB identity."""
from pathlib import Path
import base64
import importlib.util
import sys
import tempfile

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'tools'))
spec=importlib.util.spec_from_file_location('crypto_host_identity',root/'tools/shiba_watchdog_host.py')
h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)
release='7.3.0-rc7-shiba-crypto-ram1'
trial=variant='mainline-ram-crypto-80'
blob=b'\0\0\0\x0bssh-ed25519\0\0\0\x20'+b'X'*32
key='ssh-ed25519 '+base64.b64encode(blob).decode()
raw=(f'Linux version {release} (fixture)\nSHIBA_MAINLINE_VARIANT variant={variant}\n'
     f'SHIBA_MAINLINE_INIT_REACHED trial={trial} release={release}\n'
     f'SHIBA_DEBUG_SSH_HOST_KEY trial={trial} key={key} root@fixture\n').encode()
assert h.uart_host_key(raw,release=release,trial=trial,variant=variant)==key
assert h.uart_host_key(raw) is None, 'The legacy profile must not authenticate the crypto profile'
for changed in [raw.replace(trial.encode(),b'wrong'),raw.replace(b'ssh-ed25519 ',b'ssh-rsa '),raw+raw]:
    try: result=h.uart_host_key(changed,release=release,trial=trial,variant=variant)
    except (RuntimeError,ValueError): continue
    assert result is None, 'Wrong/ambiguous crypto UART identity accepted'
args=h.ssh_command(root,'true',alias=variant)
assert 'HostKeyAlias='+variant in args and 'StrictHostKeyChecking=yes' in args
assert 'ForwardAgent=no' in args and 'ClearAllForwardings=yes' in args
with tempfile.TemporaryDirectory(prefix='shiba-crypto-usb-') as temporary:
    tree=Path(temporary);dev=tree/'usb';dev.mkdir();net=tree/'net';net.mkdir()
    for key_name,value in [('idVendor','1d6b'),('idProduct','0104'),('serial','shiba-crypto80')]:
        (dev/key_name).write_text(value+'\n')
    iface=net/'usb0';iface.mkdir();(iface/'address').write_text(h.MAC+'\n');(iface/'device').symlink_to(dev)
    assert h.find_interface(net,serial='shiba-crypto80')==iface
    assert h.find_interface(net) is None
print('Crypto host UART/SSH/USB profile identity checks passed')
