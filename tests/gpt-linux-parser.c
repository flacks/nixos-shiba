/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Whole pinned efi.h / efi.c are inserted by the runner after include removal.
 * Every other source byte is retained. The two calls separately observe header
 * selection and the public efi_partition() output, using identical RAM bytes.
 * stdin must be a pipe containing one bounded synthetic image. No path input,
 * file open, block write callback, mount or kernel operation is available.
 */
#include "gpt-parser-kernel-shim.h"
#include <errno.h>
#include <sys/stat.h>
#include <unistd.h>

/* ACTUAL_EFI_HEADER */
/* ACTUAL_EFI_PARSER */

_Static_assert(sizeof(gpt_header) == 92, "GPT header ABI differs");
_Static_assert(sizeof(gpt_entry) == 128, "GPT entry ABI differs");
_Static_assert(sizeof(legacy_mbr) == 512, "PMBR ABI differs");

static void json_string(const char *text)
{
    putchar('"');
    for (const unsigned char *p = (const unsigned char *)text; *p; p++) {
        if (*p == '"' || *p == '\\')
            printf("\\%c", *p);
        else if (*p < 32)
            printf("\\u%04x", *p);
        else
            putchar(*p);
    }
    putchar('"');
}
static void json_reads(const sector_t *reads, unsigned count)
{
    putchar('[');
    for (unsigned i = 0; i < count; i++)
        printf("%s%" PRIu64, i ? "," : "", reads[i]);
    putchar(']');
}

int main(int argc, char **argv)
{
    if (argc != 3 || (strcmp(argv[1], "4096") && strcmp(argv[1], "512")) ||
        (strcmp(argv[2], "0") && strcmp(argv[2], "1"))) {
        fputs("Expected logical block size 4096 or 512 and force flag 0 or 1\n", stderr);
        return 64;
    }
    struct stat input_stat;
    if (fstat(STDIN_FILENO, &input_stat) || !S_ISFIFO(input_stat.st_mode)) {
        fputs("Synthetic RAM input must arrive through a pipe\n", stderr);
        return 64;
    }
    unsigned block_size = !strcmp(argv[1], "4096") ? 4096 : 512;
    size_t expected_size = 256 * block_size, length = 0;
    unsigned char *image = malloc(expected_size + 1);
    unsigned char *original = malloc(expected_size);
    if (!image || !original) {
        free(image);
        free(original);
        return 70;
    }
    while (length <= expected_size) {
        ssize_t count = read(STDIN_FILENO, image + length, expected_size + 1 - length);
        if (count < 0 && errno == EINTR)
            continue;
        if (count < 0) {
            free(image);
            free(original);
            return 74;
        }
        if (!count)
            break;
        length += count;
    }
    const efi_guid_t synthetic_guid = EFI_GUID(0x11111111, 0x2222, 0x4333,
                                              0x84, 0x44, 0x55, 0x55, 0x55, 0x55, 0x55, 0x55);
    if (length != expected_size ||
        memcmp(image + block_size + offsetof(gpt_header, disk_guid), &synthetic_guid, sizeof(synthetic_guid)) ||
        memcmp(image + 255 * block_size + offsetof(gpt_header, disk_guid), &synthetic_guid, sizeof(synthetic_guid))) {
        fputs("Refused non-fixture geometry or synthetic GUID cohort\n", stderr);
        free(image);
        free(original);
        return 64;
    }
    memcpy(original, image, length);
    struct block_device device = { .data = image, .bytes = length };
    struct request_queue queue = { .logical_block_size = block_size };
    const struct block_device_operations operations = { .alternative_gpt_sector = NULL };
    struct gendisk disk = { .part0 = &device, .queue = &queue, .fops = &operations };
    struct parsed_partitions state = { .disk = &disk, .limit = SHIM_PARTITIONS };
    if (!strcmp(argv[2], "1"))
        force_gpt_fn(NULL);

    gpt_header *header = NULL;
    gpt_entry *entries = NULL;
    int found = find_valid_gpt(&state, &header, &entries);
    u64 selected = found ? le64_to_cpu(header->my_lba) : UINT64_MAX;
    kfree(entries);
    kfree(header);
    if (shim_live_allocations)
        return 70;
    sector_t selection_reads[SHIM_MAX_READS];
    unsigned selection_count = shim_read_count;
    memcpy(selection_reads, shim_reads, selection_count * sizeof(*selection_reads));
    unsigned probe_oob = shim_out_of_bounds, probe_limit = shim_read_limit_hits;
    shim_reset_reads_and_logs();
    int result = efi_partition(&state);
    printf("{\"result\":%d,\"selected_header_lba\":", result);
    if (selected == UINT64_MAX)
        fputs("null", stdout);
    else
        printf("%" PRIu64, selected);
    printf(",\"capacity_512_sectors\":%" PRIu64 ",\"selection_reads\":", get_capacity(&disk));
    json_reads(selection_reads, selection_count);
    fputs(",\"partition_reads\":", stdout);
    json_reads(shim_reads, shim_read_count);
    printf(",\"input_unchanged\":%s,\"live_allocations\":%u,\"peak_allocation_bytes\":%zu,"
           "\"allocation_denials\":%u,\"out_of_bounds_reads\":%u,\"read_limit_hits\":%u,"
           "\"bad_publication\":%s,\"log_truncated\":%s,\"efi_c_sha256\":\"%s\",\"efi_h_sha256\":\"%s\",\"warnings\":",
           memcmp(image, original, length) ? "false" : "true", shim_live_allocations, shim_peak_bytes,
           shim_allocation_denials, probe_oob + shim_out_of_bounds, probe_limit + shim_read_limit_hits,
           shim_bad_publication ? "true" : "false", shim_log_truncated ? "true" : "false",
           GPT_C_SHA256, GPT_H_SHA256);
    json_string(shim_warnings);
    fputs(",\"partitions\":[", stdout);
    unsigned emitted = 0;
    for (unsigned i = 1; i < state.limit; i++) {
        const struct shim_partition *part = &state.parts[i];
        if (!part->size)
            continue;
        printf("%s{\"number\":%u,\"start_512_sectors\":%" PRIu64 ",\"size_512_sectors\":%" PRIu64 ",\"name\":",
               emitted++ ? "," : "", i, part->from, part->size);
        json_string((const char *)part->info.volname);
        fputs(",\"uuid\":", stdout);
        json_string(part->info.uuid);
        putchar('}');
    }
    puts("]}");
    free(original);
    free(image);
    return 0;
}
