# Headless LUKS over stage1 SSH

`mobile-headless-source` applies a Shiba-only patch to the pinned private Mobile
NixOS source. The original Mobile input and parallel OnePlus configuration are
unchanged. This is a source bundle, not a phone image or installed root.

The patch adds `mobile.boot.stage-1.luks.passwordInput = "ssh"`; GUI remains the
default. SSH mode requires stage1 SSH enabled with authorized keys,
unauthenticated access disabled and the GUI disabled. LUKS tasks retain their
source/mount prerequisites and wait for Dropbear's listener before publishing
private per-mapper readiness under `/run/mobile-luks-unlock/`.

From a terminal, connect with:

```sh
ssh -t root@DEVICE /bin/mobile-luks-unlock mobile-root
```

The compiled command checks its mode, configured target, password-recovery
policy, readiness, mapping absence and executable. It then directly execs
cryptsetup with the configured source and flags. Cryptsetup owns the hidden
terminal prompt; the command never reads or sends a passphrase to the progress
channel. It requires terminal input/output and accepts only the mapping name.

The waiting task accepts a block mapping and retires its owned readiness file.
It refuses a pre-existing mapping, a non-block result and an occupied readiness
marker. Automatic unlock still runs first; disabled password fallback remains
disabled. Splash skips graphics only in explicit SSH password mode.

Focused checks reconstruct the exact patch against Mobile `b9bc743` with GNU
patch, execute its actual Ruby and evaluate the actual Nix LUKS/GUI/SSH modules.
Filesystem/process interfaces are modeled. Independent source review accepted
commit `414ae87` with no findings. All 20 existing package derivation/output
identities remain unchanged; only the separate source package was added.

Native Pyrocene builds produced the exact patched source, a 5,112-byte unlock
applet and 151,415-byte base init. The source output contains five modified and
three added files, with 817 other files unchanged. The pinned MRuby 2.1.2
compiler and loader have the same derivations with original and patched Mobile
source. Base init was compiled with an explicit empty additional-task list;
this does not include the generated Dropbear task or constitute a full image.

Native execution verified the actual File/TTY APIs, private exclusive readiness
creation and cleanup, and literal argv preservation through exec to a harmless
test command. The actual packed applet refused non-terminal input. No real
passphrase, cryptsetup, DM, mount, phone or PID1-init execution occurred in these
checks. A block node alone does not qualify root integrity or an installed boot.
Positive SSH/TTY unlock and full stage1 execution still require their own proof.

Independent native assessment accepted those boundaries with no blocking
findings, receipt SHA256
`bb52ad28a61068267e607f556f07211619b6662f1486b41d0ec1da304c0fc3f3`.
Logs, exact derivations, protected source/ELF/bytecode copies and probe results
are under `~/Sources/linux/pixel8-shiba/artifacts/mobile-headless-luks-20261102/`.
The native preflight's informational dependency count used an older JSON field;
the separate correction records the actual compiler eight/loader twelve inputs
without rewriting the historical build receipt.

The separate [watchdog source layer](mobile-watchdog.md) now supplies cooperative
stage1 ownership and a bounded activation bridge, with host/native ABI evidence.
Real takeover/failure resets, positive SSH unlock, a complete Mobile system/root
and Android/Linux allocation remain open. This source bundle is not a ready
phone image. Stage83 retains its existing pending cold-reopen approval prompt.
