# Compact crypto debug userspace

`packages.aarch64-linux.crypto-debug-utils` reuses the exact generic extra-utils
builder from Instantnoodle's Mobile NixOS pinb9bc743. It copies selected SSH,
cryptsetup, dmsetup and ext4 tools plus their required libraries, strips them
and makes their references local to one output. It adds no kernel or boot flow.
The Mobile source input is fixed; Linux and nixpkgs pins are unchanged.

With the same busybox/init/scripts as candidate79, replacing the full SSH Nix
closure with this output measures8619983gzip bytes, down from14834509. The
existing ramdisk-to-stock-DTB window then has7108657bytes free. Selected tools
are dropbear/dropbearkey,cryptsetup,dmsetup,mke2fs,e2fsck,debugfs. This measures
that payload, not the complete MRuby/headless-unlock or Mobile NixOS closure.
Gzip fits; no DTB address or kernel decompressor change is needed for this size.

The compact binaries ran natively on Pyrocene as an unprivileged user. A private
regular RAM file was formatted LUKS2, the correct public fixture passphrase
passed and a wrong one failed, with no change during the password checks.
A separate ext4 RAM file passed read-only e2fsck and exact file-content recovery.
No loop device, mapper activation, mount, phone command or UFS I/O occurred.
Fixture KDF parameters are for the disposable test, not installed-root policy.

The hardware-qualified trace kernel still lacks loop/device-mapper/ext4
support. A separate [RAM crypto kernel profile](crypto-ram-kernel.md) adds
those facilities without enabling physical UFS writes. Real
mapped encrypted I/O, UFS filesystem persistence and stage1 unlock/recovery/
watchdog handoff remain to qualify. Stage79's frozen image and approval scope
are unchanged. Evidence: ~/Sources/linux/pixel8-shiba/artifacts/crypto-userspace-size/.
