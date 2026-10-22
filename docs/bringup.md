# Driver work

| Area | Current evidence | Next |
| --- | --- | --- |
| Core | Nine CPUs, PSCI, GICv3, timer and RAM init work | Sustained execution |
| Watchdog | CL0 counts; CL1 count unchanged; reset ends session | Bounded CL0 reload, then proper clock/secure-PMU watchdog driver |
| UART | Earlycon works; normal UART unbound | Zuma binding/clock/pinctrl |
| Pinctrl/I2C | Eight HSI2C controllers and a regulator defer | Required Zuma banks/mux |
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
Reviewed with 45 predicate and six mocked worker cases; hardware pending.
This bridge will be replaced by proper watchdog/provider support.

Source: Google soc/gs `057ab18a9cc0e318538b419eafc565a7fbe1d320`,
`s3c2410_wdt.c`; Zuma PMU fields differ from GS101.
Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-watchdog-05/`.

Agree capture timing before boot. Keep the jig off throughout GrapheneOS
recovery; reconnect after the actual lock/home screen is up and unlocked.
