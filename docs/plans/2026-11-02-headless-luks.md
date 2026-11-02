# Headless LUKS through stage1 SSH

Shiba's qualified UFS/RNDIS/SSH diagnostic and separate stage2 kernel do not
yet supply encrypted Mobile NixOS boot. The pinned Mobile source requires
Splash for every LUKS task and rejects GUI-off LUKS. Existing stage1 SSH already
provides key-only root access, no forwarding, a RAM host key and a listener
task which completes after binding. Use that boundary for password recovery.

This is source work under the owner's ongoing porting instruction. Stage83's
single existing approval question remains pending. Do not boot the phone,
modify its storage, consume old approvals or modify its frozen packet here.

## Implementation choice

Use an explicit `mobile.boot.stage-1.luks.passwordInput = "ssh"` mode. Keep
`"gui"` as the default. In SSH mode require GUI off, SSH enabled with authorized
keys, and unauthenticated access disabled. The LUKS task depends on the listener,
progress socket, source and existing prerequisite mounts. After any configured
automatic provider fails with password fallback permitted, publish a per-mapper
RAM readiness marker and wait for a real block mapping. Refuse a pre-existing
mapping. Remove readiness on success or failure.

An authenticated `ssh -t ... /bin/mobile-luks-unlock mobile-root` runs a compiled
MRuby command which looks up the configured mapping, requires readiness and a
terminal, and directly execs cryptsetup with fixed argv. Cryptsetup owns its
hidden passphrase prompt. Ruby never reads, logs or transports the password.
The command rejects unknown mappings, occupied mappings and disabled password
fallback. Preserve the configured discard/workqueue flags.

We considered a second consumer for the existing ZeroMQ password protocol.
Direct cryptsetup over SSH avoids another secret-input implementation and
reuses the qualified crypto tool. This is our implementation choice, rather
than a new owner-selected requirement. Full stage1 watchdog coverage, standalone
headless recovery and persistent root allocation remain separate unfinished
work; this slice must not claim a runnable phone image.

## Work and proof

1. Add a regression executing the pinned LUKS class: SSH-mode dependencies must
   use DropbearSSHD and ProgressSocket, with no Splash dependency. Observe RED
   against the unchanged source, then implement that behavior. Continue with
   focused tests for readiness, actual block detection, cleanup, automatic
   provider/fallback policy and unchanged GUI behavior.
2. Add the argv-only unlock applet and executable wrapper. Test configured
   source/flags, terminal/readiness requirements, occupied mappings and policy
   refusals. Delegate hidden input to cryptsetup; never add a password argument
   or progress reply containing the password.
3. Patch the actual Nix module assertions/config/contents and the headless Splash
   boundary. Evaluate valid and invalid module configurations using pinned
   nixpkgs and reconstruct the exact patched source with GNU patch.
4. Export a Shiba-only patched Mobile source as a separate package. Keep the
   original input pin, parallel OnePlus source and every existing kernel/trial
   output unchanged. Review the actual patch and tests independently, integrate
   into the canonical private repo, then validate native bytecode/package work
   from that integrated source. No kernel realization is needed for this slice.

Tests run the actual reconstructed Ruby and Nix module code at modeled
filesystem/process boundaries. They do not prove Linux DM creation, target
cryptsetup interaction or a Mobile boot. Preserve those limits in notes.
