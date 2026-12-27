#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise gauge registration, probing and the seven MAX17042 getter paths."""

from pathlib import Path
import subprocess
import sys
import tempfile


def section(text, start, end):
    pos = text.index(start)
    return text[pos:text.index(end, pos)]


def model(kernel):
    header = (kernel / "include/linux/power/max17042_battery.h").read_text()
    source = (kernel / "drivers/power/supply/max17042_battery.c").read_text()
    definitions = ("MAX17042_STATUS_BattAbsent", "MAX17042_DEFAULT_TASK_PERIOD",
                   "MAX17042_CURRENT_LSB", "MAX17042_CAPACITY_LSB",
                   "MAX17042_VOLTAGE_LSB", "MAX17042_TEMPERATURE_LSB")
    macros = [line for line in (header + source).splitlines()
              if line.startswith("#define ") and line.split()[1] in definitions]
    registers = section(header, "enum max17042_register {", "};") + "};"
    temperature = section(source, "static int max17042_get_temperature(",
                          "static int max17042_get_status(")
    getter = section(source, "static int max17042_get_property(",
                     "static int max17042_set_property(")
    # Keep the driver's init check and default error. Compile just the cases
    # that the restricted descriptor publishes, including the temperature helper.
    case = "case POWER_SUPPLY_PROP_"
    parts = [section(getter, "static int max17042_get_property(", case)]
    for name in ("PRESENT", "CAPACITY", "VOLTAGE_NOW", "CURRENT_NOW", "CURRENT_AVG",
                 "CHARGE_COUNTER", "TEMP"):
        pos = getter.index(case + name + ":")
        parts.append(getter[pos:getter.index(case, pos + 1)])
    parts.append(getter[getter.index("default:"):])
    probe = section(source, "static const enum power_supply_property shiba_fg_properties",
                    "\n#endif\n\nstatic int max17042_i2c_probe")
    # Test the guard in front of the normal, writable MAX17042 probe.
    dispatch = section(source, "static int max17042_i2c_probe(",
                       "static int max17042_platform_probe(")
    guard = section(dispatch, '#if IS_ENABLED(CONFIG_SHIBA_MAX77759_GAUGE)', '#endif')
    auto = section(source, '#if IS_ENABLED(CONFIG_SHIBA_MAX77759_AUTO)', '\n#endif')
    model = Path(__file__).with_name("gauge-model.c").read_text()
    return (model.replace("/* REGISTER DEFINITIONS */", "\n".join([*macros, registers]))
            .replace("/* DRIVER */", temperature + "".join(parts) + probe)
            .replace("/* DISPATCH */", guard + "#endif")
            .replace("/* AUTO REGISTRATION */", auto + "\n#endif"))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(f"usage: {sys.argv[0]} linux-shiba-tree")
    with tempfile.TemporaryDirectory(prefix="shiba-gauge-") as tmp:
        src = Path(tmp) / "gauge.c"
        binary = src.with_suffix("")
        src.write_text(model(Path(sys.argv[1])))
        subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-parameter", "-fsanitize=undefined",
                        "-fno-sanitize-recover=all", str(src), "-o", str(binary)],
                       check=True)
        subprocess.run([str(binary)], check=True)
