// SPDX-License-Identifier: GPL-2.0-only
/* Exercise the actual PID 1 framebuffer checks without opening a device. */
#include <assert.h>
#include <fcntl.h>
#include <linux/fb.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <sys/ioctl.h>

static int logfd = 2;
static unsigned int reads, writes, commits;
static struct fb_fix_screeninfo fix = {
	.id = "simpledrmdrmfb", .type = FB_TYPE_PACKED_PIXELS, .visual = FB_VISUAL_TRUECOLOR,
	.line_length = 4320, .smem_len = 10368000,
};
static struct fb_var_screeninfo var = {
	.xres = 1080, .xres_virtual = 1080, .yres = 2400, .yres_virtual = 2400,
	.bits_per_pixel = 32, .red = { 16, 8 }, .green = { 8, 8 }, .blue = { 0, 8 },
};
static enum { GOOD, SHORT_WRITE, SHORT_READ, BAD_PIXEL, MODE_FAIL, DBV_FAIL } fault;
static unsigned int pixel;

static int query(int fd, int cmd, void *out)
{
	assert(fd == 7);
	switch (cmd) {
	case FBIOGET_FSCREENINFO:
		memcpy(out, &fix, sizeof(fix));
		return 0;
	case FBIOGET_VSCREENINFO:
		memcpy(out, &var, sizeof(var));
		return 0;
	case FBIOPUT_VSCREENINFO: {
		struct fb_var_screeninfo requested = *(struct fb_var_screeninfo *)out;
		assert(requested.activate == (FB_ACTIVATE_NOW | FB_ACTIVATE_FORCE));
		requested.activate = var.activate;
		assert(!memcmp(&requested, &var, sizeof(var)));
		commits++;
		return fault == MODE_FAIL ? -1 : 0;
	}
	default:
		assert(false);
	}
}

static ssize_t submit(int fd, unsigned int *data, size_t size, off_t pos)
{
	assert(fd == 7 && size == 10368000 && !pos);
	writes++;
	pixel = data[0];
	for (size_t i = 1; i < size / sizeof(*data); ++i)
		assert(data[i] == pixel);
	return size - (fault == SHORT_WRITE);
}

static ssize_t recover(int fd, unsigned int *data, size_t size, off_t pos)
{
	assert(fd == 7 && size == 10368000 && !pos);
	reads++;
	for (size_t i = 0; i < size / sizeof(*data); ++i) {
		assert(!data[i]);
		data[i] = pixel;
	}
	if (fault == BAD_PIXEL)
		data[size / sizeof(*data) - 1] ^= 1;
	return size - (fault == SHORT_READ);
}

static bool read_attr(const char *path, const char *expected)
{
	if (strstr(path, "actual_brightness") && fault == DBV_FAIL)
		return false;
	return !strstr(path, "/brightness") || !strcmp(expected, "1432\n");
}

#define SHIBA_RAM_KEY_WAKE 1
#define SHIBA_UFS_DEVICE_SLEEP 1
#define open(path, flags) (assert(!strcmp(path, "/dev/fb0") ? ((flags) & O_NOFOLLOW) : \
				     ((flags) & O_ACCMODE) == O_RDONLY), 7)
#define read(fd, buf, len) (assert((fd) == 7 && (len) > 5), memcpy(buf, "1432\n", 5), 5)
#define close(fd) assert((fd) == 7)
#define usleep(us) assert((us) > 0)
#define ioctl query
#define pread recover
#define pwrite submit
#include "display.h"

int main(void)
{
	assert(check_display(0) && check_display(1));
	assert(commits == 1 && writes == 2 && reads == 2 && pixel == 0xff1643ab);
	assert(check_display(2));
	assert(commits == 1 && writes == 3 && reads == 3 && pixel == 0xff009340);
	var.transp = (struct fb_bitfield){ .offset = 24, .length = 8 };
	assert(display_mode(&fix, &var));
#define REJECT(member) do { member++; assert(!check_display(0)); member--; } while (0)
	REJECT(fix.id[0]);
	REJECT(fix.type);
	REJECT(fix.visual);
	REJECT(fix.line_length);
	REJECT(fix.smem_len);
	REJECT(var.xres);
	REJECT(var.yres);
	REJECT(var.xres_virtual);
	REJECT(var.yres_virtual);
	REJECT(var.xoffset);
	REJECT(var.yoffset);
	REJECT(var.bits_per_pixel);
	REJECT(var.rotate);
	REJECT(var.grayscale);
	REJECT(var.nonstd);
	REJECT(var.transp.length);
	REJECT(var.red.msb_right);
	REJECT(var.green.offset);
	REJECT(var.blue.length);
	assert(writes == 3 && commits == 1);
	for (fault = SHORT_WRITE; fault <= DBV_FAIL; fault++)
		assert(!check_display(0));
	return 0;
}
