"""Run the actual whole-image restore engine against private RAM, never a disk."""
import argparse
import json
import resource
import re
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument("--openssl-dev", type=Path, required=True)
parser.add_argument("--openssl-lib", type=Path, required=True)
parser.add_argument("--kernel", type=Path, required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
assert (root / "tools/shiba-ufs-image-core.h").exists(), "Missing fixed whole-image restore transaction"
assert (root / "tools/shiba-ufs-image-restore.c").exists(), "Missing fixed-target restoration program"
header = (args.kernel / "include/linux/soc/samsung/shiba-ufs.h").read_text()
state = re.search(r"struct shiba_ufs_extent_state\s*\{.*?\n\};", header, re.S)
policy = re.search(r"static inline bool\s+shiba_ufs_extent_command_allowed\(.*?\n\}", header, re.S)
assert state and policy, "Test actual restore commands against the actual bounded kernel policy"
with tempfile.TemporaryDirectory(prefix="shiba-image-restore-") as tmp:
    output = Path(tmp) / "transaction"
    actual = Path(tmp) / "actual-policy.c"
    actual.write_text("""#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <scsi/sg.h>
typedef uint64_t u64;
#define IS_ENABLED(x) (x)
#define CONFIG_SHIBA_UFS_FILESYSTEM_TEST 0
#define CONFIG_SHIBA_UFS_IMAGE_RESTORE_TEST 1
#define DMA_TO_DEVICE 1
#define DMA_NONE 3
#define WRITE_10 0x2a
#define WRITE_16 0x8a
#define SYNCHRONIZE_CACHE 0x35
#define SYNCHRONIZE_CACHE_16 0x91
""" + state.group() + "\n" + policy.group() + """
static struct shiba_ufs_extent_state state;
void policy_reset(void) { memset(&state, 0, sizeof(state)); }
int policy_accept(const unsigned char *cdb, unsigned n, int direction, unsigned bytes) {
    return shiba_ufs_extent_command_allowed(&state, cdb, n,
        direction == SG_DXFER_TO_DEV ? DMA_TO_DEVICE : DMA_NONE,
        0, 4096, bytes, true, true);
}
""")
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O1", "-g",
                    "-fsanitize=undefined", "-fno-sanitize-recover=undefined",
                    "-I" + str(args.openssl_dev / "include"),
                    str(root / "tests/ufs-image-restore.c"),
                    str(actual),
                    "-L" + str(args.openssl_lib / "lib"),
                    "-Wl,-rpath," + str(args.openssl_lib / "lib"), "-lcrypto", "-o", str(output)], check=True)
    subprocess.run([str(output)], check=True,
                   preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_CORE, (0, 0)))
    production = Path(tmp) / "producer"
    flags = ["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
             "-I" + str(args.openssl_dev / "include")]
    libraries = ["-L" + str(args.openssl_lib / "lib"),
                 "-Wl,-rpath," + str(args.openssl_lib / "lib"), "-lcrypto"]
    subprocess.run(flags + [str(root / "tools/shiba-ufs-image-restore.c")] + libraries +
                   ["-o", str(production)], check=True)
    for extra in ([], ["/dev/sda"]):
        result = subprocess.run([str(production), *extra], capture_output=True, text=True)
        assert result.returncode == 1 and '"gate":"cohort"' in result.stdout, result
    io = Path(tmp) / "io"
    subprocess.run(flags + ["-fsanitize=undefined", "-fno-sanitize-recover=undefined",
                           str(root / "tests/ufs-image-io.c")] + libraries + ["-o", str(io)], check=True)
    subprocess.run([str(io)], check=True,
                   preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_CORE, (0, 0)))
    cancel = Path(tmp) / "cancel"
    subprocess.run(flags + ["-fsanitize=undefined", "-fno-sanitize-recover=undefined",
                           str(root / "tests/ufs-image-cancel.c")] + libraries + ["-o", str(cancel)], check=True)
    subprocess.run([str(cancel)], check=True,
                   preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_CORE, (0, 0)))
    admission = Path(tmp) / "admission"
    subprocess.run(flags + ["-fsanitize=undefined", "-fno-sanitize-recover=undefined",
                           str(root / "tests/ufs-image-admission.c")] + libraries + ["-o", str(admission)], check=True)
    subprocess.run([str(admission)], check=True,
                   preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_CORE, (0, 0)))
print(json.dumps({"actual_C_engine": True, "backend": "private RAM", "hardware": False}))
