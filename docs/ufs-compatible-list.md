# Shiba root compatible membership

Stage76 identified the first failing ordinary-block admission gate on the Pixel.
The actual root property is the30-byte NUL-delimited list
`google,ZUMA SHIBA\0google,ZUMA\0`. Preflight converted its separators to
newlines and compared the complete result with a singleton string. This rejected
the valid Shiba entry before the data producer started.

Read complete NUL-delimited records with the packed BusyBox ash `read -d` builtin
and match the Shiba string without case sensitivity, as OF does. Preserve
embedded newlines as part of a record and ignore unterminated tails. Substrings,
other models and a Shiba name embedded after a newline remain invalid. Every
other preflight, geometry, backup, producer and kernel range/budget check stays
unchanged. The packed BusyBox has no grep-z option; no new applet or build
configuration is required.

The regression reproduces the exact captured property before the fix. Host and
actual packed native ARM BusyBox now pass49normal preflight cases, including
both compatible orders, case folding, substring/newline injection and missing
termination. Legacy31raw-preflight and5normal-supervisor controls still pass.
Native tests use disposable sysfs/block fixtures and direct-file reads; they do
not qualify a target write. The ARM BusyBox was extracted from the tested image
because historical unrooted native store paths had been collected.

Stage76 independently passed RNDIS/HTTP, three SSH commands, PTY, four-LUN/
62-partition inventory and two direct boot_b reads. No data producer was present.
GrapheneOS B/build2026102101 and expected firmware were verified fully booted at
2026-10-30T04:31:35Z. Receive-only capture and host test are closed with zero own
serial writes/errors and no temporary host address. Keep the jig attached during
future captures and recovery; the previously suspected unplug requirement was
incorrect.

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-ufs-preflight-only-76/`
(`hardware-diagnostic-result.json`, `mainline-root-compatible.bin`,
`host-traffic-result.json`, `closeout.json`) and sibling`ufs-compatible-list/`.
Stage76's entry/RAM boot/host test/approval are consumed. Ordinary-block
write/flush/restoration remains the next target milestone; the root-membership
repair has source/native proof only. Filesystem, encryption and sustained
watchdog ownership remain later work.
