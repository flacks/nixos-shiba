"""Check the actual PIO packet-count writes with modeled S3C64XX registers."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

source = (Path(sys.argv[1]) / "drivers/spi/spi-s3c64xx.c").read_text()
datapath = re.search(r"static int s3c64xx_enable_datapath\(.*?\n\}", source, re.S).group()
pio = datapath.split("\n\t} else {", 1)[1].split("\n\t}\n", 1)[0]

prefix = r"""
#include <assert.h>
#include <stdint.h>
#include <stdio.h>

typedef uint32_t u32;
#define __iomem
#define S3C64XX_SPI_CH_RXCH_ON (1u << 1)
#define S3C64XX_SPI_PACKET_CNT 0x20
#define S3C64XX_SPI_PACKET_CNT_EN (1u << 16)
#define S3C64XX_SPI_PACKET_CNT_MASK 0xffffu
#define S3C64XX_SPI_QUIRK_PIO_PACKET_CNT_STAGED (1u << 2)

struct port_config { unsigned int quirks; };
struct s3c64xx_spi_driver_data { struct port_config *port_conf; unsigned int cur_bpw; };
struct spi_transfer { unsigned int len; };
static unsigned char registers[64];
static unsigned int reads, writes;
static u32 reg_value;
static int staged;
static u32 expected_count, initial;

static u32 __attribute__((unused)) readl(const void *address)
{
    assert(address == registers + S3C64XX_SPI_PACKET_CNT && staged);
    if (reads++ == 0)
        assert(writes == 0 && reg_value == initial);
    else
        assert(reads == 2 && writes == 2 && reg_value == expected_count);
    return reg_value;
}

static void writel(u32 value, void *address)
{
    assert(address == registers + S3C64XX_SPI_PACKET_CNT);
    if (staged && writes == 0)
        assert(reads == 1 && value == (initial & ~S3C64XX_SPI_PACKET_CNT_EN));
    else if (staged && writes == 1)
        assert(reads == 1 && value == expected_count);
    else {
        assert(writes == (staged ? 2u : 0u) && reads == (staged ? 2u : 0u));
        assert(value == (expected_count | S3C64XX_SPI_PACKET_CNT_EN));
    }
    writes++;
    reg_value = value;
}
"""

suffix = r"""
static void program_pio(struct s3c64xx_spi_driver_data *sdd, struct spi_transfer *xfer,
                        u32 *packet_load)
{
    void *regs = registers;
    u32 chcfg = 0;
    (void)packet_load;
PIO
    assert(chcfg == S3C64XX_SPI_CH_RXCH_ON);
}

static void check(int use_staged, unsigned int len, unsigned int bpw, u32 old, u32 count)
{
    struct port_config port = { .quirks = use_staged ? S3C64XX_SPI_QUIRK_PIO_PACKET_CNT_STAGED : 0 };
    struct s3c64xx_spi_driver_data sdd = { .port_conf = &port, .cur_bpw = bpw };
    struct spi_transfer xfer = { .len = len };
    u32 load = 0xdeadbeef;

    staged = use_staged;
    expected_count = count;
    initial = reg_value = old;
    reads = writes = 0;
    program_pio(&sdd, &xfer, &load);
    assert(writes == (staged ? 3u : 1u));
    assert(reg_value == (count | S3C64XX_SPI_PACKET_CNT_EN));
    assert(load == (staged ? count : 0xdeadbeef));
}

int main(void)
{
    check(1, 13, 8, 0x1001f, 13);
    check(1, 13, 8, 0, 13);
    check(1, 16, 16, 0x10009, 8);
    check(1, 28, 32, 0x10007, 7);
    check(0, 13, 8, 0x1001f, 13);
    puts("SPI20 PIO packet count: clear, load, readback and enable passed");
}
"""

with tempfile.TemporaryDirectory(prefix="shiba-spi20-packet-count-") as tmp:
    program = Path(tmp) / "test.c"
    binary = program.with_suffix("")
    program.write_text(prefix + suffix.replace("\nPIO\n", pio + "\n"))
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all", str(program),
                    "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)

zuma = re.search(r"zuma_spi_port_config = \{.*?\n\};", source, re.S).group()
assert "S3C64XX_SPI_QUIRK_PIO_PACKET_CNT_STAGED" in zuma
