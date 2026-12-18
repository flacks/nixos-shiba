# SPDX-License-Identifier: GPL-2.0-only
# Android v4 supplies an external init_boot. Keep the validated first stage
# with the kernel instead, so this trial needs only a temporary boot.img.
{ kernel, initialRamdisk, maintenance ? false, keymint ? false, keymintTest ? false }:
assert !(maintenance && (keymint || keymintTest)) && !(keymint && keymintTest);
kernel.overrideAttrs (old: {
  pname = if maintenance then "shiba-slot-maintenance"
    else if keymintTest then "shiba-keymint-test"
    else if keymint then "shiba-keymint-probe" else "shiba-handheld-v4";
  patches = old.patches ++ [ ../patches/shiba-v4-handheld.patch ]
    ++ (if maintenance then [ ../patches/shiba-slot-confirm.patch ] else [ ])
    ++ (if keymint || keymintTest then [ ../patches/shiba-trusty-keymint.patch ] else [ ])
    ++ (if keymintTest then [ ../patches/shiba-keymint-test.patch ] else [ ]);
  NIX_NO_SELF_RPATH = "1";
  makeFlags = old.makeFlags ++ [ "CFLAGS_shiba-stock-simplefb.o=-Werror" ]
    ++ (if maintenance then [ "CFLAGS_sd-shiba-confirm.o=-Werror" ] else [ ]);
  postConfigure = old.postConfigure + ''
    # old.postConfigure has checked the entire original handheld profile.
    cp ${initialRamdisk}/initrd usr/shiba-handheld.cpio.xz
    bash scripts/config --set-str INITRAMFS_SOURCE usr/shiba-handheld.cpio.xz \
      --enable INITRAMFS_COMPRESSION_XZ --enable INITRAMFS_FORCE \
      --set-str CMDLINE rdinit=/init --enable CMDLINE_EXTEND \
      --enable SHIBA_STOCK_SIMPLEFB
    ${if maintenance then "bash scripts/config --enable SHIBA_SLOT_CONFIRM" else ""}
    ${if keymint || keymintTest then "bash scripts/config --enable VIRTUALIZATION --enable KVM --enable SHIBA_TRUSTY_TRANSPORT" else ""}
    ${if keymintTest then "bash scripts/config --enable SHIBA_KEYMINT_TEST" else ""}
    make "''${kernelMakeFlags[@]}" olddefconfig
    python3 ${../pkgs/kernel-handheld/verify-embedded.py} normalized.config .config ${if maintenance then "--maintenance" else if keymint then "--keymint" else if keymintTest then "--keymint-test" else ""}
  '';
  installPhase = old.installPhase + ''
    cmp usr/shiba-handheld.cpio.xz usr/initramfs_inc_data
    cp normalized.config "$out/base.config"
    sha256sum "$out/Image" | cut -d' ' -f1 > "$out/Image.sha256"
  '';
})
