"""Run the S3C64XX chip-select writes and transfer ordering against modeled MMIO."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

source = (Path(sys.argv[1]) / "drivers/spi/spi-s3c64xx.c").read_text()
transfer = re.search(r"static int s3c64xx_spi_transfer_one\(.*?\n\}", source, re.S).group()
manual = re.search(r"static bool s3c64xx_spi_manual_cs\(.*?\n\}", source, re.S)
set_cs = re.search(r"static void s3c64xx_spi_set_cs\(.*?\n\}", source, re.S).group()
prepare = transfer.split('"shiba,touch-probe");', 1)[1].split("\n\tdo {", 1)[0]
start = transfer.split("/* Start the signals */", 1)[1].split("if (trace_pio && !status)", 1)[0]
finish = transfer.split("/* Keep software CS asserted across FIFO chunks. */", 1)[1]
finish = finish.split("\n\t\tif (trace_pio)", 1)[0]

prefix = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>

typedef uint32_t u32;
#define S3C64XX_SPI_QUIRK_CS_AUTO (1 << 1)
#define S3C64XX_SPI_CS_REG 0x0c
#define S3C64XX_SPI_CS_SIG_INACT 1
#define S3C64XX_SPI_CS_AUTO (1 << 1)
#define S3C64XX_SPI_CS_NSC_CNT_2 (2 << 4)
#define IS_ERR_OR_NULL(p) (!(p) || (uintptr_t)(p) >= (uintptr_t)-4095)

struct device { int unused; };
struct s3c64xx_spi_csinfo { unsigned int fb_delay; bool manual_cs; };
struct s3c64xx_spi_port_config { unsigned int quirks; };
struct s3c64xx_spi_info { bool no_cs; };
struct s3c64xx_spi_driver_data {
    unsigned char *regs;
    struct s3c64xx_spi_info *cntrlr_info;
    const struct s3c64xx_spi_port_config *port_conf;
};
struct spi_controller { struct s3c64xx_spi_driver_data *data; };
struct spi_device { struct spi_controller *controller; struct device dev; void *controller_data; };
struct spi_transfer { unsigned int len; };

static struct s3c64xx_spi_driver_data *spi_controller_get_devdata(struct spi_controller *ctlr)
{
    return ctlr->data;
}

static unsigned char registers[16];
static unsigned int events[8], event_count;
static u32 chip_select;
static int start_error, wait_error;
enum { DATAPATH = 0xff };

static u32 readl(const void *address)
{
    assert(address == registers + S3C64XX_SPI_CS_REG);
    return chip_select;
}

static void writel(u32 value, void *address)
{
    assert(address == registers + S3C64XX_SPI_CS_REG && event_count < 8);
    chip_select = value;
    events[event_count++] = value;
}

static int s3c64xx_enable_datapath(struct s3c64xx_spi_driver_data *sdd,
                                 struct spi_transfer *xfer, int use_dma, u32 *packet_load)
{
    assert(!use_dma && event_count < 8);
    events[event_count++] = DATAPATH;
    return start_error;
}

"""

suffix = r"""
static int transaction(struct spi_device *spi, bool manual_cs, unsigned int target_len)
{
    struct s3c64xx_spi_driver_data *sdd = spi_controller_get_devdata(spi->controller);
    struct spi_transfer xfer_storage = { .len = 13 }, *xfer = &xfer_storage;
    const int use_dma = 0;
    u32 packet_load;
    bool release_cs;
    int status;
PREPARE
	{
START
	}
	if (status)
		return status;
	status = wait_error;
	{
FINISH
	}
    return status;
}

int main(void)
{
    struct s3c64xx_spi_port_config port = { .quirks = S3C64XX_SPI_QUIRK_CS_AUTO };
    struct s3c64xx_spi_info info = {0};
    struct s3c64xx_spi_driver_data sdd = { registers, &info, &port };
    struct spi_controller controller = { .data = &sdd };
    struct s3c64xx_spi_csinfo target = { .manual_cs = true };
    struct spi_device spi = { .controller = &controller, .controller_data = &target };

    chip_select = 0x23;
    assert(transaction(&spi, true, 0) == 0);
    assert(event_count == 4 && events[0] == 1 && events[1] == DATAPATH &&
           events[2] == 0 && events[3] == 1 && chip_select == 1);

    event_count = 0;
    start_error = -EIO;
    assert(transaction(&spi, true, 0) == -EIO);
    assert(event_count == 3 && events[0] == 1 && events[1] == DATAPATH &&
           events[2] == 1 && chip_select == 1);

    event_count = 0;
    start_error = 0;
    wait_error = -EIO;
    assert(transaction(&spi, true, 26) == -EIO);
    assert(event_count == 4 && events[2] == 0 && events[3] == 1 && chip_select == 1);

    event_count = 0;
    wait_error = 0;
    assert(transaction(&spi, true, 26) == 0);
    assert(event_count == 3 && events[2] == 0 && chip_select == 0);
    s3c64xx_spi_set_cs(&spi, false);

    event_count = 0;
    info.no_cs = true;
    assert(transaction(&spi, true, 0) == 0);
    assert(event_count == 1 && events[0] == DATAPATH);
    info.no_cs = false;

    event_count = 0;
    spi.controller_data = NULL;
    assert(transaction(&spi, false, 0) == 0);
    assert(event_count == 2 && events[0] == 0x23 && events[1] == DATAPATH);

    event_count = 0;
    port.quirks = 0;
    assert(transaction(&spi, false, 0) == 0);
    assert(event_count == 2 && events[0] == 0 && events[1] == DATAPATH);
    puts("SPI20 chip select: signed manual ordering, idle, start failure and legacy paths passed");
}
"""

suffix = suffix.replace("PREPARE", prepare).replace("START", start).replace("FINISH", finish)
with tempfile.TemporaryDirectory(prefix="shiba-spi20-manual-cs-") as directory:
    program = Path(directory) / "cs.c"
    binary = program.with_suffix("")
    program.write_text("\n".join((prefix, manual.group() if manual else "", set_cs, suffix)))
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all", str(program), "-o", str(binary)],
                   check=True)
    subprocess.run([str(binary)], check=True)
