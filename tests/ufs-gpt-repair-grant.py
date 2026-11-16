"""Execute actual sd GPT repair sysfs functions with bounded modeled adapters."""
import argparse
from pathlib import Path
import runpy

helpers = runpy.run_path(str(Path(__file__).with_name("ufs-gpt-repair-policy.py")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    region = helpers["region"]
    function = helpers["function"]
    header = (args.kernel / "include/linux/soc/samsung/shiba-ufs.h").read_text()
    source = (args.kernel / "drivers/scsi/sd.c").read_text()
    repair = region(header, helpers["POLICY_START"], helpers["POLICY_END"])
    generated = helpers["PREFIX"]
    generated += region(header, "/* Bounded original GPT experiment. */", "/* End original GPT experiment. */")
    generated += repair
    generated += "\n".join(function(header, name) for name in (
        "shiba_ufs_data_guard_active", "shiba_ufs_controller_matches"
    ))
    sd = function(source, "sd_shiba_gpt_userdata_valid") + function(source, "shiba_gpt_write_store")
    present = "static ssize_t shiba_gpt_repair_store(" in source
    if present:
        sd += function(source, "shiba_gpt_repair_store") + function(source, "shiba_gpt_repair_show")
    sd += "\n#define HAVE_GRANT " + str(int(present)) + "\n"
    active = {"SHIBA_UFS_GPT_REPAIR_TEST": 1, "SHIBA_UFS_READ_ONLY": 1,
              "SHIBA_UFS_HANDOFF": 1, "SCSI_UFSHCD": 1}
    variants = [("repair", active)] if present else [
        ("old-sysfs-red", {"SHIBA_UFS_GPT_TEST": 1, "SHIBA_UFS_HANDOFF": 1})
    ]
    if present:
        module = dict(active)
        del module["SCSI_UFSHCD"]
        module["SCSI_UFSHCD_MODULE"] = 1
        variants += [("module-only-ufs", module), ("mixed-old-grant", {**active, "SHIBA_UFS_GPT_TEST": 1})]
        variants = [(name, {**flags, "REPAIR_EXPECT_ACTIVE": int(name == "repair")})
                    for name, flags in variants]
    return helpers["compile_controls"](
        args.kernel, "grant", {"under-test.h": generated, "sd-under-test.h": sd}, variants, args.evidence
    )


if __name__ == "__main__":
    raise SystemExit(main())
