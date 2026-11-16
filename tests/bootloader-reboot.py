"""Bounded actual-instruction ABL consumer controls using the public signed bundle."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import sys
import tempfile
from unittest.mock import patch

sys.dont_write_bytecode = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bootloader', type=Path, required=True)
    parser.add_argument('--evidence', type=Path)
    args = parser.parse_args()
    if args.evidence and args.evidence.exists():
        raise FileExistsError('Evidence output already exists')
    root = Path(__file__).resolve().parents[1]
    source = root / 'tools/shiba_bootloader_reboot.py'
    report = {'kind': 'shiba-bootloader-reboot-host-controls-v1', 'passed': False,
              'hardware_proven': False, 'retention_proven': False, 'controls': 0}
    try:
        assert source.is_file(), 'Bounded actual ABL consumer replay is not implemented'
        sys.path.insert(0, str(root / 'tools'))
        spec = importlib.util.spec_from_file_location('shiba_bootloader_reboot', source)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        abl = module.load_abl(args.bootloader)
        result = module.replay(abl, pmu=0xfc, rsbm=0, reset_word=1, operations=('read',))
        assert result['operations'][0]['value'] == 0xfc
        assert result['final_pmu'] == 0xfc and result['final_rsbm'] == 0
        report.update(controls=1, first_control=result)
        result = module.replay(abl, pmu=0xfc, rsbm=0, reset_word=1, operations=('main_route',))
        assert result['operations'][0]['route'] == 'fastboot-latched'
        assert result['operations'][0]['classified_mode'] == 1
        assert result['final_pmu'] == 0 and result['final_rsbm'] == 0x80000000
        report.update(controls=2, main_control=result)
        controls = 2
        matrix = []
        for pmu in (0, 0xfc, 0x10000fc):
            for rsbm in (0x800000fc, 0x80000000, 0xfc):
                for reset_word in (0, 1, 0x80, 2):
                    result = module.replay(abl, pmu=pmu, rsbm=rsbm, reset_word=reset_word)
                    imported = bool(rsbm & 0x80000000) and not reset_word & 0x81
                    expected = rsbm & 0x7fffffff if imported else pmu
                    assert result['operations'][0]['value'] == expected
                    assert result['final_pmu'] == expected
                    assert result['final_rsbm'] == rsbm & 0x7fffffff
                    writes = [item for item in result['events'] if item['kind'] == 'synthetic_smc_write']
                    assert len(writes) == int(imported)
                    assert result['hardware_proven'] is result['retention_proven'] is False
                    matrix.append({'pmu': pmu, 'rsbm': rsbm, 'reset_word': reset_word, 'result': expected})
                    controls += 1
        classes = {0xf9: 4, 0xfa: 2, 0xfb: 0, 0xfc: 1, 0xfd: 0, 0xfe: 0, 0xff: 3,
                   0: 0, 0x10000fc: 0, 0xffffffff: 0}
        for mode, expected in classes.items():
            result = module.replay(abl, pmu=mode, rsbm=0, reset_word=1, operations=('classify',))
            assert result['operations'][0]['value'] == expected
            controls += 1
        for mode in (0, 0xfc, 0xff, 0x10000fc, 0xfffffffc):
            result = module.replay(abl, pmu=mode, rsbm=0, reset_word=1,
                                   operations=('compare_bootloader',))
            assert result['operations'][0]['full_word_equal_fc'] == (mode == 0xfc)
            controls += 1
        for mode in (0, 0xfc, 0xff, 0x10000fc):
            result = module.replay(abl, pmu=mode, rsbm=0, reset_word=1, operations=('main_route',))
            assert result['operations'][0]['route'] == ('fastboot-latched' if mode == 0xfc else 'other-route')
            assert result['final_pmu'] == 0 and result['final_rsbm'] == 0x80000000
            assert [item['kind'] for item in result['events']][-2:] == ['synthetic_rsbm_write', 'synthetic_smc_write']
            controls += 1
        result = module.replay(abl, pmu=0, rsbm=0x800000fc, reset_word=0, operations=('read', 'read'))
        assert [item['value'] for item in result['operations']] == [0xfc, 0xfc]
        assert len([item for item in result['events'] if item['kind'] == 'synthetic_rsbm_read']) == 1
        controls += 1
        for operation, expected in (('set_bootloader', 0xfc), ('set_normal', 0)):
            result = module.replay(abl, pmu=0xff, rsbm=0, reset_word=1, operations=(operation,))
            assert result['final_pmu'] == expected and result['final_rsbm'] == expected | 0x80000000
            assert [item['kind'] for item in result['events']] == ['synthetic_rsbm_write', 'synthetic_smc_write']
            controls += 1
        result = module.replay(abl, pmu=0xfc, rsbm=0, reset_word=1, operations=('main_route',), smc_status=1)
        assert result['operations'][0]['route'] == 'fastboot-latched'
        assert result['final_pmu'] == 0xfc and result['final_rsbm'] == 0x80000000
        assert any(item['kind'] == 'synthetic_error_log' for item in result['events'])
        controls += 1
        result = module.replay(abl, pmu=0xff, rsbm=0, reset_word=1,
                               operations=('set_bootloader',), rsbm_write_status=1)
        assert result['final_pmu'] == 0xfc and result['final_rsbm'] == 0
        controls += 1
        result = module.replay(abl, pmu=0xff, rsbm=0x800000fc, reset_word=0, rsbm_read_status=1)
        assert result['final_pmu'] == 0xff and result['final_rsbm'] == 0x800000fc
        assert result['first_call_flag'] == 1
        controls += 1
        # Independently decode the actual direct branch immediates from words.
        for pc, destination in ((0xcc44, 0x5550), (0xcc50, 0x15304), (0xcc74, 0x54d8),
                                (0xccec, 0x54d8), (0xccfc, 0x14ebc), (0x1252c, 0xcc04),
                                (0x1250c, 0xccb4), (0x1c02c, 0x12514), (0x1c094, 0x124b8)):
            word = struct.unpack_from('<I', abl, pc)[0]
            assert word & 0x7c000000 == 0x14000000
            immediate = word & 0x3ffffff
            if immediate & 0x2000000:
                immediate -= 0x4000000
            assert pc + immediate * 4 == destination
            controls += 1
        refused = []
        def refusal(name, function):
            nonlocal controls
            try:
                function()
            except ValueError:
                refused.append(name)
                controls += 1
            else:
                raise AssertionError('Missing refusal: ' + name)
        def run(**kwargs):
            values = {'pmu': 0xfc, 'rsbm': 0, 'reset_word': 1}
            values.update(kwargs)
            return module.replay(abl, **values)
        # Fastbootd/rescue require an additional BCB-command path outside the
        # chosen bootloader consumer. Refuse rather than invent its behavior.
        refusal('unmodeled fastbootd BCB path', lambda: run(pmu=0xfa, operations=('main_route',)))
        refusal('unmodeled rescue BCB path', lambda: run(pmu=0xf9, operations=('main_route',)))
        for name, values in (
            ('negative input', {'pmu': -1}), ('boolean input', {'reset_word': True}),
            ('oversized input', {'rsbm': 1 << 32}), ('unknown operation', {'operations': ('reset',)}),
            ('mutable operation list', {'operations': ['read']}), ('empty operations', {'operations': ()}),
            ('too many operations', {'operations': ('read',) * 9}),
            ('instruction budget exceeded', {'instruction_limit': 1}),
            ('oversized instruction budget', {'instruction_limit': 1025}),
        ):
            refusal(name, lambda values=values: run(**values))
        changed = bytearray(abl)
        changed[0x1247c] ^= 1
        refusal('mutated actual comparison instruction', lambda: module.replay(bytes(changed), pmu=0xfc, rsbm=0, reset_word=1))
        refusal('mutable image input', lambda: module.replay(bytearray(abl), pmu=0xfc, rsbm=0, reset_word=1))
        with patch.object(module, 'RANGES', ((0xcc04, 0xcc08),)):
            refusal('execution outside selected code windows', run)
        with tempfile.TemporaryDirectory(prefix='shiba-bootloader-replay-') as temporary:
            folder = Path(temporary)
            small = folder / 'small.bin'
            small.write_bytes(b'FBPK')
            refusal('wrong bundle size', lambda: module.load_abl(small))
            link = folder / 'bundle-link'
            link.symlink_to(args.bootloader.resolve())
            refusal('symlink input', lambda: module.load_abl(link))
            bundle = bytearray(args.bootloader.read_bytes())
            bundle[-1] ^= 1
            changed_bundle = folder / 'changed.bin'
            changed_bundle.write_bytes(bundle)
            refusal('same-size changed public bundle', lambda: module.load_abl(changed_bundle))
        manifest = module.describe(abl)
        assert manifest['hardware_proven'] is manifest['retention_proven'] is False
        assert manifest['abl']['bundle_offset'] == 615424 and manifest['abl']['bytes'] == 1855488
        assert manifest['mapping']['pmu_direct_read_alias'] == 0xffffffff15460810
        report.update(passed=True, controls=controls, precedence_cases=matrix,
                      refusal_controls=refused, consumer=manifest)
    except (AssertionError, ValueError) as error:
        report['failure'] = str(error)
    report['source_files'] = {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
                              for path in (Path(__file__), source, root / 'tools/acpm_firmware_routing.py') if path.exists()}
    if args.evidence:
        with args.evidence.open('x') as stream:
            json.dump(report, stream, indent=2, sort_keys=True)
            stream.write('\n')
    print(json.dumps(report, sort_keys=True))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
