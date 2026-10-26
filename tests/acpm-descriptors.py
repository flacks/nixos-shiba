"""UART framing checks; synthetic words are not claims about firmware ownership."""
from pathlib import Path
import importlib.util
import unittest

path = Path(__file__).parents[1] / 'tools/acpm-descriptors.py'
spec = importlib.util.spec_from_file_location('acpm_descriptors', path)
decoder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(decoder)


def fixture(counts=(1, 1), tables=(0x100, 0x100)):
    lines = []
    for sample, count in enumerate(counts):
        lines.append(f'sample={sample} uptime_ms={1000 + sample * 100} table={tables[sample]:08x} count={count} result=0')
        for descriptor in range(count):
            for word in (0, 6, 12):
                values = ','.join(f'{descriptor * 18 + word + i:08x}' for i in range(6))
                lines.append(f'sample={sample} descriptor={descriptor} word={word} values={values}')
    lines.append(f'complete samples=2 channels={counts[0]},{counts[1]}; no queue or indirect offsets followed')
    return ''.join(f'[    1.0] shiba-acpm-snapshot: {line}\r\n' for line in lines)


class Framing(unittest.TestCase):
    def assess(self, text):
        return decoder.assess_acpm(text)

    def test_valid_and_abi_decode(self):
        result = self.assess(fixture())
        self.assertTrue(result['acpm_valid'])
        self.assertFalse(result['acpm_failure'])
        self.assertEqual(result['samples'][0]['descriptors'][0]['qlen'], 13)
        self.assertEqual(result['samples'][0]['descriptors'][0]['mlen'], 14)
        self.assertTrue(result['tables_equal'])

    def test_zero_max_and_changed_tables(self):
        for counts, tables in [((0, 0), (0x100, 0x100)), ((16, 16), (0x100, 0x100)), ((1, 2), (0x100, 0x200)), ((1, 1), (0x57fb8, 0x57fb8))]:
            with self.subTest(counts=counts, tables=tables):
                self.assertTrue(self.assess(fixture(counts, tables))['acpm_valid'])
        self.assertFalse(self.assess(fixture((1, 2)))['tables_equal'])

    def test_pending_and_partial_last_line(self):
        for text in ['', 'unrelated\n', fixture().rsplit('shiba-acpm-snapshot: complete', 1)[0], fixture().rstrip('\r\n'), fixture() + 'shiba-acpm-snapshot: malformed']:
            result = self.assess(text)
            self.assertFalse(result['acpm_valid'])
            self.assertFalse(result['acpm_failure'])

    def test_rejected_frames(self):
        good = fixture()
        row = good.splitlines(keepends=True)[1]
        cases = [good + row, good + good, good.replace(row, '', 1),
                 good.replace('sample=1 uptime', 'sample=2 uptime'),
                 good.replace('count=1 result', 'count=17 result', 1),
                 good.replace('table=00000100', 'table=00000101', 1),
                 good.replace('table=00000100', 'table=00057fbc', 1),
                 good.replace('descriptor=0 word=0', 'descriptor=1 word=0', 1),
                 good.replace('word=6', 'word=7', 1),
                 good.replace('00000000,', 'nothex,', 1),
                 good.replace('channels=1,1', 'channels=1,2'),
                 good.replace('uptime_ms=1100', 'uptime_ms=1099'),
                 good.replace('result=0', 'result=-11', 1),
                 row + good,
                 good + 'shiba-acpm-snapshot: incomplete result=-11; no state repaired\n',
                 'shiba-acpm-snapshot: resource unavailable: -16; no SRAM mapped\n',
                 'shiba-acpm-snapshot: unexpected\n',
                 'shiba-acpm-snapshot:malformed\n',
                 good.replace('sample=0 uptime', 'sample=999999999999999999999 uptime', 1)]
        for text in cases:
            with self.subTest(text=text[:100]):
                result = self.assess(text)
                self.assertFalse(result['acpm_valid'])
                self.assertTrue(result['acpm_failure'])

    def test_different_words_not_coherence_failure(self):
        good = fixture()
        pos = good.index('sample=1 descriptor=0 word=0')
        text = good[:pos] + good[pos:].replace('00000000,', 'ffffffff,', 1)
        result = self.assess(text)
        self.assertTrue(result['acpm_valid'])
        self.assertFalse(result['tables_equal'])


if __name__ == '__main__':
    unittest.main()
