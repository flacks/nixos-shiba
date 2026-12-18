import hashlib
from pathlib import Path
import runpy
import struct
import tempfile
from types import SimpleNamespace
import unittest


audit = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools/shiba-stock-boot-audit.py"))


class FactorySigners(unittest.TestCase):
    def test_authenticated_list_includes_both_generations(self):
        # Digest of the published allowed_signers after verification with
        # the previous key and the separate "allowed signers" namespace.
        data = audit["FACTORY_SIGNER"].encode("ascii")
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         "e961fb1f44a4c069ca44d311a98ebecf2dc7fee39d5485629b8d66ec8bec98b3")
        self.assertEqual([line.split()[:2] for line in data.splitlines()], [
            [b"contact@grapheneos.org", b"ecdsa-sha2-nistp521"],
            [b"contact@grapheneos.org", b"ssh-ed25519"],
        ])


class FactoryChunks(unittest.TestCase):
    def test_numeric_order(self):
        names = [f"super_{n}.img" for n in range(1, 12)]
        self.assertEqual(audit["super_chunks"](sorted(names)), names)

    def test_missing_chunk(self):
        with self.assertRaisesRegex(ValueError, "sequential"):
            audit["super_chunks"](["super_1.img", "super_3.img"])


class RecoveryBoot(unittest.TestCase):
    def test_full_partition_and_no_clobber(self):
        with tempfile.TemporaryDirectory() as temp:
            source, out = Path(temp) / "boot", Path(temp) / "recovery"
            with source.open("wb") as stream:
                stream.truncate(64 * 1024 * 1024)
            with source.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            report = audit["export_matching_boot"](source, out, digest)
            self.assertEqual(report, {"sha256": digest, "bytes": source.stat().st_size})
            self.assertEqual(out.stat().st_mode & 0o777, 0o400)
            out.unlink()
            out.write_bytes(b"keep")
            with self.assertRaises(FileExistsError):
                audit["export_matching_boot"](source, out, digest)
            self.assertEqual(out.read_bytes(), b"keep")
            out.unlink()
            with source.open("r+b") as stream:
                stream.seek(-1, 2)
                stream.write(b"x")
            with self.assertRaisesRegex(ValueError, "full measured partition"):
                audit["export_matching_boot"](source, out, digest)
            self.assertFalse(out.exists())
            source.write_bytes(b"prefix")
            with self.assertRaisesRegex(ValueError, "64 MiB"):
                audit["export_matching_boot"](source, out, digest)
            self.assertFalse(out.exists())


class BoardTable(unittest.TestCase):
    def test_entries_use_the_table_offset_and_allow_shared_payloads(self):
        header = struct.pack(">8I", 0xd7b7ab1e, 140, 32, 32, 2, 36, 4096, 0)
        entry = struct.pack(">8I", 40, 100, 11, 22, 0, 1, 2, 3)
        table = header + bytes(4) + entry * 2 + bytes(40)
        self.assertEqual(audit["overlay_entries"](table), [(100, 40, 11, 22, [0, 1, 2, 3])] * 2)

    def test_unsigned_tail_is_outside_the_table(self):
        header = struct.pack(">8I", 0xd7b7ab1e, 104, 32, 32, 1, 32, 4096, 0)
        entry = struct.pack(">8I", 41, 64, 11, 22, 0, 0, 0, 0)
        with self.assertRaisesRegex(ValueError, "outside"):
            audit["overlay_entries"](header + entry + bytes(64))

    def test_truncated_second_base_is_rejected(self):
        stub = struct.pack(">II", 0xd00dfeed, 40) + bytes(32)
        self.assertEqual(audit["base_trees"](stub * 2), [stub, stub])
        with self.assertRaisesRegex(ValueError, "Truncated"):
            audit["base_trees"](stub + stub[:12])


class CandidateCoverage(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.stock = Path(scratch.name) / "stock.img"
        self.stock.write_bytes(b"body" + b"stock footer")
        self.candidate = Path(scratch.name) / "candidate.img"
        self.desc = SimpleNamespace(image_size=4, hash_algorithm="sha256", salt=b"salt",
                                    digest=hashlib.sha256(b"saltbody").digest())

    def compare(self, contents):
        self.candidate.write_bytes(contents)
        return audit["compare_candidate"](self.candidate, self.stock, self.desc)

    def test_only_signed_range_is_compared(self):
        report = self.compare(b"body" + b"different suffix")
        self.assertEqual(report["signed_range"], "matches")
        self.assertTrue(report["prefix_matches_stock"])
        self.assertNotEqual(report["sha256"], hashlib.sha256(self.stock.read_bytes()).hexdigest())

    def test_different_content_in_signed_range(self):
        report = self.compare(b"Body")
        self.assertEqual(report["signed_range"], "differs")
        self.assertFalse(report["prefix_matches_stock"])

    def test_sparse_containers_need_expansion(self):
        with self.assertRaisesRegex(ValueError, "Raw image required"):
            self.compare(bytes.fromhex("3aff26ed"))

    def test_short_images_have_unknown_tails(self):
        for data, prefix_matches in [(b"b", True), (b"B", False), (b"", True)]:
            with self.subTest(data=data):
                report = self.compare(data)
                self.assertEqual(report["signed_range"], "incomplete")
                self.assertEqual(report["compared_bytes"], len(data))
                self.assertEqual(report["prefix_matches_stock"], prefix_matches)


if __name__ == "__main__":
    unittest.main()
