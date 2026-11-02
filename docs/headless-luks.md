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
Filesystem/process interfaces are modeled. Native bytecode and actual target
cryptsetup/DM behavior require separate evidence; a block node alone does not
qualify root integrity or an installed-system boot.

Stage1/2 watchdog ownership, failure/recovery handling without a GUI, a real
Mobile system/root and the Android/Linux allocation remain open. Do not use
this source slice as an authorization or ready image for a phone boot. Stage83
remains frozen, with its existing cold-reopen approval prompt pending.
