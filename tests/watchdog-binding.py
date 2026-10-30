"""Validate normal CL0 instances with the actual processed DT schema."""
from copy import deepcopy
from pathlib import Path
import sys

import dtschema
import yaml

folder = Path(sys.argv[1]) / 'Documentation/devicetree/bindings/watchdog'
schema = folder / 'samsung-wdt.yaml'
document = yaml.safe_load(schema.read_text())
assert 'google,zuma-wdt' in document['properties']['compatible']['oneOf'][0]['enum']
validator = dtschema.DTValidator([str(schema), str(folder / 'watchdog.yaml')])
node = {
    '$nodename': ['watchdog@10060000'], 'compatible': ['google,zuma-wdt'],
    'reg': [[0, 0x10060000, 0x100]], 'clocks': [[46, 1253], [46, 1]],
    'clock-names': ['watchdog', 'watchdog_src'], 'interrupts': [[0, 767, 4, 0]],
    'samsung,cluster-index': 0, 'samsung,syscon-phandle': [[101]], 'timeout-sec': [60],
}

def errors(instance):
    return list(validator.iter_errors(instance, filter=['samsung-wdt.yaml']))

assert not errors(node), [e.message for e in errors(node)]
cases = [
    ('CL1 index', {'samsung,cluster-index': 1}, []),
    ('missing index', {}, ['samsung,cluster-index']),
    ('missing PMU', {}, ['samsung,syscon-phandle']),
    ('missing source clock', {'clocks': [[46, 1253]]}, []),
    ('missing source name', {'clock-names': ['watchdog']}, []),
    ('swapped names', {'clock-names': ['watchdog_src', 'watchdog']}, []),
    ('vendor index', {'index': [0]}, []),
    ('vendor FIQ', {'enable-cl0-fiq': True}, []),
]
for name, updates, removed in cases:
    instance = deepcopy(node); instance.update(updates)
    for prop in removed:
        del instance[prop]
    assert errors(instance), name
print(f'actual CL0 binding: valid node and {len(cases)} invalid clock/PMU/index/vendor-property controls passed')
