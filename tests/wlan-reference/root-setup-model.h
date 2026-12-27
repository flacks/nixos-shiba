// SPDX-License-Identifier: GPL-2.0-only
/* Compare the target PCI core and the isolated DBI test against one trace.
 * Only the PCI core model may issue the last request (PME status is W1C).
 */
static const struct root_request {
    unsigned int offset, width, value;
} root_requests[] = {
    {0x8c, 2, 0x10}, {4, 2, 0x400}, {4, 2, 0},
    {0x10, 4, ~0U}, {0x10, 4, 4}, {0x14, 4, ~0U}, {0x14, 4, 0},
    {0x38, 4, 0xfffff800}, {0x38, 4, 0}, {0x1c, 2, 0xe0f0}, {0x1c, 2, 0},
    {0x28, 4, ~0U}, {0x28, 4, 0}, {0x3e, 2, 2}, {0x44, 2, 0x8008},
};
