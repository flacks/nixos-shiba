"""Pure requested/normalized role controls; no kernel configure or build."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    profile = root / "pkgs/kernel-bootloader"
    record = {"kind": "shiba-bootloader-profile-host-v1", "passed": False, "controls": 0,
              "limits": "Text profile validation only; native Kconfig normalization remains separate."}
    try:
        assert (profile / "verify-profile.py").is_file(), "Read-only bootloader profile validator is absent"
        assert (profile / "config").is_file(), "Read-only bootloader profile request is absent"
        module = runpy.run_path(str(profile / "verify-profile.py"))
        verify = module["verify"]
        requested = (profile / "config").read_text()
        verify(requested)
        record["controls"] += 1
        required = set(module["REQUIRED"])
        forbidden = set(module["RETIRED"])
        assert {"SHIBA_UFS_READ_ONLY", "SHIBA_UFS_HANDOFF", "SYSCON_REBOOT_MODE",
                "REBOOT_MODE", "POWER_RESET", "EXYNOS_PMU", "ARM_PSCI_FW"} <= required
        assert {"SHIBA_UFS_GPT_TEST", "SHIBA_UFS_GPT_REPAIR_TEST", "SHIBA_UFS_ROOT_WRITE",
                "SHIBA_UFS_PREFIX_WRITE_TEST", "SHIBA_UFS_BLOCK_WRITE_TEST",
                "SHIBA_UFS_FILESYSTEM_TEST", "SHIBA_UFS_IMAGE_RESTORE_TEST", "MODULES",
                "DEVMEM", "BLK_DEV_LOOP", "CHR_DEV_SG", "BLK_DEV_BSG", "SCSI_UFS_BSG",
                "POWER_RESET_SYSCON", "POWER_RESET_EXYNOS", "NVMEM_REBOOT_MODE"} <= forbidden

        def rejected(text):
            try:
                verify(text)
            except ValueError:
                record["controls"] += 1
            else:
                raise AssertionError("Lost capability, mixed authority or duplicate config accepted")

        for name in sorted(required):
            token = f"CONFIG_{name}=y\n"
            assert requested.count(token) == 1, name
            for value in ("n", "m", "absent"):
                replacement = "" if value == "absent" else f"CONFIG_{name}={value}\n"
                rejected(requested.replace(token, replacement))
        for name in sorted(forbidden):
            lines = [line for line in requested.splitlines()
                     if line != f"# CONFIG_{name} is not set" and not line.startswith(f"CONFIG_{name}=")]
            without = "\n".join(lines) + "\n"
            verify(without)  # parent-disabled paths may be omitted by normalization
            record["controls"] += 1
            for value in ("y", "m"):
                rejected(without + f"CONFIG_{name}={value}\n")
        for old, new in (
            ('CONFIG_LOCALVERSION="-shiba-bootloader1"', 'CONFIG_LOCALVERSION="-shiba-gpt-original1"'),
            ("CONFIG_WATCHDOG_OPEN_TIMEOUT=120", "CONFIG_WATCHDOG_OPEN_TIMEOUT=0"),
            ("CONFIG_NR_CPUS=9", "CONFIG_NR_CPUS=1"),
        ):
            assert old in requested
            rejected(requested.replace(old, new))
        rejected(requested + "CONFIG_SHIBA_UFS_READ_ONLY=y\n")
        rejected(requested + "# CONFIG_SHIBA_UFS_READ_ONLY is not set\n")
        rejected(requested + "CONFIG_POWER_RESET_UNEXPECTED=y\n")
        rejected(requested + "CONFIG_POWER_RESET_UNEXPECTED=m\n")
        record["passed"] = True
    except (AssertionError, ValueError) as error:
        record["failure"] = str(error)
    record["source_files"] = {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (Path(__file__), profile / "config", profile / "verify-profile.py") if path.is_file()
    }
    if args.evidence:
        with args.evidence.open("x") as stream:
            json.dump(record, stream, indent=2, sort_keys=True)
            stream.write("\n")
    print(json.dumps(record, sort_keys=True))
    return 0 if record["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
