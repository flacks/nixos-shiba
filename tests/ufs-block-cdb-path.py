"""Compose actual sd command construction/selection with both actual UFS policies."""
import ctypes
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
sd = (root / "drivers/scsi/sd.c").read_text()
header = (root / "include/linux/soc/samsung/shiba-ufs.h").read_text()
functions = []
for name in ("sd_setup_rw16_cmnd", "sd_setup_rw10_cmnd", "sd_setup_flush_cmnd"):
    match = re.search(r"static blk_status_t " + name + r"\(.*?\n\}", sd, re.S)
    assert match, name
    functions.append(match.group())
start = sd.index("\tif (protect && sdkp->protection_type == T10_PI_TYPE2_PROTECTION)")
end = sd.index("\n\tif (unlikely(ret != BLK_STS_OK))", start)
selection = sd[start:end]
fua_line = re.search(r"\tfua = rq->cmd_flags & REQ_FUA \? 0x8 : 0;", sd).group()
policy = re.search(r"enum shiba_ufs_prefix_phase\s*\{.*?static inline bool\s+shiba_ufs_block_command_allowed\(.*?\n\}", header, re.S).group()
prefix = """#include <stdbool.h>
#include <stdint.h>
#include <string.h>
typedef uint64_t u64;
typedef uint64_t sector_t;
typedef int blk_status_t;
#define BLK_STS_OK 0
#define WRITE_16 0x8a
#define READ_16 0x88
#define WRITE_10 0x2a
#define READ_10 0x28
#define SYNCHRONIZE_CACHE 0x35
#define SYNCHRONIZE_CACHE_16 0x91
#define DMA_TO_DEVICE 1
#define DMA_NONE 3
#define IS_ENABLED(x) (x)
#define CONFIG_SHIBA_UFS_PREFIX_WRITE_TEST 1
#define CONFIG_SHIBA_UFS_BLOCK_WRITE_TEST 1
#define T10_PI_TYPE2_PROTECTION 2
#define REQ_ATOMIC 1
#define REQ_FUA 2
#define SD_FLUSH_TIMEOUT_MULTIPLIER 2
struct scsi_device { int use_16_for_rw, use_10_for_rw, use_16_for_sync; };
struct bio { unsigned bi_write_hint; };
struct queue { void *disk; unsigned rq_timeout; };
struct request { unsigned cmd_flags, timeout; struct bio *bio; struct queue *q; };
struct scsi_disk { int protection_type, use_atomic_write_boundary, max_retries; };
struct scsi_cmnd {
    unsigned char cmnd[32]; unsigned cmd_len, transfersize, allowed;
    struct scsi_device *device; struct request *request;
    struct { unsigned length; } sdb;
};
static struct request *scsi_cmd_to_rq(struct scsi_cmnd *c) { return c->request; }
static struct scsi_disk *scsi_disk(void *p) { return p; }
static void put_unaligned_be64(uint64_t v, unsigned char *p) {
    for (unsigned i=0;i<8;i++) p[7-i]=(unsigned char)(v>>(i*8));
}
static void put_unaligned_be32(uint32_t v, unsigned char *p) {
    for (unsigned i=0;i<4;i++) p[3-i]=(unsigned char)(v>>(i*8));
}
static void put_unaligned_be16(uint16_t v, unsigned char *p) {
    p[0]=(unsigned char)(v>>8); p[1]=(unsigned char)v;
}
static unsigned char sd_group_number(struct scsi_cmnd *c) { return 0; }
/* Explicit unexercised branches; protection, atomic and WRITE6 are not enabled. */
static int sd_setup_rw32_cmnd(struct scsi_cmnd *c,bool w,sector_t l,unsigned n,unsigned char f,unsigned d) {return -1;}
static int sd_setup_atomic_cmnd(struct scsi_cmnd *c,sector_t l,unsigned n,bool b,unsigned char f) {return -1;}
static int sd_setup_rw6_cmnd(struct scsi_cmnd *c,bool w,sector_t l,unsigned n,unsigned char f) {return -1;}
"""
wrapper = """
int generate(int use16,int requested_fua,unsigned nr_blocks,uint64_t lba,unsigned char *out) {
    struct scsi_device dev={.use_16_for_rw=use16,.use_10_for_rw=1},*sdp=&dev;
    struct scsi_cmnd storage={.device=&dev},*cmd=&storage;
    struct bio bio={0}; struct request request={.bio=&bio,.cmd_flags=requested_fua?REQ_FUA:0},*rq=&request;
    struct scsi_disk disk={0},*sdkp=&disk;
    unsigned char protect=0,fua; unsigned dld=0; bool write=true;
    blk_status_t ret;
FUA_LINE
SELECTION
    if(ret!=BLK_STS_OK)return -1;
    memcpy(out,cmd->cmnd,32); return (int)cmd->cmd_len;
}
int generate_flush(int use16,unsigned char *out) {
    struct scsi_device dev={.use_16_for_sync=use16};
    struct scsi_disk disk={.max_retries=3};
    struct queue q={.disk=&disk,.rq_timeout=100};
    struct request rq={.q=&q};
    struct scsi_cmnd cmd={.device=&dev,.request=&rq,.sdb.length=65536};
    if(sd_setup_flush_cmnd(&cmd)!=BLK_STS_OK || cmd.sdb.length || cmd.transfersize ||
       cmd.allowed!=3 || rq.timeout!=200)return -1;
    memcpy(out,cmd.cmnd,32); return (int)cmd.cmd_len;
}
int allowed(const unsigned char *c,unsigned len,unsigned bytes,int flush,int block) {
    struct shiba_ufs_prefix_state state={0};
    if(flush)state.writes[0]=1;
    return block ? shiba_ufs_block_command_allowed(&state,c,len,flush?DMA_NONE:DMA_TO_DEVICE,0,4096,bytes,true)
                 : shiba_ufs_prefix_command_allowed(&state,c,len,flush?DMA_NONE:DMA_TO_DEVICE,0,4096,bytes,true);
}
""".replace("FUA_LINE", fua_line).replace("SELECTION", selection)
cases = 0
with tempfile.TemporaryDirectory(prefix="shiba-block-cdb-path-") as tmp:
    p = Path(tmp)
    (p / "path.c").write_text(prefix + "\n".join(functions) + "\n" + policy + "\n" + wrapper)
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
                    "-shared", "-fPIC", "-fsanitize=undefined", str(p / "path.c"),
                    "-o", str(p / "path.so")], check=True)
    lib = ctypes.CDLL(str(p / "path.so"))
    ptr = ctypes.POINTER(ctypes.c_ubyte)
    lib.generate.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint64, ptr]
    lib.generate_flush.argtypes = [ctypes.c_int, ptr]
    lib.allowed.argtypes = [ptr, ctypes.c_uint, ctypes.c_uint, ctypes.c_int, ctypes.c_int]
    for use16 in (0, 1):
        for fua in (0, 1):
            for lba in range(153477, 153495):
                for count in (1, 2, 15, 16, 17):
                    out = (ctypes.c_ubyte * 32)()
                    length = lib.generate(use16, fua, count, lba, out)
                    assert length == (16 if use16 else 10)
                    assert out[0] == (0x8a if use16 else 0x2a) and out[1] == (8 if fua else 0)
                    for block in (0, 1):
                        expected = (153478 <= lba < 153494 and count <= 153494-lba) if block else (
                            use16 and not fua and count == 16 and lba == 153478)
                        assert bool(lib.allowed(out, length, count*4096, 0, block)) == bool(expected)
                        cases += 1
        out = (ctypes.c_ubyte * 32)()
        length = lib.generate_flush(use16, out)
        assert length == (16 if use16 else 10)
        assert out[0] == (0x91 if use16 else 0x35) and bytes(out[1:length]) == bytes(length-1)
        for block in (0, 1):
            assert bool(lib.allowed(out, length, 0, 1, block)) == bool(block or not use16)
            cases += 1
print(json.dumps({"cases": cases, "actual_sd_constructors_and_selection": True,
                  "actual_sd_flush_constructor": True, "actual_raw_and_normal_policies": True,
                  "scope": "host UBSan; group0/no protection/atomic modeled; no target request or DMA proof"}))
