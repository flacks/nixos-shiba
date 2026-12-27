#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Host checks only. No USB access, firmware or device credentials needed.
set -eu
if [ "$#" -ne 3 ]; then
    echo "usage: $0 linux-shiba-tree mobile-touch-root-source ruby-executable" >&2
    exit 2
fi
kernel=$(realpath "$1")
mobile=$(realpath "$2")
ruby=$(command -v "$3")
cd "$(dirname "$0")/.."

python3 -B tests/handheld-slots.py
python3 -B tests/handheld-uart.py
python3 -B tests/handheld-boot.py
python3 -B tests/handheld-reboot-mode.py "$kernel"
perl tests/handheld-side-keys.pl
python3 -B tests/handheld-gauge.py "$kernel"
python3 -B tests/handheld-gauge-report.py
python3 -I -B tests/handheld-wlan-firmware.py
python3 -B tests/handheld-wlan-pcie.py "$kernel"
python3 -B tests/handheld-wlan-clocks.py "$kernel"
python3 -B tests/handheld-wlan-phy.py "$kernel"
python3 -B tests/handheld-wlan-power.py "$kernel"
python3 -B tests/wlan-reference/test-pci-probe.py "$kernel"
python3 -B tests/wlan-reference/test-erom2.py
python3 -B tests/wlan-reference/test-clock.py
python3 -B tests/wlan-reference/test-power.py
python3 -B tests/wlan-reference/test-isolation.py
python3 -B tests/wlan-reference/test-shutdown.py
sh -n tools/shiba-wlan-pcie.sh
python3 -B tests/handheld-reconnect.py "$kernel"
python3 -B tests/handheld-early-usb.py
"$ruby" tests/handheld-early-usb.rb "$mobile"
sh -n tools/shiba-handheld-usb.sh
python3 -B tests/handheld-confirm.py "$kernel"
python3 -B tests/handheld-keymint.py "$kernel"
python3 -B tests/handheld-keymint-root.py "$kernel"
python3 -B tests/handheld-keymint-ram.py
"$ruby" tests/handheld-keymint-stage.rb "$mobile"
python3 -B tests/handheld-keymint-stage.py
bash -n tools/shiba-keymint-inventory.sh
python3 -B tests/handheld-keymint-readiness.py
python3 -B tests/keymint-reference/simulator.py
python3 -B tests/keymint-reference/ufs_queue.py "$kernel"
python3 -B tests/keymint-reference/ufs_ready.py "$kernel"
python3 -B tests/keymint-reference/rpmb_reader.py "$kernel"
if [ -n "${SHIBA_AOSP_KEYMINT:-}" ]; then
    bash tests/keymint-reference/run.sh "$kernel" "$SHIBA_AOSP_KEYMINT"
elif [ -n "${SHIBA_TRUSTY_KEYMINT:-}" ]; then
    echo "SHIBA_TRUSTY_KEYMINT also needs SHIBA_AOSP_KEYMINT" >&2
    exit 2
fi
if [ -n "${SHIBA_AOSP_STORAGE:-}" ]; then
    # With the Trusty provider, run.sh already ran the storage suite and
    # reused its startup models for the KeyMint cold-reopen tests.
    if [ -z "${SHIBA_TRUSTY_KEYMINT:-}" ]; then
        python3 -B tests/keymint-reference/storage.py "$SHIBA_AOSP_STORAGE" --kernel "$kernel"
    fi
elif [ -n "${SHIBA_TRUSTY_STORAGE_HOST:-}" ]; then
    echo "SHIBA_TRUSTY_STORAGE_HOST also needs SHIBA_AOSP_STORAGE" >&2
    exit 2
fi
python3 -B tests/ufs-read-only.py "$kernel"
python3 -B tests/ufs-root-policy.py "$kernel"
python3 -B tests/display-probe-kernel-config.py
python3 -B tests/spi-zuma-clock.py "$kernel/drivers/spi/spi-s3c64xx.c"
python3 -B tests/peric1-clock-callbacks.py "$kernel/drivers/clk/samsung/clk-shiba-peric1.c"
python3 -B tests/peric1-inherited-clocks.py "$kernel/drivers/clk/samsung/clk-shiba-peric1-state.h"
python3 -B tests/display-handoff-probe.py "$kernel/drivers/soc/samsung/shiba-display-handoff-probe.c" --trigger
python3 -B tests/display-handoff-probe.py "$kernel/drivers/soc/samsung/shiba-display-handoff-probe.c" --stock-fb
for test in \
    goodix-berlin-contacts.py \
    spi20-topology.py \
    spi20-clock-trace.py \
    spi20-top-clock.py \
    spi20-divider.py \
    spi20-manual-cs.py \
    spi20-packet-count.py \
    usi-zuma.py \
    pinctrl-zuma.py \
    hsi2c11-topology.py \
    hsi2c11-transfer.py \
    hsi2c11-i2c-core.py \
    hsi2c11-repeater-read.py \
    hsi2c11-adapter.py \
    display-console-messages.py \
    s2mpg14-profile.py \
    s2mpg14-mfd.py \
    s2mpg14-regulator.py \
    s2mpg14-access.py \
    acpm-sram-bounds.py \
    acpm-transfer-bounds.py \
    exynos-mailbox-irq-context.py \
    zuma-pmu.py \
    shiba-dsim-brightness.py
do
    python3 -B "tests/$test" "$kernel"
done
python3 -B tests/mobile-touch-unlock.py "$mobile" "$ruby"
