# SPDX-License-Identifier: GPL-2.0-only
# Android v4 supplies an external init_boot. Keep the validated first stage
# with the kernel instead, so this trial needs only a temporary boot.img.
{ kernel, initialRamdisk }:
kernel.overrideAttrs (old: {
  pname = "shiba-handheld-v4";
  patches = old.patches ++ [ ../patches/shiba-v4-handheld.patch ];
  NIX_NO_SELF_RPATH = "1";
  makeFlags = old.makeFlags ++ [ "CFLAGS_shiba-stock-simplefb.o=-Werror" ];
  postConfigure = old.postConfigure + ''
    # old.postConfigure has checked the entire original handheld profile.
    cp ${initialRamdisk}/initrd usr/shiba-handheld.cpio.xz
    bash scripts/config --set-str INITRAMFS_SOURCE usr/shiba-handheld.cpio.xz \
      --enable INITRAMFS_COMPRESSION_XZ --enable INITRAMFS_FORCE \
      --set-str CMDLINE rdinit=/init --enable CMDLINE_EXTEND \
      --enable SHIBA_STOCK_SIMPLEFB
    make "''${kernelMakeFlags[@]}" olddefconfig
    python3 ${../pkgs/kernel-handheld/verify-embedded.py} normalized.config .config
  '';
  installPhase = old.installPhase + ''
    cmp usr/shiba-handheld.cpio.xz usr/initramfs_inc_data
    cp normalized.config "$out/base.config"
    sha256sum "$out/Image" | cut -d' ' -f1 > "$out/Image.sha256"
  '';
})
