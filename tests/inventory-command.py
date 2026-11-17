#!/usr/bin/env python3
"""Actual host BusyBox tests; no target, network or privileged operation."""
from pathlib import Path
import argparse
import importlib.util
import hashlib
import base64
import gzip
import re
import shlex
import tempfile
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("inventory_command", ROOT / "tools/shiba_inventory_command.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
BUSYBOX = None

class InventoryCommandTests(unittest.TestCase):
    def test_exact_bytes_and_closed_stdin(self):
        source = b"if read value; then exit 19; fi; printf SHIBA_INVENTORY_ENCODING_OK\n\n\n"
        command = module.build_inventory_command(source, busybox=BUSYBOX)
        result = subprocess.run([BUSYBOX, "sh", "-c", command], input=b"must not reach script\n",
                                capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"SHIBA_INVENTORY_ENCODING_OK")
        self.assertEqual(result.stderr, b"")
        self.assertLessEqual(len(command.encode()), 8192)

    def test_source_and_command_limits(self):
        for source in (b"", b"printf BAD\0", b"x" * 65537, "printf BAD", bytearray(b"printf BAD")):
            with self.subTest(source_type=type(source).__name__), self.assertRaises(ValueError):
                module.build_inventory_command(source)
        noisy = b"".join(hashlib.sha256(str(i).encode()).digest().replace(b"\0", b"x") for i in range(2048))
        with self.assertRaises(ValueError):
            module.build_inventory_command(noisy)
        boundary = b"printf OK #" + b"x" * (65536 - len(b"printf OK #"))
        self.assertLessEqual(len(module.build_inventory_command(boundary).encode()), 8192)
        for path in ("", "busybox", "/bin/busybox\0", "/bin/busybox\n", None):
            with self.subTest(path=path), self.assertRaises(ValueError):
                module.build_inventory_command(b"printf OK", busybox=path)

    def run_command(self, command):
        return subprocess.run([BUSYBOX, "sh", "-c", command], input=b"closed stdin probe\n",
                              capture_output=True, timeout=5)

    def mutate_wrapper(self, command, transform):
        argv = shlex.split(command)
        self.assertEqual(argv[1:5], ["timeout", "-s", "KILL", "30"])
        self.assertEqual(argv[-2], "-c")
        argv[-1] = transform(argv[-1])
        return shlex.join(argv)

    def replace_payload(self, command, payload):
        def transform(wrapper):
            match = re.search(r"printf %s ([A-Za-z0-9+/=]+) \|", wrapper)
            self.assertIsNotNone(match)
            return wrapper[:match.start(1)] + shlex.quote(payload) + wrapper[match.end(1):]
        return self.mutate_wrapper(command, transform)

    def test_bad_decode_and_hash_never_execute(self):
        source = b"printf MUST_NOT_RUN\n\n"
        command = module.build_inventory_command(source, busybox=BUSYBOX)
        payloads = ["!", base64.b64encode(b"not a gzip stream").decode(),
                    base64.b64encode(gzip.compress(source, mtime=0)[:-8]).decode(),
                    base64.b64encode(gzip.compress(b"printf DIFFERENT", mtime=0)).decode()]
        for payload in payloads:
            with self.subTest(payload_bytes=len(payload)):
                result = self.run_command(self.replace_payload(command, payload))
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b"")
        wrong_hash = self.mutate_wrapper(command, lambda body: body.replace(hashlib.sha256(source).hexdigest(), "0" * 64))
        result = self.run_command(wrong_hash)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"")

    def test_failed_producers_with_correct_stdout_refuse(self):
        # Only producer status is adapted; every producer still executes the
        # actual BusyBox applet and emits its real successful output first.
        with tempfile.TemporaryDirectory(prefix="inventory-producers-") as directory:
            path = Path(directory) / "busy box"
            for mode in ("none", "base64", "gzip", "sha256sum", "sentinel"):
                with self.subTest(mode=mode):
                    path.write_text("#!/bin/sh\nreal=" + shlex.quote(BUSYBOX) + "\n" +
                                    'if [ "$1" = ' + shlex.quote(mode) + ' ] || { [ ' + shlex.quote(mode) +
                                    ' = sentinel ] && [ "$1" = printf ] && [ "$2" = . ]; }; then\n' +
                                    '  "$real" "$@"\n  exit 7\nfi\nexec "$real" "$@"\n')
                    path.chmod(0o700)
                    result = self.run_command(module.build_inventory_command(b"printf VERIFIED", busybox=str(path)))
                    if mode == "none":
                        self.assertEqual((result.returncode, result.stdout), (0, b"VERIFIED"))
                    else:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertEqual(result.stdout, b"")

    def test_newlines_quotes_and_non_utf8_comment_bytes(self):
        for source, expected in [(b"printf 'quoted \"$value`literal`'\n\n\n", b'quoted "$value`literal`'),
                                 (b"printf DOT # ending.", b"DOT"),
                                 (b"printf COMMENT # \xff\n\n", b"COMMENT")]:
            with self.subTest(source_bytes=len(source)):
                result = self.run_command(module.build_inventory_command(source, busybox=BUSYBOX))
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, expected, b""))

    def test_script_failure_is_preserved(self):
        result = self.run_command(module.build_inventory_command(b"printf STARTED; exit 23", busybox=BUSYBOX))
        self.assertEqual((result.returncode, result.stdout), (23, b"STARTED"))

    def test_deterministic_long_source_roundtrip(self):
        source = b"printf LONG_SOURCE_OK\n# " + b"public readable comment " * 450 + b"\n\n"
        old = "/bin/busybox timeout -s KILL 30 /bin/sh -c " + shlex.quote(source.decode())
        self.assertGreater(len(old.encode()), 9000)
        command = module.build_inventory_command(source, busybox=BUSYBOX)
        self.assertEqual(command, module.build_inventory_command(source, busybox=BUSYBOX))
        self.assertLessEqual(len(command.encode()), 8192)
        wrapper = shlex.split(command)[-1]
        encoded = re.search(r"printf %s ([A-Za-z0-9+/=]+) \|", wrapper).group(1)
        compressed = base64.b64decode(encoded, validate=True)
        self.assertEqual(compressed[4:8], b"\0" * 4)
        self.assertEqual(gzip.decompress(compressed), source)
        result = self.run_command(command)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"LONG_SOURCE_OK", b""))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--busybox", required=True)
    args, remaining = parser.parse_known_args()
    BUSYBOX = str(Path(args.busybox).resolve(strict=True))
    unittest.main(argv=[sys.argv[0], *remaining])
