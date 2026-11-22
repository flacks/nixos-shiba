import hashlib
from pathlib import Path
import runpy
import tempfile
from types import SimpleNamespace
import unittest


audit = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools/shiba-stock-boot-audit.py"))


class FactoryChunks(unittest.TestCase):
    def test_numeric_order(self):
        names = [f"super_{n}.img" for n in range(1, 12)]
        self.assertEqual(audit["super_chunks"](sorted(names)), names)

    def test_missing_chunk(self):
        with self.assertRaisesRegex(ValueError, "sequential"):
            audit["super_chunks"](["super_1.img", "super_3.img"])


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
