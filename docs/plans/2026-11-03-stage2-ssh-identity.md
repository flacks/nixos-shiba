# Identify stage 2 over the trusted UART

The complete encrypted RAM root is host-qualified, but its fresh OpenSSH key is
different from the stage-1 Dropbear key. An authenticated stage-2 SSH test needs
the new public identity before connecting. Reusing an initrd key would require
another key-format/path handoff; preloading a private host key would put a secret
into image construction. Publish only the public identity over the existing UART.

Append an sshd pre-start command in `profiles/headless-ram-root.nix`, after the
existing key-generation ordering. Derive the public key from the exact configured
Ed25519 private key with `ssh-keygen -y`, require its expected type, and emit one
`SHIBA_STAGE2_SSH_HOST_KEY` line directly to `/dev/console`. A command failure
prevents sshd from starting. No private bytes are printed or stored in Nix.

Verification: preserve the actual evaluated unit without publication as RED;
evaluate the changed pre-start body, key-generation ordering, authentication
settings and unchanged qualified kernel derivation. Review and integrate the
small profile change, then build only the changed system/root and inspect the
real generated unit/script. Reconstruct a new encrypted image and boot component
bound to that new generation; the previous A12 generation remains separate proof.

The UART key will pin a separate stage-2 known-hosts file. Stage-1 authentication,
payload transfer, unlock, watchdog handoff, systemd and stage-2 SSH still need an
approved physical trial. No hardware operation is admitted by this source change.
