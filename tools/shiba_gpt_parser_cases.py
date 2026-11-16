"""Emit exactly six source-pinned synthetic GPT cases; never reads image inputs."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

GENERATOR_SHA256 = '3ecadc37dd83d534f38aac8ab7bfb11450848b24f5e12c2ee52de1527d4c2e14'
IMAGE_BYTES = 1048576
SPAN_RANGES = ((0, 512), (4096, 8192), (8192, 24576),
               (251 * 4096, 255 * 4096), (255 * 4096, 256 * 4096))
CASE_HASHES = (
    ('healthy', 'a2cd04f568c93e6935223b913b1844065aae85ea2e20a76442549bce793da639'),
    ('bad-primary-header', '7b6db7dcfb40d8df2f093937126673014d58f4c31ca329789ecc806bc57e1058'),
    ('bad-primary-table', 'aac964f99131e2acda29a48e39b2df0702c350516ce5d414fbb1119412288a26'),
    ('bad-backup-header', '69c9300172356d4bd74da41fddbe14019a9e9e96841448b619d00e8af356a5cb'),
    ('both-bad-headers', '1a91da871384b50711512356a0886c68ca49984e30e6eb593966c8b4b9cb11d7'),
    ('different-tables', '3afa8b9196c178d56cff856ec1d7d6d8cf15f14053ea0add935b09f0d1cad293'),
)


def emit(output):
    generator = Path(__file__).resolve().with_name('shiba_gpt_fixtures.py')
    raw = generator.read_bytes()
    if hashlib.sha256(raw).hexdigest() != GENERATOR_SHA256:
        raise ValueError('Synthetic generator source pin mismatch')
    spec = importlib.util.spec_from_file_location('_shiba_loop_synthetic', generator)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    lines = ['/* Generated from fixed public synthetic data. No operator inputs. */',
             '#ifndef SHIBA_GPT_PARSER_CASES_H', '#define SHIBA_GPT_PARSER_CASES_H',
             '#include <stdint.h>', '#include <stddef.h>',
             '#define SYNTHETIC_IMAGE_BYTES 1048576U',
             '#define SYNTHETIC_CASE_COUNT 6U',
             '#define SYNTHETIC_SPARSE_BYTES 41472U',
             '#define SYNTHETIC_GENERATOR_SHA256 "' + GENERATOR_SHA256 + '"',
             'struct synthetic_span { uint32_t offset, length; const unsigned char *bytes; };',
             'struct synthetic_partition { uint32_t number; uint64_t start, size; };',
             'struct synthetic_case { const char *name, *sha256; const struct synthetic_span *spans;',
             '    const struct synthetic_partition *parts; size_t part_count; };']
    arrays, cases, metadata = {}, [], []
    for index, (name, expected_hash) in enumerate(CASE_HASHES):
        fixture = module.make_fixture(block_size=4096, entry_count=128, damage=name)
        image = fixture.image
        if len(image) != IMAGE_BYTES or hashlib.sha256(image).hexdigest() != expected_hash:
            raise ValueError('Synthetic full-image pin mismatch')
        reconstructed = bytearray(IMAGE_BYTES)
        spans = []
        for start, end in SPAN_RANGES:
            data = image[start:end]
            reconstructed[start:end] = data
            if data not in arrays:
                symbol = f'synthetic_bytes_{len(arrays)}'
                arrays[data] = symbol
                lines.append(f'static const unsigned char {symbol}[] = {{')
                for offset in range(0, len(data), 24):
                    lines.append('    ' + ','.join(f'0x{x:02x}' for x in data[offset:offset + 24]) + ',')
                lines.append('};')
            spans.append((start, len(data), arrays[data]))
        if bytes(reconstructed) != image:
            raise ValueError('Omitted synthetic bytes must all be zero')
        lines.append(f'static const struct synthetic_span synthetic_spans_{index}[] = {{')
        lines.extend(f'    {{{start}U,{length}U,{symbol}}},' for start, length, symbol in spans)
        lines.append('};')
        parts = () if name == 'both-bad-headers' else fixture.partitions
        lines.append(f'static const struct synthetic_partition synthetic_parts_{index}[] = {{')
        observed = []
        for part in parts:
            start, size = part.start_lba * 8, (part.end_lba - part.start_lba + 1) * 8
            lines.append(f'    {{{part.number}U,UINT64_C({start}),UINT64_C({size})}},')
            observed.append({'number': part.number, 'start': start, 'size': size})
        if not parts:
            lines.append('    {0U,UINT64_C(0),UINT64_C(0)},')
        lines.append('};')
        cases.append(f'    {{"{name}","{expected_hash}",synthetic_spans_{index},'
                     f'synthetic_parts_{index},{len(parts)}U}},')
        metadata.append({'name': name, 'image_sha256': expected_hash,
                         'image_bytes': IMAGE_BYTES, 'partitions': observed})
    lines.append('static const struct synthetic_case synthetic_cases[SYNTHETIC_CASE_COUNT] = {')
    lines.extend(cases)
    lines.extend(['};', '#endif', ''])
    header = '\n'.join(lines).encode()
    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o444)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(header)
    return {'kind': 'shiba-gpt-parser-loop-compile-bound-cases', 'schema': 1,
            'generator_sha256': GENERATOR_SHA256,
            'emitter_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            'header_sha256': hashlib.sha256(header).hexdigest(), 'header_bytes': len(header),
            'logical_bytes_total': IMAGE_BYTES * len(CASE_HASHES),
            'sparse_pwrite_bytes_total': sum(end - start for start, end in SPAN_RANGES) * len(CASE_HASHES),
            'force_gpt': True, 'cases': metadata}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(emit(args.output), sort_keys=True))


if __name__ == '__main__':
    main()
