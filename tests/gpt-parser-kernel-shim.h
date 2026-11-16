/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef GPT_PARSER_KERNEL_SHIM_H
#define GPT_PARSER_KERNEL_SHIM_H

/* Test-only kernel ABI: reads borrow bounded RAM sectors; no write API exists.
 * Allocation, CRC32/endian/GUID helpers, logs and partition publication are
 * modeled. This is not a block device, page cache, kernel boot or target
 * allocator/driver qualification.
 */
#include <ctype.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint8_t u8;
typedef uint16_t __le16;
typedef uint32_t u32;
typedef uint32_t __le32;
typedef uint64_t u64;
typedef uint64_t __le64;
typedef uint64_t sector_t;
typedef sector_t Sector;
typedef struct { u8 b[16]; } efi_guid_t;
#define __packed __attribute__((packed))
#define __init
#define __setup(name, callback)
#define GFP_KERNEL 0
#define KMALLOC_MAX_SIZE 1048576UL
#define SHIM_MAX_READS 256
#define SHIM_PARTITIONS 129
#define ARRAY_SIZE(array) (sizeof(array) / sizeof((array)[0]))
#define min(a, b) ((a) < (b) ? (a) : (b))
#define ADDPART_FLAG_RAID 1
#if __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
#define le16_to_cpu(value) (value)
#define le32_to_cpu(value) (value)
#define le64_to_cpu(value) (value)
#define cpu_to_le32(value) (value)
#else
#define le16_to_cpu(value) __builtin_bswap16(value)
#define le32_to_cpu(value) __builtin_bswap32(value)
#define le64_to_cpu(value) __builtin_bswap64(value)
#define cpu_to_le32(value) __builtin_bswap32(value)
#endif
#define EFI_GUID(a, b, c, d0, d1, d2, d3, d4, d5, d6, d7) \
    ((efi_guid_t){{(a) & 255, ((a) >> 8) & 255, ((a) >> 16) & 255, ((a) >> 24) & 255, \
                  (b) & 255, ((b) >> 8) & 255, (c) & 255, ((c) >> 8) & 255, \
                  d0, d1, d2, d3, d4, d5, d6, d7}})
#define NULL_GUID ((efi_guid_t){{0}})

struct block_device { const u8 *data; size_t bytes; };
struct request_queue { unsigned logical_block_size; };
struct gendisk;
struct block_device_operations {
    int (*alternative_gpt_sector)(struct gendisk *, sector_t *);
};
struct gendisk {
    struct block_device *part0;
    struct request_queue *queue;
    const struct block_device_operations *fops;
};
struct partition_meta_info { char uuid[37]; u8 volname[64]; };
struct shim_partition {
    sector_t from, size;
    unsigned flags;
    bool has_info;
    struct partition_meta_info info;
};
struct seq_buf { unsigned unused; };
struct parsed_partitions {
    struct gendisk *disk;
    unsigned limit;
    struct shim_partition parts[SHIM_PARTITIONS];
    struct seq_buf pp_buf;
};

static sector_t shim_reads[SHIM_MAX_READS];
static unsigned shim_read_count, shim_out_of_bounds, shim_read_limit_hits;
static unsigned shim_live_allocations, shim_allocation_denials;
static size_t shim_live_bytes, shim_peak_bytes;
static bool shim_bad_publication;
static char shim_warnings[8192];
static size_t shim_warning_length;
static bool shim_log_truncated;

static inline u64 div_u64(u64 value, unsigned divisor) { return value / divisor; }
static inline u64 bdev_nr_bytes(struct block_device *device) { return device->bytes; }
static inline unsigned queue_logical_block_size(struct request_queue *queue)
{ return queue->logical_block_size; }
static inline sector_t get_capacity(struct gendisk *disk) { return disk->part0->bytes / 512; }

