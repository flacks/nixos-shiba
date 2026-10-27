/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint32_t u32;
typedef uint8_t u8;
typedef unsigned long long u64;
#define __iomem
#define __init
#define IS_ALIGNED(x, a) (!((x) & ((a) - 1)))
static u32 memory[0x58000 / 4], reads;
static u32 mutate_at, mutate_word, mutate_xor;
static u32 readl(void *p)
{
 uintptr_t pos = (char *)p - (char *)memory;
 assert(pos < sizeof(memory) && !(pos & 3));
 reads++;
 if (mutate_at && reads == mutate_at) memory[mutate_word] ^= mutate_xor;
 return *(u32 *)p;
}
/* ACTUAL INVENTORY */
int main(void)
{
 struct shiba_acpm_inventory s = {0};
 u32 out[2] = {0};
 memory[0x57ff8 / 4] = 0x12345678;
 memory[0x57ffc / 4] = 0x87654321;
 assert(!shiba_inventory_words(memory, 0x57ff8, 2, out, &s));
 assert(out[0] == 0x12345678 && out[1] == 0x87654321);
 assert(reads == 2 && s.reads == 2);
 const u32 invalid[][2] = {{1,1}, {0x58000,1}, {0x58004,1},
                           {0x57ffc,2}, {0xfffffffc,2}, {0,0xffffffff}};
 for (unsigned int i = 0; i < sizeof(invalid)/sizeof(*invalid); i++) {
  reads = s.reads = 0;
  assert(shiba_inventory_words(memory, invalid[i][0], invalid[i][1], out, &s) == -EINVAL);
  assert(!reads && !s.reads);
 }
 reads = 0; s.reads = SHIBA_INVENTORY_MAX_READS;
 assert(shiba_inventory_words(memory, 0, 1, out, &s) == -E2BIG);
 assert(!reads && s.reads == SHIBA_INVENTORY_MAX_READS);
 puts("inventory word bounds and read budget pass");
 memset(memory, 0, sizeof(memory));
 memory[0xa000 / 4] = 0x100;
 memory[0xa004 / 4] = 1;
 memory[0x100 / 4] = 7;
 memset(&s, 0, sizeof(s)); reads = 0;
 assert(!shiba_inventory_read(memory, &s));
 assert(s.table == 0x100 && s.count == 1 && s.plugins[0].words[0] == 7);
 memory[0xa004 / 4] = 17;
 memset(&s, 0, sizeof(s)); reads = 0;
 assert(shiba_inventory_read(memory, &s) == -E2BIG && reads == 2);
 puts("inventory plugin table pass");
 for (unsigned int align = 0; align < 4; align++) {
  for (unsigned int length = 0; length < 32; length++) {
   struct shiba_inventory_name name = {0};
   memset(memory, 0xa5, sizeof(memory));
   memset((char *)memory + 0x200 + align, 'x', length);
   *((char *)memory + 0x200 + align + length) = 0;
   memset(&s, 0, sizeof(s)); reads = 0;
   assert(!shiba_inventory_name(memory, 0x200 + align, &name, &s));
   assert(name.len == length && !name.bytes[length]);
   for (unsigned int j = 0; j < length; j++) assert(name.bytes[j] == 'x');
   assert(reads == (align + length) / 4 + 1);
  }
 }
 puts("inventory unaligned bounded names pass");
 memset(memory, 0, sizeof(memory));
 memory[0xa000 / 4] = 0x100;
 memory[0xa004 / 4] = 1;
 u32 *plugin = &memory[0x100 / 4];
 plugin[0] = 7; plugin[3] = 0x300; plugin[8] = 1; plugin[11] = 0x203;
 memcpy((char *)memory + 0x203, "THERMAL", 8);
 memory[(0x300 + 64) / 4] = 1;
 memory[(0x300 + 68) / 4] = 0x400;
 u32 *buffer = &memory[0x400 / 4];
 buffer[0] = 0xffffffff; buffer[1] = 0xfffffff0;
 memcpy(buffer + 3, "GOV_DBG", 8);
 memset(&s, 0, sizeof(s)); reads = 0;
 assert(!shiba_inventory_read(memory, &s));
 assert(s.plugins[0].name.len == 7 && !memcmp(s.plugins[0].name.bytes, "THERMAL", 7));
 assert(s.plugins[0].ops_present && s.plugins[0].ops[2] == 0x400);
 assert(s.num_buffers == 1 && s.buffers[0].offset == 0x400 && s.buffers[0].plugin == 0);
 assert(s.buffers[0].words[0] == 0xffffffff && s.buffers[0].words[1] == 0xfffffff0);
 puts("inventory named-buffer metadata without payload access pass");
 unsigned int stable_reads = 26; /* First capture, before any revalidation. */
 assert(reads >= stable_reads);
 for (unsigned int what = 0; what < 5; what++) {
  const u32 offsets[] = {0xa000, 0x100, 0x203, 0x340, 0x400};
  u32 saved = memory[offsets[what] / 4];
  mutate_word = offsets[what] / 4;
  mutate_xor = 1U << ((offsets[what] & 3) * 8);
  /* Changes after the first graph was read must be rejected by revalidation. */
  mutate_at = stable_reads;
  memset(&s, 0, sizeof(s)); reads = 0;
  assert(shiba_inventory_read(memory, &s) == -EAGAIN);
  memory[mutate_word] = saved;
 }
 mutate_at = 0;
 puts("inventory changed metadata rejected pass");
 struct shiba_inventory_name bad_name;
 memset(memory, 0x7f, sizeof(memory));
 memset(&s, 0, sizeof(s)); reads = 0;
 assert(shiba_inventory_name(memory, 0x203, &bad_name, &s) == -E2BIG && reads == 9);
 memset(&s, 0, sizeof(s)); reads = 0;
 assert(shiba_inventory_name(memory, 0x58000, &bad_name, &s) == -EINVAL && !reads);
 ((char *)memory)[0x57fff] = 0;
 assert(!shiba_inventory_name(memory, 0x57fff, &bad_name, &s) && reads == 1);
 memset(memory, 0, sizeof(memory));
 memory[0xa000 / 4] = 0x100; memory[0xa004 / 4] = 16;
 for (unsigned int i = 0; i < 16; i++) {
  u32 *p = &memory[(0x100 + i * 48) / 4];
  p[0] = i; p[3] = 0x1000 + i * 128; p[8] = 1; p[11] = 0x4003 + i * 40;
  memset((char *)memory + p[11], 'x', 31);
  memory[(p[3] + 64) / 4] = 1;
 }
 memory[(0x1000 + 68) / 4] = 0x2000;
 for (unsigned int i = 0; i < 32; i++) {
  u32 *b = &memory[(0x2000 + i * 24) / 4];
  b[0] = b[1] = 0xffffffff;
  b[2] = i == 31 ? 0 : 0x2000 + (i + 1) * 24;
  memcpy(b + 3, "TWELVE_BYTES", 12); /* Fixed-width names need no terminator. */
 }
 memset(&s, 0, sizeof(s)); reads = 0;
 assert(!shiba_inventory_read(memory, &s) && s.num_buffers == 32 && s.count == 16);
 assert(reads == 1156 && s.reads == reads && reads < SHIBA_INVENTORY_MAX_READS);
 memory[(0x2000 + 31 * 24 + 8) / 4] = 0x2400;
 memset(&s, 0, sizeof(s)); reads = 0;
 assert(shiba_inventory_read(memory, &s) == -E2BIG && reads < SHIBA_INVENTORY_MAX_READS);
 memory[(0x2000 + 8) / 4] = 0x2000;
 memset(&s, 0, sizeof(s)); reads = 0;
 assert(shiba_inventory_read(memory, &s) == -ELOOP);
 /* Unsupported/absent ops must not follow their hostile buffer pointers. */
 memory[0xa004 / 4] = 1;
 for (unsigned int gate = 0; gate < 3; gate++) {
  memory[(0x100 + 32) / 4] = gate ? 1 : 0;
  memory[(0x1000 + 60) / 4] = gate == 1 ? 0xff000000 : 0;
  memory[(0x1000 + 64) / 4] = gate == 2 ? 0 : 1;
  memory[(0x1000 + 68) / 4] = 0xfffffffd;
  memset(&s, 0, sizeof(s)); reads = 0;
  assert(!shiba_inventory_read(memory, &s) && !s.num_buffers);
 }
 puts("inventory maximum graph, cycles, ABI gates and hostile payload pointers pass");
 return 0;
}
