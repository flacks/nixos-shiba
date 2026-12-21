# SPDX-License-Identifier: GPL-2.0-only
# Android v4 supplies an external init_boot. Keep the validated first stage
# with the kernel instead, so this trial needs only a temporary boot.img.
{ kernel, initialRamdisk, maintenance ? false, keymint ? false, keymintTest ? false, reconnect ? false }:
assert builtins.length (builtins.filter (x: x) [ maintenance keymint keymintTest reconnect ]) <= 1;
kernel.overrideAttrs (old: {
  pname = if maintenance then "shiba-slot-maintenance"
    else if reconnect then "shiba-usb-reconnect"
    else if keymintTest then "shiba-keymint-test"
    else if keymint then "shiba-keymint-probe" else "shiba-handheld-v4";
  patches = old.patches ++ [ ../patches/shiba-v4-handheld.patch ]
    ++ (if reconnect then [ ../patches/shiba-usb-reconnect.patch ] else [ ])
    ++ (if maintenance then [ ../patches/shiba-slot-confirm.patch ../patches/shiba-slot-return.patch ] else [ ])
    ++ (if keymint || keymintTest then [ ../patches/shiba-trusty-keymint.patch ] else [ ])
    ++ (if keymintTest then [
      ../patches/shiba-keymint-test.patch
      ../patches/shiba-keymint-log.patch
      ../patches/shiba-keymint-ipc.patch
      ../patches/shiba-keymint-ring.patch
    ] else [ ]);
  NIX_NO_SELF_RPATH = "1";
  makeFlags = old.makeFlags ++ [ "CFLAGS_shiba-stock-simplefb.o=-Werror" ]
    ++ (if reconnect then [ "CFLAGS_shiba-tcpm.o=-Werror" ] else [ ])
    ++ (if maintenance then [ "CFLAGS_sd-shiba-confirm.o=-Werror" ] else [ ]);
  postConfigure = old.postConfigure + ''
    # old.postConfigure has checked the entire original handheld profile.
    cp ${initialRamdisk}/initrd usr/shiba-handheld.cpio.xz
    bash scripts/config --set-str INITRAMFS_SOURCE usr/shiba-handheld.cpio.xz \
      --enable INITRAMFS_COMPRESSION_XZ --enable INITRAMFS_FORCE \
      --set-str CMDLINE rdinit=/init --enable CMDLINE_EXTEND \
      --enable SHIBA_STOCK_SIMPLEFB
    ${if maintenance then "bash scripts/config --enable SHIBA_SLOT_CONFIRM" else ""}
    ${if reconnect then "bash scripts/config --enable TYPEC --enable TYPEC_TCPM --enable TYPEC_TCPCI --enable SHIBA_USB_RECONNECT" else ""}
    ${if keymint || keymintTest then "bash scripts/config --enable VIRTUALIZATION --enable KVM --enable SHIBA_TRUSTY_TRANSPORT" else ""}
    ${if keymintTest then "bash scripts/config --enable SHIBA_KEYMINT_TEST" else ""}
    make "''${kernelMakeFlags[@]}" olddefconfig
    python3 ${../pkgs/kernel-handheld/verify-embedded.py} normalized.config .config ${if maintenance then "--maintenance" else if keymint then "--keymint" else if keymintTest then "--keymint-test" else if reconnect then "--reconnect" else ""}
  '';
  installPhase = old.installPhase + ''
    cmp usr/shiba-handheld.cpio.xz usr/initramfs_inc_data
    cp normalized.config "$out/base.config"
    sha256sum "$out/Image" | cut -d' ' -f1 > "$out/Image.sha256"
  '';
})
