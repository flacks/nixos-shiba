"""Execute actual GPT repair transport and queue guard with modeled kernel objects."""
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
    source = (args.kernel / "drivers/ufs/core/ufshcd.c").read_text()
    old = region(header, "/* Bounded original GPT experiment. */", "/* End original GPT experiment. */")
    repair = region(header, helpers["POLICY_START"], helpers["POLICY_END"])
    old_transport = region(
        source, "/* Original GPT transport state. */", "/* End original GPT transport state. */"
    )
    transport = region(source, helpers["TRANSPORT_START"], helpers["TRANSPORT_END"], optional=True)
    queue = source[source.index("static enum scsi_qc_status ufshcd_queuecommand("):]
    name = "ufshcd_shiba_gpt_repair_allowed" if transport else "ufshcd_shiba_gpt_write_allowed"
    for boundary in ("switch (hba->ufshcd_state)", "ufshcd_hold(hba)", "ufshcd_map_sg("):
        if queue.index("!" + name + "(hba, cmd)") >= queue.index(boundary):
            raise ValueError("GPT admission occurs after " + boundary)
    guard_start = queue.index("\tif (shiba_ufs_data_guard_active()")
    guard_end = queue.index("\n\tswitch (hba->ufshcd_state)")
    guard = queue[guard_start:guard_end]
    read_constants = """
#define TEST_UNIT_READY 0
#define REQUEST_SENSE 3
#define READ_6 8
#define INQUIRY 0x12
#define MODE_SENSE 0x1a
#define START_STOP 0x1b
#define READ_CAPACITY 0x25
#define READ_10 0x28
#define MODE_SENSE_10 0x5a
#define READ_16 0x88
#define SERVICE_ACTION_IN_16 0x9e
#define SAI_READ_CAPACITY_16 0x10
#define REPORT_LUNS 0xa0
#define READ_12 0xa8
#define DMA_FROM_DEVICE 2
#define DATA_PROTECT 7
"""
    generated = helpers["PREFIX"] + read_constants
    generated += "\n".join(function(header, name) for name in (
        "shiba_ufs_data_guard_active", "shiba_ufs_controller_matches", "shiba_ufs_scsi_read_allowed"
    ))
    generated += old + repair + old_transport + transport
    generated += "\n#define HAVE_TRANSPORT " + str(int(bool(transport))) + "\n"
    generated += "static int queue_prefix(struct ufs_hba *hba, struct scsi_cmnd *cmd)\n{\n"
    generated += guard + "\nif (hba->busy) return 1;\nmaps++;\nreturn 0;\n}\n"
    active = {"SHIBA_UFS_GPT_REPAIR_TEST": 1, "SHIBA_UFS_READ_ONLY": 1,
              "SHIBA_UFS_HANDOFF": 1, "SCSI_UFSHCD": 1}
    variants = [("repair", active)] if transport else [
        ("old-binding-red", {"SHIBA_UFS_GPT_TEST": 1, "SHIBA_UFS_HANDOFF": 1})
    ]
    if transport:
        module = dict(active)
        del module["SCSI_UFSHCD"]
        module["SCSI_UFSHCD_MODULE"] = 1
        variants += [("module-only-ufs", module), ("mixed-old-grant", {**active, "SHIBA_UFS_GPT_TEST": 1})]
        variants = [(name, {**flags, "REPAIR_EXPECT_ACTIVE": int(name == "repair")})
                    for name, flags in variants]
    return helpers["compile_controls"](args.kernel, "routing", generated, variants, args.evidence)


if __name__ == "__main__":
    raise SystemExit(main())
