{ inputs }:
let
  packages = import ../packages.nix { inherit inputs; };
  kernel = packages.kernel-root-mobile;
  required = [
    "SHIBA_UFS_ROOT_WRITE" "SHIBA_UFS_HANDOFF" "SHIBA_WDT_CORE_HANDOFF"
    "DM_CRYPT" "EXT4_FS" "USB_CONFIGFS_RNDIS" "POSIX_TIMERS"
    "SYSCTL" "NET_NS" "NF_TABLES" "NFT_COMPAT"
  ];
  retired = [
    "SHIBA_UFS_READ_ONLY" "SHIBA_UFS_FILESYSTEM_TEST"
    "SHIBA_UFS_IMAGE_RESTORE_TEST" "SHIBA_UFS_PREFIX_WRITE_TEST"
    "SHIBA_UFS_BLOCK_WRITE_TEST" "MODULES" "BLK_DEV_BSG"
  ];
in {
  missing = builtins.filter (name: !(kernel.config.isYes name)) required;
  forbidden = builtins.filter (name: kernel.config.isYes name || kernel.config.isModule name) retired;
  release = kernel.modDirVersion;
  inherit (kernel) drvPath configfile;
  reference = kernel.shibaReferenceKernel.drvPath;
  readonly = packages.kernel-system-mobile.drvPath;
  compiler = kernel.stdenv.cc.outPath;
}
