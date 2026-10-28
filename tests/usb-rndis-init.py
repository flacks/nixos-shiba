"""Run the real gadget setup function on a disposable configfs boundary model."""
from pathlib import Path
import subprocess
import tempfile

script = Path(__file__).parents[1] / 'tools/usb-rndis-init.sh'
if script.exists():
    raw = script.read_text()
    setup = raw.split('# SETUP_BEGIN\n', 1)[1].split('# SETUP_END', 1)[0]
else:
    setup = 'setup_rndis() { return 0; }\n'
with tempfile.TemporaryDirectory(prefix='shiba-rndis-init-') as tmp:
    root = Path(tmp)
    command = 'bb() { command "$@"; }\n' + setup + '\nsetup_rndis "$1" "$2"\n'
    good = root / 'good'
    result = subprocess.run(['bash', '-c', command, 'setup-test', str(good), '11210000.usb'], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    gadget = good / 'usb_gadget/shiba'
    assert (gadget / 'UDC').exists(), 'RNDIS gadget never bound'
    assert (gadget / 'UDC').read_text().strip() == '11210000.usb'
    assert (gadget / 'functions/rndis.usb0/host_addr').read_text().strip() == '02:67:00:00:00:01'
    assert (gadget / 'functions/rndis.usb0/dev_addr').read_text().strip() == '02:67:00:00:00:02'
    assert (gadget / 'configs/c.1/rndis.usb0').resolve() == gadget / 'functions/rndis.usb0'
    assert (gadget / 'strings/0x409/serialnumber').read_text().strip() == 'shiba-rndis67'
    bad = root / 'wrong-controller'
    result = subprocess.run(['bash', '-c', command, 'setup-test', str(bad), 'other.usb'], capture_output=True)
    assert result.returncode != 0 and not bad.exists()
    broken = root / 'broken'
    (broken / 'usb_gadget/shiba').mkdir(parents=True)
    (broken / 'usb_gadget/shiba/functions').write_text('force directory failure')
    result = subprocess.run(['bash', '-c', command, 'setup-test', str(broken), '11210000.usb'], capture_output=True)
    assert result.returncode != 0 and not (broken / 'usb_gadget/shiba/UDC').exists()
print('RNDIS setup success, wrong-controller rejection and pre-bind failure pass; configfs modeled')
