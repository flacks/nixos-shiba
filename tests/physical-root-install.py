"""Exercise seed admission through the shell used by the installer."""

from hashlib import sha256
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "tools/shiba-physical-root-install.sh"
SEED = b"shiba ext4 seed fixture".ljust(4096, b"\0")


class SeedAdmissionTests(unittest.TestCase):
    def run_receiver(self, directory, data):
        return self.run_shell(directory, "receive_seed", data)

    def run_shell(self, directory, command, data=b"", **parameters):
        self.assertTrue(SOURCE.is_file(), "The physical-root installer shell is missing")
        return subprocess.run(
            ["sh", "-eu", "-c", f'. "$1"; {command}', "installer-test", SOURCE],
            env={
                **os.environ,
                "state": str(directory),
                "seed_bytes": str(len(SEED)),
                "seed_sha256": sha256(SEED).hexdigest(),
                **parameters,
            },
            input=data,
            capture_output=True,
            timeout=10,
        )

    def test_only_the_exact_payload_is_published(self):
        for data in [SEED[:-1], SEED + b"x", b"?" + SEED[1:]]:
            with self.subTest(length=len(data), digest=sha256(data).hexdigest()):
                with tempfile.TemporaryDirectory() as workspace:
                    state = Path(workspace) / "state"
                    result = self.run_receiver(state, data)
                    self.assertNotEqual(result.returncode, 0, result)
                    self.assertFalse((state / "seed").exists())
                    self.assertFalse((state / "seed.partial").exists())

        with tempfile.TemporaryDirectory() as workspace:
            state = Path(workspace) / "state"
            result = self.run_receiver(state, SEED)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((state / "seed").read_bytes(), SEED)
            self.assertEqual((state / "seed").stat().st_mode & 0o777, 0o400)
            retry = self.run_receiver(state, SEED)
            self.assertNotEqual(retry.returncode, 0, retry)

    def test_seed_open_refuses_mutation_and_changed_file_identity(self):
        with tempfile.TemporaryDirectory() as workspace:
            state = Path(workspace) / "state"
            self.assertEqual(self.run_receiver(state, SEED).returncode, 0)
            self.assertEqual(self.run_shell(state, "open_verified_seed").returncode, 0)
            candidate = state / "seed"
            candidate.chmod(0o600)
            self.assertNotEqual(self.run_shell(state, "open_verified_seed").returncode, 0)
            candidate.chmod(0o400)
            os.link(candidate, state / "second-name")
            self.assertNotEqual(self.run_shell(state, "open_verified_seed").returncode, 0)
            (state / "second-name").unlink()
            candidate.rename(state / "restored-seed")
            candidate.symlink_to(state / "restored-seed")
            self.assertNotEqual(self.run_shell(state, "open_verified_seed").returncode, 0)

    def test_signature_probe_preserves_a_partial_luks_header(self):
        with tempfile.TemporaryDirectory() as workspace:
            root = Path(workspace)
            for offset, magic in [(0, b""), (0, b"LUKS\xba\xbe"), (16384, b"SKUL\xba\xbe")]:
                with self.subTest(offset=offset, magic=magic):
                    image = root / "candidate"
                    with image.open("wb") as stream:
                        stream.truncate(8 * 1024 * 1024)
                        stream.seek(offset)
                        stream.write(magic)
                    result = self.run_shell(root, "check_storage_signatures", target=str(image),
                                            probe_command="blkid")
                    if magic:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn(b"already has a", result.stderr)
                    else:
                        self.assertEqual(result.returncode, 0, result.stderr)

    def test_production_entry_refuses_an_unbound_kernel_before_staging(self):
        with tempfile.TemporaryDirectory() as workspace:
            state = Path(workspace) / "state"
            for command in ("receive", "install"):
                result = self.run_shell(state, f"physical_root_install {command}")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b"requires the bound Shiba Mobile initrd", result.stderr)
                self.assertFalse(state.exists())


if __name__ == "__main__":
    unittest.main()
