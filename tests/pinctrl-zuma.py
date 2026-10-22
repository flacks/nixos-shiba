"""Compare the kernel tables with the pinned Google bank map and stock DT pins.

Usage: python3 tests/pinctrl-zuma.py /path/to/linux [--self-test]
No phone access. The fixture contains only pinctrl data, not chosen/identifiers.
"""
import json
from pathlib import Path
import re
import sys

FIXTURE = json.loads((Path(__file__).parent / 'fixtures/zuma-pinctrl.json').read_text())


def check(text):
    banks = []
    for group, body in re.findall(r'zuma_pin_(\w+)\[\] = \{(.*?)\n\};', text, re.S):
        for kind, pins, offset, name, irq, flt in re.findall(
                r'GS101_PIN_BANK_EINT([GW])\((\d+), (0x[0-9a-f]+), "(\w+)", '
                r'(0x[0-9a-f]+), (0x[0-9a-f]+)\)', body):
            banks.append(dict(group=group, name=name, pins=int(pins),
                              offset=int(offset, 16), irq_offset=int(irq, 16),
                              filter_offset=int(flt, 16), kind=kind))
    assert banks == FIXTURE['banks'], 'bank map differs from pinned Google source'
    ctrl = re.search(r'zuma_pin_ctrl\[\] __initconst = \{(.*?)\n\};', text, re.S)
    assert ctrl, 'Zuma controller table missing'
    order = re.findall(r'\.pin_banks\s*= zuma_pin_(\w+)', ctrl[1])
    assert order == FIXTURE['controller_order'], 'firmware alias order mismatch'
    entries = re.findall(r'\{([^{}]+)\}', ctrl[1])
    assert len(entries) == 13
    for alias, entry in enumerate(entries):
        assert '.suspend' not in entry and '.resume' not in entry
        assert '.retention_data' not in entry
        assert ('zuma_eint_wkup_init' in entry) == (alias < 3)
        assert ('exynos_eint_gpio_init' in entry) == (alias >= 8)
    names = {(order.index(b['group']), b['name']): b for b in banks}
    unresolved = []
    for group in FIXTURE['stock_pin_groups']:
        if any((group['alias'], pin.rsplit('-', 1)[0]) not in names
               or int(pin.rsplit('-', 1)[1]) >= names[group['alias'], pin.rsplit('-', 1)[0]]['pins']
               for pin in group['pins']):
            unresolved.append(group)
            continue
        for pin in group['pins']:
            name, index = pin.rsplit('-', 1)
            bank = names[group['alias'], name]
            assert 0 <= int(index) < bank['pins'], f'invalid stock pin {pin}'
    assert unresolved == FIXTURE['unresolved_stock_groups'], 'new unresolved stock group'
    for b in banks:
        assert b['offset'] + 0x18 <= 0x1000
        assert 0x800 + b['filter_offset'] + ((b['pins'] + 3) // 4) * 4 <= 0x900
    return len(banks)


def main():
    kernel = Path(sys.argv[1])
    source = (kernel / 'drivers/pinctrl/samsung/pinctrl-exynos-arm64.c').read_text()
    count = check(source)
    if '--self-test' in sys.argv:
        mutations = [
            source.replace('8, 0x40, "gpp21", 0x08, 0x0c', '4, 0x20, "gpp21", 0x08, 0x0c'),
            source.replace('2, 0x200, "gpp17", 0x40, 0x44', '2, 0x220, "gpp17", 0x40, 0x44'),
            source.replace('.pin_banks\t= zuma_pin_peric1', '.pin_banks\t= zuma_pin_peric0'),
            source.replace('.eint_wkup_init = zuma_eint_wkup_init', '.eint_wkup_init = exynos_eint_wkup_init'),
        ]
        for changed in mutations:
            assert changed != source
            try:
                check(changed)
            except AssertionError:
                pass
            else:
                raise AssertionError('bad table accepted')
        print('Four wrong-layout/alias/IRQ-policy mutations rejected.')
    print(f'{count} banks, 13 aliases, {len(FIXTURE["stock_pin_groups"])} stock pin groups audited (two known invalid stock groups).')


if __name__ == '__main__':
    main()
