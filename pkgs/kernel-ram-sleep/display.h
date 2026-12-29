/* SPDX-License-Identifier: GPL-2.0-only */
/* RAM test only. Keep the bootloader's mode and use the simpledrm fbdev client. */
#if !defined(SHIBA_RAM_KEY_WAKE) || !defined(SHIBA_UFS_DEVICE_SLEEP)
#error "Display test requires Power wake with UFS device sleep"
#endif

#include <linux/fb.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/ioctl.h>

#define SHORELINE "/sys/class/backlight/shoreline/"
#define CONNECTOR "/sys/class/drm/card0-Unknown-1/"
#define WIDTH 1080
#define HEIGHT 2400
#define STRIDE (WIDTH * sizeof(uint32_t))

static bool channel(struct fb_bitfield field, unsigned int offset)
{
	return field.offset == offset && field.length == 8 && !field.msb_right;
}

static bool display_mode(const struct fb_fix_screeninfo *fix, const struct fb_var_screeninfo *var)
{
	return !strncmp(fix->id, "simpledrmdrmfb", sizeof(fix->id)) &&
	       fix->type == FB_TYPE_PACKED_PIXELS && fix->visual == FB_VISUAL_TRUECOLOR &&
	       fix->line_length == STRIDE && fix->smem_len == STRIDE * HEIGHT &&
	       var->xres == WIDTH && var->yres == HEIGHT && var->xres_virtual == WIDTH &&
	       var->yres_virtual == HEIGHT && !var->xoffset && !var->yoffset &&
	       !var->rotate && !var->grayscale && !var->nonstd && var->bits_per_pixel == 32 &&
	       channel(var->red, 16) && channel(var->green, 8) && channel(var->blue, 0) &&
	       (!var->transp.length || channel(var->transp, 24));
}

static bool show_frame(int fd, unsigned int step)
{
	static uint32_t frame[WIDTH * HEIGHT];
	const uint32_t color = step == 2 ? 0xff009340 : 0xff1643ab;
	struct fb_fix_screeninfo fix = {};
	struct fb_var_screeninfo var = {};

	if (ioctl(fd, FBIOGET_FSCREENINFO, &fix) || ioctl(fd, FBIOGET_VSCREENINFO, &var) ||
	    !display_mode(&fix, &var))
		return false;

	/* This profile has no fbcon. Commit the existing mode once. */
	if (!step) {
		var.activate = FB_ACTIVATE_NOW | FB_ACTIVATE_FORCE;
		if (ioctl(fd, FBIOPUT_VSCREENINFO, &var) || !display_mode(&fix, &var))
			return false;
	}
	for (size_t i = 0; i < WIDTH * HEIGHT; i++)
		frame[i] = color;
	if (pwrite(fd, frame, sizeof(frame), 0) != sizeof(frame))
		return false;
	/* Let the deferred fbdev damage reach simpledrm. Reading the client
	 * buffer back tests its contents. Check the panel separately by eye.
	 */
	usleep(150000);
	memset(frame, 0, sizeof(frame));
	if (pread(fd, frame, sizeof(frame), 0) != sizeof(frame))
		return false;
	for (size_t i = 0; i < WIDTH * HEIGHT; i++)
		if (frame[i] != color)
			return false;
	return true;
}

static bool check_display(unsigned int step)
{
	static unsigned int inherited;
	char line[16];
	int fd = open("/dev/fb0", O_RDWR | O_CLOEXEC | O_NOFOLLOW);

	if (fd < 0)
		return false;
	bool ok = show_frame(fd, step);
	close(fd);
	if (!ok || !read_attr(CONNECTOR "enabled", "enabled\n") ||
	    !read_attr(CONNECTOR "dpms", "On\n") ||
	    !read_attr(SHORELINE "max_brightness", "3514\n") ||
	    !read_attr(SHORELINE "bl_power", "0\n"))
		return false;

	if (!step) {
		fd = open(SHORELINE "brightness", O_RDONLY | O_CLOEXEC);
		if (fd < 0)
			return false;
		ssize_t n = read(fd, line, sizeof(line));
		close(fd);
		if (n < 4 || n > 5 || line[n - 1] != '\n')
			return false;
		line[n - 1] = 0;
		if (strspn(line, "0123456789") != (size_t)n - 1)
			return false;
		inherited = strtoul(line, NULL, 10);
		if (inherited < 209 || inherited > 3514)
			return false;
	}
	snprintf(line, sizeof(line), "%u\n", inherited);
	if (!read_attr(SHORELINE "brightness", line) ||
	    !read_attr(SHORELINE "actual_brightness", line))
		return false;
	dprintf(logfd, "<5>shiba-ram-init: display step=%u dbv=%u frame=%s\n",
		step, inherited, step == 2 ? "green" : "blue");
	return true;
}