static unsigned char *read_part_sector(struct parsed_partitions *state, sector_t sector, Sector *held)
{
    if (shim_read_count >= SHIM_MAX_READS) {
        shim_read_limit_hits++;
        return NULL;
    }
    shim_reads[shim_read_count++] = sector;
    if (sector >= state->disk->part0->bytes / 512) {
        shim_out_of_bounds++;
        return NULL;
    }
    *held = sector;
    return (unsigned char *)(state->disk->part0->data + sector * 512);
}
static inline void put_dev_sector(Sector held) { (void)held; }

struct shim_allocation { max_align_t alignment; size_t size; };
static void *shim_allocate(size_t size, bool zero)
{
    if (!size || size > KMALLOC_MAX_SIZE) {
        shim_allocation_denials++;
        return NULL;
    }
    struct shim_allocation *allocation = malloc(sizeof(*allocation) + size);
    if (!allocation)
        return NULL;
    allocation->size = size;
    shim_live_allocations++;
    shim_live_bytes += size;
    if (shim_live_bytes > shim_peak_bytes)
        shim_peak_bytes = shim_live_bytes;
    if (zero)
        memset(allocation + 1, 0, size);
    return allocation + 1;
}
static void shim_free(void *pointer)
{
    if (!pointer)
        return;
    struct shim_allocation *allocation = (struct shim_allocation *)pointer - 1;
    shim_live_bytes -= allocation->size;
    shim_live_allocations--;
    free(allocation);
}
#define kmalloc(size, flags) shim_allocate((size), false)
#define kzalloc_obj(object) shim_allocate(sizeof(object), true)
#define kfree(pointer) shim_free(pointer)

static u32 crc32(u32 crc, const void *buffer, unsigned long length)
{
    const u8 *bytes = buffer;
    for (unsigned long i = 0; i < length; i++) {
        crc ^= bytes[i];
        for (unsigned bit = 0; bit < 8; bit++)
            crc = (crc >> 1) ^ (0xedb88320U & (0U - (crc & 1)));
    }
    return crc;
}
static inline int efi_guidcmp(efi_guid_t left, efi_guid_t right)
{ return memcmp(&left, &right, sizeof(left)); }
static void efi_guid_to_str(const efi_guid_t *guid, char *output)
{
    const u8 *b = guid->b;
    snprintf(output, 37, "%02x%02x%02x%02x-%02x%02x-%02x%02x-%02x%02x-%02x%02x%02x%02x%02x%02x",
             b[3], b[2], b[1], b[0], b[5], b[4], b[7], b[6], b[8], b[9],
             b[10], b[11], b[12], b[13], b[14], b[15]);
}

static void shim_warn(const char *format, ...)
{
    size_t remaining = sizeof(shim_warnings) - shim_warning_length;
    va_list args;
    va_start(args, format);
    int count = vsnprintf(shim_warnings + shim_warning_length, remaining, format, args);
    va_end(args);
    if (count < 0 || (size_t)count >= remaining) {
        shim_log_truncated = true;
        return;
    }
    shim_warning_length += count;
}
static inline void shim_debug(const char *format, ...) { (void)format; }
#define pr_warn(...) shim_warn(__VA_ARGS__)
#define pr_debug(...) shim_debug(__VA_ARGS__)
static inline void seq_buf_puts(struct seq_buf *buffer, const char *text)
{ (void)buffer; (void)text; }
static void put_partition(struct parsed_partitions *state, unsigned number, sector_t start, sector_t size)
{
    if (!number || number >= state->limit || number >= SHIM_PARTITIONS ||
        start > get_capacity(state->disk) || size > get_capacity(state->disk) - start) {
        shim_bad_publication = true;
        return;
    }
    state->parts[number].from = start;
    state->parts[number].size = size;
}
static void shim_reset_reads_and_logs(void)
{
    shim_read_count = shim_out_of_bounds = shim_read_limit_hits = 0;
    shim_warning_length = 0;
    shim_warnings[0] = 0;
    shim_log_truncated = false;
}
#endif
