/* SPDX-License-Identifier: GPL-2.0-only */
/* Host model around extracted vendor C; no firmware, IRQ or MMIO ownership proof. */
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>

static unsigned int warnings, reads, writes, completions, calls;
static unsigned int expected_size, expected_word;
static int expected_lock;
static int *active_lock;
#define WARN_ON(x) do { if (x) warnings++; } while (0)
#define pr_debug(...) do { } while (0)
#define spin_lock_irqsave(lock, flags) do { \
 assert(!*(lock)); *(lock) = 1; (flags) = 0; } while (0)
#define spin_unlock_irqrestore(lock, flags) do { \
 assert(*(lock)); assert(!(flags)); *(lock) = 0; } while (0)
static unsigned int __raw_readl(unsigned int *p) { reads++; return *p; }
static void __raw_writel(unsigned int v, unsigned int *p) { writes++; *p = v; }
static void complete(int *wait) { (*wait)++; completions++; }
struct callback_info { void (*ipc_callback)(unsigned int *, unsigned int); };
struct list_head { struct callback_info *entries[2]; unsigned int count; };
#define list_for_each_entry(cb, head, member) \
 for (unsigned int item = 0; item < (head)->count && ((cb) = (head)->entries[item]); item++)
struct buff_info { unsigned int *front, *rear; void *base; unsigned int size, len; };
struct acpm_ipc_ch {
 unsigned int id, type; bool polling; int rx_lock, wait;
 struct buff_info rx_ch; unsigned int *cmd; struct list_head list;
};
#define TYPE_BUFFER 2

static void observe(unsigned int *cmd, unsigned int size)
{
 assert(*active_lock == expected_lock);
 assert(size == expected_size);
 if (size >= 4) assert(cmd[0] == expected_word);
 calls++;
}

static unsigned int log_calls, check_calls, wake_calls;
static void acpm_log_print(void) { log_calls++; }
struct aoc_prvdata { bool aoc_reset_done; int aoc_reset_wait_queue; };
static struct aoc_prvdata *aoc_platform_device;
#define platform_get_drvdata(device) (device)
static void wake_up(int *queue) { (*queue)++; wake_calls++; }

/* The SLC callback is actual C; its synchronous check is a counted boundary stub. */
struct slc_acpm_driver_data { int unused; };
static struct slc_acpm_driver_data slc_data;
static struct slc_acpm_driver_data *slc_acpm_driver_data = &slc_data;
#define pt_driver_log_module(...) do { } while (0)
static void slc_acpm_check(struct slc_acpm_driver_data *driver_data)
{ assert(driver_data == &slc_data); check_calls++; }

/* ACTUAL FUNCTIONS */

int main(void)
{
 unsigned int buffer_cases = 0, queue_cases = 0;
 unsigned int payload[128], cache[32], before[32];
 struct callback_info observer = { .ipc_callback = observe };
 struct callback_info no_callback = {0};
 struct acpm_ipc_ch ch = {
  .type = TYPE_BUFFER, .cmd = cache,
  .list = { .entries = { &observer, &no_callback }, .count = 2 },
 };
 active_lock = &ch.rx_lock;
 for (unsigned int size = 0; size <= 64; size++) {
  memset(cache, 0xa5, sizeof(cache));
  memcpy(before, cache, sizeof(cache));
  for (unsigned int j = 0; j < 128; j++) payload[j] = 0xf0000000 + j;
  ch.rx_ch = (struct buff_info) {
   .base = size ? payload : NULL, .size = size, .len = 1,
   /* NULL indices make an accidental index access fail under UBSan. */
  };
  warnings = reads = writes = completions = calls = 0;
  expected_lock = 0; expected_size = size; expected_word = payload[0];
  dequeue_policy(&ch);
  assert(calls == 1 && !ch.rx_lock);
  assert(!reads && !writes && !completions);
  assert(warnings == (size % 4 != 0));
  assert(!memcmp(cache, payload, size / 4 * 4));
  assert(!memcmp((char *)cache + size / 4 * 4,
                 (char *)before + size / 4 * 4, sizeof(cache) - size / 4 * 4));
  buffer_cases++;
 }
 /* Finite static queue fixtures contrast the separate vendor path. This does
  * not bound its while loop when firmware keeps moving front. */
 ch.type = 1;
 for (unsigned int len = 2; len <= 8; len++)
  for (unsigned int size = 4; size <= 16; size *= 2)
   for (unsigned int start = 0; start < len; start++)
    for (unsigned int count = 0; count < len; count++)
     for (unsigned int poll = 0; poll < 2; poll++) {
      unsigned int rear = start, front = (start + count) % len;
      for (unsigned int j = 0; j < 128; j++) payload[j] = 0x12345678;
      ch.rx_ch = (struct buff_info) {
       .base = payload, .size = size, .len = len, .front = &front, .rear = &rear,
      };
      ch.polling = poll;
      warnings = reads = writes = completions = calls = 0;
      expected_lock = 1; expected_size = size; expected_word = payload[0];
      dequeue_policy(&ch);
      assert(calls == count && !ch.rx_lock && !warnings);
      assert(rear == front && writes == count && reads == count + 2);
      assert(completions == (poll ? 0 : count));
      queue_cases++;
     }
 /* NULL payload proves the three small callbacks don't inspect cmd or size.
  * Wakeup/log/SLC work itself is stubbed; thermal stays source-inspected. */
 acpm_error_log_ipc_callback(NULL, 0);
 assert(log_calls == 1);
 acpm_aoc_reset_callback(NULL, 0);
 assert(!wake_calls);
 struct aoc_prvdata aoc = {0};
 aoc_platform_device = &aoc;
 acpm_aoc_reset_callback(NULL, 0);
 assert(aoc.aoc_reset_done && aoc.aoc_reset_wait_queue == 1 && wake_calls == 1);
 slc_acpm_ipc_callback(NULL, 0);
 assert(check_calls == 1);
 printf("vendor buffer: %u lengths, %u static queue cases, log/AoC/SLC callbacks pass\n",
        buffer_cases, queue_cases);
 return 0;
}
