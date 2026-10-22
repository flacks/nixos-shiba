# Driver work

| Area | Current evidence | Next |
| --- | --- | --- |
| Core | Nine CPUs, PSCI, GICv3, timer and RAM init through 111s | Longer driver probes |
| Watchdog | 12 bounded CL0 reloads and 60s expiry proven | Proper clock/secure-PMU watchdog driver |
| UART | Earlycon works; normal UART unbound | Zuma binding/clock/pinctrl |
| Pinctrl/I2C | Eight HSI2C controllers and a regulator defer | Zuma tables; see pinctrl.md |
| USB | No UDC/PHY/role/Type-C devices | Clock/power/PHY/repeater/controller, then RNDIS |
| Mobile NixOS | Not booted on Shiba | Stage 1 and authenticated USB SSH |
| UFS/display/modem/audio | Not qualified | After sustained debug transport |

Probe05 (`a58f5fdfe405`): CL0 WTCON=0x1af39, WTDAT=0xffaf,
WTCNT=0xf81a -> 0xf799 over 119 ms, WTMINCNT=0x8000. Reset on;
window/interrupt off. CL1 WTCON=0x18021, data/count/window=0x8000,
count unchanged over 114 ms. Its enable bit does not prove PMU counter enable.

Probe06 candidate (`2a6d439dd887`, `-shiba-wdt-feed1`): reload only CL0 WTCNT
every five seconds for 60 seconds. Require the observed control/reload/window
and decreasing count before each feed. Stop on expiry or unexpected state.
Native ARM build passed. Hardware confirmed 12 reloads from 0.556 to 56.800s,
expiry at 60.640s, RAM init alive through 111.34s; no mainline panic captured.
GrapheneOS 2026101601/A returned with unchanged firmware. Owner saw two restarts;
latest reset is kernel_panic, with retained stock Android surfaceflinger
__list_add_valid BUG metadata (truncated log). Clean recovery remains open.
Host checks cover 45 predicate, six worker and eight capture-monitor cases.
This bridge will be replaced by proper watchdog/provider support.

Source: Google soc/gs `057ab18a9cc0e318538b419eafc565a7fbe1d320`,
`s3c2410_wdt.c`; Zuma PMU fields differ from GS101.
Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-watchdog-05/` and
`mainline-watchdog-handoff-06/`.

Agree capture timing before boot. Keep the jig off throughout GrapheneOS
recovery; reconnect after the actual lock/home screen is up and unlocked.
