"""Check the Zuma SPI port config and its clock programming, from the actual source.

The Shiba CMU provider is a read-only placeholder, so the controller must
program its own PSR divider and enable the block clock (clk_from_cmu=false).
With clk_from_cmu=true the driver would leave CLK_CFG at zero, which the
display-touch-6 trial observed alongside a data path that never shifted.
Argument: the s3c64xx driver source.
"""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

source_path = Path(sys.argv[1])
text = source_path.read_text()

config = re.search(r'zuma_spi_port_config = \{(.*?)\n\};', text, re.S)
assert config, 'zuma_spi_port_config not found'
fields = dict(re.findall(r'\.(\w+)\s*=\s*([^,]+),', config.group(1)))
assert fields['clk_from_cmu'].strip() == 'false', fields['clk_from_cmu']
assert fields['clk_div'].strip() == '4'
assert fields['high_speed'].strip() == 'true'
assert fields['has_loopback'].strip() == 'true'

body = re.search(r'static int s3c64xx_spi_config\(.*?\n\}', text, re.S).group(0)
# Both clock branches must exist and be driven by clk_from_cmu.
assert 'if (sdd->port_conf->clk_from_cmu)' in body
assert 'val |= S3C64XX_SPI_ENCLK_ENABLE;' in body
assert 'val |= ((clk_get_rate(sdd->src_clk) / sdd->cur_speed / div - 1)' in body

transfer = re.search(r'static int s3c64xx_spi_transfer_one\(.*?\n\}', text, re.S).group(0)
configure = transfer.split('reinit_completion(&sdd->xfer_completion);', 1)[1]
configure = configure.split('if (!is_polling(sdd)', 1)[0]

setup = re.search(r'static int s3c64xx_spi_setup\(.*?\n\}', text, re.S).group(0)
rate_check = setup.split('/* Check if we can provide the requested rate */', 1)[1]
rate_check = rate_check.split('s3c64xx_spi_set_cs(spi, false);', 1)[0]

# Model the register value the driver would program for a 1 MHz request.
prefix = r"""
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
typedef uint8_t u8;
typedef uint32_t u32;
#define S3C64XX_SPI_CLK_CFG 0x04
#define S3C64XX_SPI_ENCLK_ENABLE (1<<8)
#define S3C64XX_SPI_PSR_MASK 0xff
static u32 clk_cfg;
static u32 readl(u32 *p) { assert(p == &clk_cfg); return clk_cfg; }
static void writel(u32 v, u32 *p) { assert(p == &clk_cfg); clk_cfg = v; }
static unsigned long src_rate = 399360000;
static unsigned long clk_get_rate(void *c) { (void)c; return src_rate; }

#define SPI_CPHA (1u << 0)
#define SPI_LOOP (1u << 5)
struct spi_device { u32 mode, max_speed_hz; };
struct spi_transfer { unsigned int speed_hz; u8 bits_per_word; };
struct s3c64xx_spi_driver_data {
    unsigned int cur_mode, cur_bpw, cur_speed;
    void *src_clk;
    struct port { int clk_from_cmu; } *port_conf;
};
static unsigned int calls, programmed_mode;
static int clock_error;

static int s3c64xx_spi_config(struct s3c64xx_spi_driver_data *sdd)
{
    calls++;
    if (clock_error)
        return clock_error;
    programmed_mode = sdd->cur_mode;
    return 0;
}

static int configure_transfer(struct s3c64xx_spi_driver_data *sdd,
                              const struct spi_device *spi,
                              const struct spi_transfer *xfer)
{
    int status;
    u32 speed;
    u8 bpw;
""" + configure + r"""
    return 0;
}

static void check_mode_cache(void)
{
    struct s3c64xx_spi_driver_data sdd = {0};
    const struct spi_transfer xfer = { .speed_hz = 1000000, .bits_per_word = 8 };
    struct spi_device spi = { .mode = SPI_LOOP };

    assert(configure_transfer(&sdd, &spi, &xfer) == 0);
    assert(calls == 1 && programmed_mode == SPI_LOOP);
    spi.mode = 0;
    assert(configure_transfer(&sdd, &spi, &xfer) == 0);
    assert(calls == 2 && programmed_mode == 0);
    assert(configure_transfer(&sdd, &spi, &xfer) == 0);
    assert(calls == 2);

    spi.mode = SPI_CPHA;
    clock_error = -EIO;
    assert(configure_transfer(&sdd, &spi, &xfer) == -EIO);
    clock_error = 0;
    assert(configure_transfer(&sdd, &spi, &xfer) == 0);
    assert(calls == 4 && programmed_mode == SPI_CPHA);
    puts("Zuma SPI: same-speed mode switch and configuration retry passed");
}
"""
suffix = r"""
/* Exercise the actual setup rounding before the RAM message guard runs. */
static u32 identity_rate(unsigned long source)
{
    struct port zuma = {0};
    struct s3c64xx_spi_driver_data host = { .port_conf = &zuma }, *sdd = &host;
    struct spi_device touch = { .max_speed_hz = 6240000 }, *spi = &touch;
    int div = 4, err;

    src_rate = source;
#define dev_err(...) ((void)0)
""" + rate_check + r"""
#undef dev_err
    return spi->max_speed_hz;
setup_exit:
    assert(err == -EINVAL);
    return 0;
}

int main(void) {
    /* The driver's non-CMU branch, as written in s3c64xx_spi_config(). */
    const int div = 4;
    const unsigned long cur_speed = 1000000;
    u32 val;
    clk_cfg = 0;
    val = readl(&clk_cfg);
    val &= ~S3C64XX_SPI_PSR_MASK;
    val |= ((clk_get_rate(0) / cur_speed / div - 1) & S3C64XX_SPI_PSR_MASK);
    writel(val, &clk_cfg);
    val = readl(&clk_cfg);
    val |= S3C64XX_SPI_ENCLK_ENABLE;
    writel(val, &clk_cfg);
    u32 psr = clk_cfg & S3C64XX_SPI_PSR_MASK;
    assert((clk_cfg & S3C64XX_SPI_ENCLK_ENABLE) && psr == 98);
    unsigned long rate = clk_get_rate(0) / div / (psr + 1);
    assert(rate == 1008484 && rate <= 1000000 * 2);
    printf("zuma SPI: clk_from_cmu=false, PSR=%u, enable set, %lu Hz from %lu Hz\n",
           psr, rate, clk_get_rate(0));
    check_mode_cache();
    assert(identity_rate(66624000) == 5552000);
    assert(identity_rate(399360000) == 6240000);
    puts("Zuma SPI: only IPCLK preserves the 6.24 MHz identity request");
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix='shiba-spi-zuma-') as directory:
    directory = Path(directory)
    c = directory / 'test.c'
    exe = directory / 'test'
    c.write_text(prefix + suffix)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    str(c), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
