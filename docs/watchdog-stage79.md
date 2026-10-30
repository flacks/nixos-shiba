# Stage79: expiry trace candidate

Built, not yet booted. Kernelff7ade81/runtimecdfe02e, with offline parserfe8b7ee.
Stage78 remains the hardware baseline: sustained RNDIS/SSH works, while its
80.34s last-feed-to-last-ALIVE interval leaves nominal60s expiry unexplained.

The trace1 profile records issued Linux pings and existing raw counter reads.
After the same900s feeding deadline, PID1 retains FD3 and may make36read-only
observations from its existing5s loop. Timer/control settings are unchanged.
Console/extra reads may perturb timing; separate zero facts are uncorrelated.
See [source contracts](watchdog-expiry.md).

Native Pyrocene normalization retained106settings. Full compile/link passed,
including five exact ccache compiler/source/-Werror AArch64 REL object checks.
All51packed-ash PID1 cases and14packed-image auth/PTY/RO-I/O checks passed;
these use modeled devices or disposable builder RAM, not the Pixel hardware.

RAM image19988480B, SHA256
7a448f7a5f1a452683bd426cf111c2bcf220c9cb142756228b8214d9d9682b47.
Compressed initrd14834509B, leaving894131B before the stock DTB load address.
Artifact directory: ~/Sources/linux/pixel8-shiba/artifacts/mainline-watchdog-expiry-79/;
source/native evidence: ../watchdog-expiry-source/.

Proposed trial retains the two direct64KiB boot_b reads, read-only block nodes,
RNDIS/SSH,850s host bound and1260s receive-only UART capture. No storage mount,
experimental data write or persistent allocation. Fresh image-scoped owner
approval and hardware observations remain pending. Keep both jig cables attached
through recovery. Encrypted root next needs qualified filesystem/crypto I/O,
headless unlock/recovery and PID1-to-stage2 watchdog ownership.
