"""Actual sd grant functions over bounded, synthetic block/OF/lock adapters."""
import argparse
from pathlib import Path
import runpy
import sys

sys.dont_write_bytecode = True
helpers = runpy.run_path(str(Path(__file__).with_name("ufs-gpt-rollback-policy.py")))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kernel", type=Path, required=True)
    p.add_argument("--evidence", type=Path)
    args = p.parse_args()
    header = (args.kernel / "include/linux/soc/samsung/shiba-ufs.h").read_text()
    sd = (args.kernel / "drivers/scsi/sd.c").read_text()
    function, region = helpers["function"], helpers["region"]
    generated = helpers["PREFIX"] + region(header, "/* Bounded original GPT experiment. */", "/* End original GPT experiment. */")
    generated += region(header, helpers["POLICY_START"], helpers["POLICY_END"])
    generated += "\n".join(function(header, name) for name in ("shiba_ufs_data_guard_active", "shiba_ufs_controller_matches"))
    generated += "\n#define SHIBA_UFS_ROOT_START_LBA 10838528ULL\n#define SHIBA_UFS_ROOT_END_LBA 62436347ULL\n"
    generated += function(header, "shiba_ufs_root_geometry_valid")
    grant = "\n".join(function(sd, name) for name in ("sd_shiba_gpt_userdata_valid", "shiba_gpt_repair_store", "shiba_gpt_repair_show"))
    present = "static ssize_t shiba_gpt_rollback_store(" in sd
    if present:
        grant += "\n" + "\n".join(function(sd, name) for name in (
            "sd_shiba_gpt_rollback_partition", "sd_shiba_gpt_rollback_layout_valid", "shiba_gpt_rollback_store", "shiba_gpt_rollback_show"))
    grant += "\n#define HAVE_ROLLBACK_GRANT " + str(int(present)) + "\n"
    array = sd[sd.index("static struct attribute *sd_disk_attrs[]") :]
    lines = array.splitlines(True)
    first = next(i for i,line in enumerate(lines) if line.strip() == "#if IS_ENABLED(CONFIG_SHIBA_UFS_GPT_REPAIR_TEST)")
    depth = 0
    for last in range(first,len(lines)):
        token=lines[last].lstrip()
        if token.startswith("#if"):depth+=1
        elif token.startswith("#endif"):depth-=1
        if depth == 0:break
    attributes="".join(lines[first:last+1])
    flags = {"SHIBA_UFS_GPT_REPAIR_TEST": 1, "SHIBA_UFS_READ_ONLY": 1, "SHIBA_UFS_HANDOFF": 1, "SCSI_UFSHCD": 1}
    variants=[("rollback",{**flags,"SHIBA_UFS_GPT_ROLLBACK_TEST":1}),
              ("legacy",{**flags,"SHIBA_UFS_GPT_ROLLBACK_TEST":0}),
              ("module-only-ufs",{**flags,"SHIBA_UFS_GPT_ROLLBACK_TEST":1,"SCSI_UFSHCD":0,"SCSI_UFSHCD_MODULE":1}),
              ("mixed-old-profile",{**flags,"SHIBA_UFS_GPT_ROLLBACK_TEST":1,"SHIBA_UFS_GPT_TEST":1})]
    variants=[(name,{**config,"ROLLBACK_EXPECT_ACTIVE":int(name in ('rollback','legacy'))}) for name,config in variants]
    return helpers["compile_controls"](args.kernel.resolve(), "grant",
        {"under-test.h":generated,"sd-under-test.h":grant,"sd-attrs-under-test.h":attributes},variants,args.evidence)


if __name__ == "__main__":
    raise SystemExit(main())
