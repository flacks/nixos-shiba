"""Check the separate repair profile's capabilities and exclusive write mode."""

import argparse
import hashlib
import json
from pathlib import Path
import runpy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--legacy-red", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    base_path = root / "pkgs/kernel/verify-ufs-profile.py"
    validator_path = root / (
        "pkgs/kernel-gpt/verify-profile.py" if args.legacy_red
        else "pkgs/kernel-gpt-repair/verify-profile.py"
    )
    base = runpy.run_path(str(base_path))
    verify = runpy.run_path(str(validator_path))["verify"]
    required = (*base["REQUIRED"], "SHIBA_UFS_READ_ONLY", "SHIBA_UFS_GPT_REPAIR_TEST",
                "PARTITION_ADVANCED", "EFI_PARTITION")
    retired = (*base["RETIRED"], "SHIBA_UFS_GPT_TEST", "SHIBA_UFS_FILESYSTEM_TEST",
               "SHIBA_UFS_IMAGE_RESTORE_TEST", "SHIBA_UFS_ROOT_WRITE", "MODULES")
    good = "".join(f"CONFIG_{name}=y\n" for name in required)
    good += 'CONFIG_LOCALVERSION="-shiba-gpt-repair1"\n'
    record = {
        "kind": "shiba-gpt-repair-profile-controls-v1",
        "legacy_red": args.legacy_red,
        "native_normalization": False,
        "source_files": {
            str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (Path(__file__), base_path, validator_path)
        },
        "controls": 0,
    }
    try:
        error = None
        try:
            verify(base["REQUIRED"], base["RETIRED"], good)
        except ValueError as failure:
            error = str(failure)
        assert error is None, "The original profile cannot accept the separate repair role: " + str(error)
        record["controls"] += 1
        bad = []
        for name in required:
            for value in ("n", "m", "absent"):
                replacement = "" if value == "absent" else f"CONFIG_{name}={value}\n"
                bad.append(good.replace(f"CONFIG_{name}=y\n", replacement))
        for name in retired:
            for value in ("y", "m"):
                bad.append(good + f"CONFIG_{name}={value}\n")
        bad.extend([
            good + "CONFIG_SHIBA_UFS_GPT_REPAIR_TEST=y\n",
            good + "# CONFIG_SHIBA_UFS_GPT_REPAIR_TEST is not set\n",
            good + 'CONFIG_LOCALVERSION="-shiba-gpt-repair1"\n',
            good.replace("-shiba-gpt-repair1", "-shiba-gpt-original1"),
        ])
        for text in bad:
            try:
                verify(base["REQUIRED"], base["RETIRED"], text)
            except ValueError:
                record["controls"] += 1
            else:
                raise AssertionError("Repair profile accepted lost capabilities or mixed write modes")
        record["passed"] = True
    except AssertionError as failure:
        record.update(passed=False, error=str(failure))
    if args.evidence:
        with args.evidence.open("x") as stream:
            json.dump(record, stream, indent=2, sort_keys=True)
            stream.write("\n")
    print(json.dumps(record, sort_keys=True))
    return 0 if record["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
