{ inputs }:
let
  pkgs = import inputs.nixpkgs {
    system = "aarch64-linux";
    overlays = [ (import ./nix/kernel-ccache-overlay.nix { }) ];
  };
  mobileHeadlessSource = pkgs.applyPatches {
    name = "mobile-nixos-shiba-headless";
    src = inputs.mobile-nixos;
    patches = [ ./patches/mobile-headless-luks.patch ];
  };
  mobileWatchdogSource = pkgs.applyPatches {
    name = "mobile-nixos-shiba-watchdog";
    src = mobileHeadlessSource;
    patches = [ ./patches/mobile-watchdog.patch ];
  };
  mobileNetworkSource = pkgs.applyPatches {
    name = "mobile-nixos-shiba-static-network";
    src = mobileWatchdogSource;
    patches = [ ./patches/mobile-static-network.patch ];
  };
  mobileDeviceSource = pkgs.applyPatches {
    name = "mobile-nixos-shiba-device-controls";
    src = mobileNetworkSource;
    patches = [ ./patches/mobile-device-controls.patch ];
  };
  mobileRamRootSource = pkgs.applyPatches {
    name = "mobile-nixos-shiba-ram-root";
    src = mobileDeviceSource;
    patches = [ ./patches/mobile-ram-root.patch ];
  };
  mobilePhysicalRootSource = pkgs.applyPatches {
    name = "mobile-nixos-shiba-physical-root";
    src = mobileRamRootSource;
    patches = [ ./patches/mobile-physical-root.patch ];
  };
  ufsFilesystemWorker = pkgs.callPackage ./pkgs/ufs-filesystem-worker { };
  ufsImageRestoreWorker = pkgs.callPackage ./pkgs/ufs-image-restore-worker { };
  ufsImageReceiver = pkgs.callPackage ./pkgs/ufs-image-receiver { };
  ufsReopenWorker = pkgs.callPackage ./pkgs/ufs-reopen-worker { };
  ufsGptWorker = pkgs.callPackage ./pkgs/ufs-gpt-worker {
    kernelSrc = inputs.linux-shiba-gpt;
  };
  gptOriginalReceiver = pkgs.callPackage ./pkgs/gpt-original-receiver { };
  gptParserLoop = pkgs.callPackage ./pkgs/gpt-parser-loop { };
  bootloaderReboot = pkgs.callPackage ./pkgs/bootloader-reboot { };
  selectorControlHelper = pkgs.callPackage ./pkgs/selector-control-helper { };
  selectorDebugUtils = pkgs.callPackage ./pkgs/selector-debug-utils {
    mobileNixosSrc = inputs.mobile-nixos;
    inherit selectorControlHelper;
  };
  cryptoDebugUtils = pkgs.callPackage ./pkgs/crypto-debug-utils {
    mobileNixosSrc = inputs.mobile-nixos;
  };
  watchdogKernelFrom = kernelSrc: configFile: configOnly:
    (pkgs.callPackage ./pkgs/kernel {
      inherit kernelSrc configOnly configFile;
    }).overrideAttrs (old: {
      postConfigure = (old.postConfigure or "") + ''
        python3 ${./pkgs/kernel/verify-watchdog-core-config.py} .config
      '';
    });
  watchdogKernel = watchdogKernelFrom inputs.linux-shiba;
  ufsAuditObjects = [
    "drivers/ufs/core/ufshcd"
    "drivers/scsi/sd"
    "drivers/scsi/scsi_ioctl"
    "drivers/soc/samsung/shiba-ufs-handoff"
    "drivers/soc/samsung/shiba-watchdog-core"
    "drivers/watchdog/s3c2410_wdt"
    "drivers/soc/samsung/shiba-usb-handoff"
    "drivers/clk/samsung/clk-shiba-peric1"
  ];
  ufsValidator = profile:
    if profile == "system-root" then
      "python3 ${./pkgs/kernel-root/verify-profile.py} ${./pkgs/kernel/verify-ufs-profile.py} ${./pkgs/kernel-system/verify-profile.py}"
    else if profile == "gpt-original" then
      "python3 ${./pkgs/kernel-gpt/verify-profile.py} ${./pkgs/kernel/verify-ufs-profile.py}"
    else if profile == "system-readonly" then
      "python3 ${./pkgs/kernel-system/verify-profile.py} ${./pkgs/kernel/verify-ufs-profile.py} ${profile}"
    else
      "python3 ${./pkgs/kernel/verify-ufs-profile.py} ${profile}";
  ufsKernelFrom = kernelSrc: profile: configFile: configOnly:
    (watchdogKernelFrom kernelSrc configFile configOnly).overrideAttrs (old: {
      postConfigure = (old.postConfigure or "") + ''
        ${ufsValidator profile} .config
      '';
      makeFlags = (old.makeFlags or [ ]) ++ pkgs.lib.optionals (!configOnly)
        (map (stem: "CFLAGS_${builtins.baseNameOf stem}.o=-Werror") ufsAuditObjects);
      installPhase = old.installPhase + pkgs.lib.optionalString (!configOnly) ''
        for stem in ${pkgs.lib.concatStringsSep " " ufsAuditObjects}; do
          objectDir=$(dirname "$stem")
          objectName=$(basename "$stem")
          install -Dm644 "$stem.o" "$out/audit/$stem.o"
          install -Dm644 "$objectDir/.$objectName.o.cmd" "$out/audit/$objectDir/.$objectName.o.cmd"
        done
      '';
    });
  ufsKernel = ufsKernelFrom inputs.linux-shiba;
  stage2ReadonlyKernel = ufsKernel "stage2-readonly" ./pkgs/kernel/config-stage2-readonly false;
  systemReadonlyKernel = ufsKernel "system-readonly" ./pkgs/kernel-system/config false;
  rootKernel = ufsKernelFrom inputs.linux-shiba-root "system-root" ./pkgs/kernel-root/config false;
  displayProbeConfig = ./pkgs/kernel-display-probe/normalized.config;
  displayProbeKernelFrom = configOnly:
    (watchdogKernelFrom inputs.linux-shiba-display
      displayProbeConfig
      configOnly).overrideAttrs (old: {
        pname = if configOnly
          then "shiba-display-probe-kernel-config"
          else "shiba-display-probe-kernel";
        postConfigure = (old.postConfigure or "") + ''
          python3 ${./pkgs/kernel-display-probe/verify-profile.py} \
            ${./pkgs/kernel/verify-ufs-profile.py} \
            ${./pkgs/kernel-system/verify-profile.py} \
            ${./pkgs/kernel-root/verify-profile.py} .config
        '';
      });
  displayConsoleConfig = pkgs.writeText "shiba-display-console.config" (
    # FONT_AUTOSELECT is an implicit no-VT default of the root profile; it is
    # invalid once the console selects the Terminus font.
    builtins.replaceStrings [ "CONFIG_FONT_AUTOSELECT=y\n" ] [ "" ]
      (builtins.readFile ./pkgs/kernel-root/normalized.config)
    + "\n" + builtins.readFile ./pkgs/kernel-display-console/config
  );
  displayConsoleKernelFrom = configOnly:
    let
      consoleSeed = pkgs.runCommand "shiba-display-console-seed.config" {
        nativeBuildInputs = [ pkgs.gnugrep ];
        config = displayConsoleConfig;
      } ''
        # These exclusions come from the headless root profile. The console
        # kernel needs INPUT, I2C and SPI, and the adapters select EXYNOS_USI.
        # KCMP and SYNC_FILE are DRM dependencies. Kconfig resolves each one.
        grep -vE '^# CONFIG_(KCMP|INPUT|I2C|SPI|SYNC_FILE|EXYNOS_USI) is not set$' \
          "$config" > $out
      '';
    in
    (watchdogKernelFrom inputs.linux-shiba-display
      consoleSeed
      configOnly).overrideAttrs (old: {
        pname = if configOnly
          then "shiba-display-console-kernel-config"
          else "shiba-display-console-kernel";
        # DRM/VT legitimately force these four root-profile exclusions on;
        # the seed omits only those requested-n lines. The exact normalized
        # output is separately accepted below.
        postConfigure = (old.postConfigure or "") + ''
          python3 ${./pkgs/kernel-display-probe/verify-profile.py} \
            ${./pkgs/kernel/verify-ufs-profile.py} \
            ${./pkgs/kernel-system/verify-profile.py} \
            ${./pkgs/kernel-root/verify-profile.py} --console .config
        '';
      });
  # Keep the last physical-root hardware profile independent of the later
  # RAM-only power experiments and of the older SSH-only console profile.
  handheldKernelFrom = handheldProfile false;
  stableHandheldKernelFrom = handheldProfile true;
  handheldProfile = stable: configOnly:
    let
      source = if stable then inputs.linux-shiba-stable else inputs.linux-shiba-display;
      # SSEI became x86-only. Preserve all requested ARM64 settings.
      seed = if stable then pkgs.writeText "shiba-handheld-7.3.11.config"
        (builtins.replaceStrings [ "# CONFIG_INTEL_SSEI is not set\n" ] [ "" ]
          (builtins.readFile ./pkgs/kernel-handheld/config))
        else ./pkgs/kernel-handheld/config;
    in
    (watchdogKernelFrom source seed
      configOnly).overrideAttrs (old: {
      pname = if configOnly then "shiba-handheld-config" else "shiba-handheld-kernel";
      version = if stable then "7.3.11" else old.version;
      src = source;
      patches = if stable then [ ] else [ ./patches/shiba-handheld.patch ];
      patchFlags = [ "-p1" "--fuzz=0" ];
      makeFlags = old.makeFlags ++ [ "CFLAGS_shiba-dsim-brightness.o=-Werror" ];
      # Preserve the compiler seed used for the qualified backlight image.
      NIX_OUTPATH_USED_AS_RANDOM_SEED = "mzr99k5pyc";
      postConfigure = old.postConfigure + ''
        python3 ${./pkgs/kernel-display-probe/verify-profile.py} \
          ${./pkgs/kernel/verify-ufs-profile.py} \
          ${./pkgs/kernel-system/verify-profile.py} \
          ${./pkgs/kernel-root/verify-profile.py} --handheld .config
        echo "${if stable then "e06fc8f4528f2c0468207c3c3318cbfb3f045e62d4feb61d944e186cacc4404b" else "7668b34f605df2bd527f2bdd4152fcb952eaaa9a4af1bc339d38be4ccc426814"}  .config" | sha256sum -c -
      '';
    });
  gptRepairKernelConfig =
    (watchdogKernelFrom inputs.linux-shiba-gpt-repair ./pkgs/kernel-gpt-repair/config true).overrideAttrs (old: {
      pname = "shiba-gpt-repair-kernel-config";
      postConfigure = (old.postConfigure or "") + ''
        python3 ${./pkgs/kernel-gpt-repair/verify-profile.py} ${./pkgs/kernel/verify-ufs-profile.py} .config
      '';
    });
  gptPolicyKernelObjects = config: pname: config.overrideAttrs (old: {
    inherit pname;
    makeFlags = (old.makeFlags or [ ]) ++ [
      "CFLAGS_sd.o=-Werror"
      "CFLAGS_ufshcd.o=-Werror"
    ];
    buildPhase = ''
      runHook preBuild
      make -j$NIX_BUILD_CORES "''${kernelMakeFlags[@]}" V=1 drivers/scsi/sd.o drivers/ufs/core/ufshcd.o
      runHook postBuild
    '';
    installPhase = old.installPhase + ''
      for object in drivers/scsi/sd.o drivers/ufs/core/ufshcd.o; do
        objectDir=$(dirname "$object")
        objectName=$(basename "$object")
        install -Dm644 "$object" "$out/audit/$object"
        install -Dm644 "$objectDir/.$objectName.cmd" "$out/audit/$objectDir/.$objectName.cmd"
      done
      for source in include/linux/soc/samsung/shiba-ufs.h drivers/scsi/sd.c drivers/ufs/core/ufshcd.c drivers/soc/samsung/Kconfig; do
        install -Dm644 "$source" "$out/audit/sources/$source"
      done
    '';
  });
  gptRepairKernelObjects = gptPolicyKernelObjects gptRepairKernelConfig "shiba-gpt-repair-kernel-objects";
  gptHeaderFirstConfig = (
    builtins.replaceStrings [ ''CONFIG_LOCALVERSION="-shiba-gpt-original1"'' ]
      [ ''CONFIG_LOCALVERSION="-shiba-gpt-header-first1"'' ]
      (builtins.readFile ./pkgs/kernel-gpt/config)
    + "\nCONFIG_SHIBA_UFS_GPT_HEADER_FIRST=y\n"
  );
  gptHeaderFirstConfigFile = builtins.toFile "shiba-gpt-header-first.config" gptHeaderFirstConfig;
  gptHeaderFirstImageConfigFile = builtins.toFile "shiba-gpt-header-first-image.config" (
    builtins.replaceStrings [ "CONFIG_BLK_DEV_LOOP=y\nCONFIG_BLK_DEV_LOOP_MIN_COUNT=2" ]
      [ "# CONFIG_BLK_DEV_LOOP is not set" ] gptHeaderFirstConfig
  );
  gptHeaderFirstKernelFrom = configOnly:
    let
      configFile = if configOnly then gptHeaderFirstConfigFile else gptHeaderFirstImageConfigFile;
    in
    (watchdogKernelFrom inputs.linux-shiba-gpt-header-first configFile configOnly).overrideAttrs (old: {
      pname = if configOnly then old.pname else "shiba-gpt-header-first-kernel";
      makeFlags = (old.makeFlags or [ ]) ++ pkgs.lib.optionals (!configOnly) [
        "CFLAGS_sd.o=-Werror"
        "CFLAGS_ufshcd.o=-Werror"
      ];
      postConfigure = (old.postConfigure or "") + ''
        python3 ${./pkgs/kernel-gpt/verify-profile.py} ${./pkgs/kernel/verify-ufs-profile.py} .config --header-first
      '' + pkgs.lib.optionalString (!configOnly) ''
        grep -Fx '# CONFIG_BLK_DEV_LOOP is not set' .config
      '';
    });
  gptPrimaryHeaderPilotConfigFile = builtins.toFile "shiba-gpt-primary-header-pilot.config" (
    builtins.replaceStrings
      [ ''CONFIG_LOCALVERSION="-shiba-gpt-header-first1"'' "CONFIG_BLK_DEV_LOOP=y\nCONFIG_BLK_DEV_LOOP_MIN_COUNT=2" ]
      [ ''CONFIG_LOCALVERSION="-shiba-gpt-primary-header-pilot1"'' "# CONFIG_BLK_DEV_LOOP is not set" ]
      gptHeaderFirstConfig
    + "\nCONFIG_SHIBA_UFS_GPT_PRIMARY_HEADER_PILOT=y\n"
  );
  gptPrimaryHeaderPilotKernel = configOnly:
    (watchdogKernelFrom inputs.linux-shiba-gpt-primary-header-pilot gptPrimaryHeaderPilotConfigFile configOnly)
      .overrideAttrs (old: {
        pname = if configOnly then "shiba-gpt-primary-header-pilot-config" else "shiba-gpt-primary-header-pilot-kernel";
        postConfigure = (old.postConfigure or "") + ''
          python3 ${./pkgs/kernel-gpt/verify-profile.py} ${./pkgs/kernel/verify-ufs-profile.py} \
            .config --header-first --primary-header-pilot
        '';
        makeFlags = (old.makeFlags or [ ]) ++ pkgs.lib.optionals (!configOnly) [
          "CFLAGS_sd.o=-Werror"
          "CFLAGS_ufshcd.o=-Werror"
        ];
      });
  gptRollbackConfigFile = builtins.toFile "shiba-gpt-rollback.config" (
    builtins.replaceStrings
      [ ''CONFIG_LOCALVERSION="-shiba-gpt-repair1"'' "CONFIG_BLK_DEV_LOOP=y\nCONFIG_BLK_DEV_LOOP_MIN_COUNT=2" ]
      [ ''CONFIG_LOCALVERSION="-shiba-gpt-rollback1"'' "# CONFIG_BLK_DEV_LOOP is not set" ]
      (builtins.readFile ./pkgs/kernel-gpt-repair/config)
    + "\nCONFIG_SHIBA_UFS_GPT_ROLLBACK_TEST=y\n"
  );
  gptRollbackKernelFrom = configOnly:
    (watchdogKernelFrom inputs.linux-shiba-gpt-rollback gptRollbackConfigFile configOnly).overrideAttrs (old: {
      pname = if configOnly then "shiba-gpt-rollback-kernel-config" else "shiba-gpt-rollback-kernel";
      makeFlags = (old.makeFlags or [ ]) ++ pkgs.lib.optionals (!configOnly) [
        "CFLAGS_sd.o=-Werror"
        "CFLAGS_ufshcd.o=-Werror"
      ];
      postConfigure = (old.postConfigure or "") + ''
        grep -Fx 'CONFIG_SHIBA_UFS_GPT_ROLLBACK_TEST=y' .config
        sed 's/^CONFIG_LOCALVERSION="-shiba-gpt-rollback1"$/CONFIG_LOCALVERSION="-shiba-gpt-repair1"/' \
          .config > gpt-repair-profile.config
        python3 ${./pkgs/kernel-gpt-repair/verify-profile.py} ${./pkgs/kernel/verify-ufs-profile.py} \
          gpt-repair-profile.config
      '';
    });
  bootloaderAuditObjects = ufsAuditObjects ++ [
    "drivers/power/reset/reboot-mode"
    "drivers/power/reset/syscon-reboot-mode"
    "drivers/firmware/psci/psci"
    "drivers/soc/samsung/exynos-pmu"
    "drivers/soc/samsung/gs101-pmu"
  ];
  bootloaderAuditFlags = map
    (stem: "CFLAGS_${builtins.baseNameOf stem}.o=-Werror") bootloaderAuditObjects;
  bootloaderAuditInstall = ''
    for stem in ${pkgs.lib.concatStringsSep " " bootloaderAuditObjects}; do
      objectDir=$(dirname "$stem")
      objectName=$(basename "$stem")
      install -Dm644 "$stem.o" "$out/audit/$stem.o"
      install -Dm644 "$objectDir/.$objectName.o.cmd" "$out/audit/$objectDir/.$objectName.o.cmd"
    done
  '';
  bootloaderKernelFrom = configOnly:
    (watchdogKernelFrom inputs.linux-shiba-reboot ./pkgs/kernel-bootloader/config configOnly).overrideAttrs (old: {
      pname = if configOnly then "shiba-bootloader-kernel-config" else "shiba-bootloader-kernel";
      postConfigure = (old.postConfigure or "") + ''
        python3 ${./pkgs/kernel-bootloader/verify-profile.py} .config
      '';
      makeFlags = (old.makeFlags or [ ]) ++ pkgs.lib.optionals (!configOnly) bootloaderAuditFlags;
      installPhase = old.installPhase + pkgs.lib.optionalString (!configOnly) bootloaderAuditInstall;
    });
  bootloaderKernelConfig = bootloaderKernelFrom true;
  bootloaderKernelObjects = bootloaderKernelConfig.overrideAttrs (old: {
    pname = "shiba-bootloader-kernel-objects";
    makeFlags = (old.makeFlags or [ ]) ++ bootloaderAuditFlags;
    buildPhase = ''
      runHook preBuild
      make -j$NIX_BUILD_CORES "''${kernelMakeFlags[@]}" V=1 \
        ${pkgs.lib.concatStringsSep " " (map (stem: stem + ".o") bootloaderAuditObjects)}
      runHook postBuild
    '';
    installPhase = old.installPhase + bootloaderAuditInstall;
  });
  bootloaderControlAuditObjects = bootloaderAuditObjects ++ [
    "drivers/power/reset/shiba-bootloader-selector-test"
  ];
  bootloaderControlAuditFlags = map
    (stem: "CFLAGS_${builtins.baseNameOf stem}.o=-Werror") bootloaderControlAuditObjects;
  bootloaderControlAuditSources = [
    "drivers/power/reset/shiba-bootloader-selector-test.c"
    "drivers/power/reset/shiba-bootloader-selector-core.h"
    "drivers/power/reset/Kconfig"
    "drivers/power/reset/Makefile"
    "drivers/soc/samsung/exynos-pmu.c"
    "drivers/soc/samsung/gs101-pmu.c"
    "include/linux/soc/samsung/exynos-pmu.h"
    "drivers/soc/samsung/shiba-usb-handoff.c"
  ];
  bootloaderControlAuditInstall = ''
    for stem in ${pkgs.lib.concatStringsSep " " bootloaderControlAuditObjects}; do
      objectDir=$(dirname "$stem")
      objectName=$(basename "$stem")
      install -Dm644 "$stem.o" "$out/audit/$stem.o"
      install -Dm644 "$objectDir/.$objectName.o.cmd" "$out/audit/$objectDir/.$objectName.o.cmd"
    done
    for controlSource in ${pkgs.lib.concatStringsSep " " bootloaderControlAuditSources}; do
      install -Dm644 "$controlSource" "$out/audit/sources/$controlSource"
    done
  '';
  bootloaderControlConfigFrom = configFile: defaultOff:
    (watchdogKernelFrom inputs.linux-shiba-selector-control configFile true).overrideAttrs (old: {
      pname = if defaultOff then "shiba-bootloader-control-default-off-config"
        else "shiba-bootloader-control-kernel-config";
      postConfigure = (old.postConfigure or "") + ''
        python3 ${./pkgs/kernel-bootloader-control/verify-profile.py} ${pkgs.lib.optionalString defaultOff "--default-off "}.config
      '';
    });
  bootloaderControlConfig = bootloaderControlConfigFrom ./pkgs/kernel-bootloader-control/config false;
  bootloaderControlDefaultOffSeed =
    let
      requested = builtins.readFile ./pkgs/kernel-bootloader-control/config;
      selector = "CONFIG_SHIBA_BOOTLOADER_SELECTOR_TEST=y";
    in
    assert pkgs.lib.count (line: line == selector) (pkgs.lib.splitString "\n" requested) == 1;
    pkgs.writeText "shiba-bootloader-control-default-off.config"
      (builtins.replaceStrings [ (selector + "\n") ] [ "" ] requested);
  bootloaderControlDefaultOffConfig = bootloaderControlConfigFrom bootloaderControlDefaultOffSeed true;
  bootloaderControlObjects = bootloaderControlConfig.overrideAttrs (old: {
    pname = "shiba-bootloader-control-kernel-objects";
    makeFlags = (old.makeFlags or [ ]) ++ bootloaderControlAuditFlags;
    buildPhase = ''
      runHook preBuild
      make -j$NIX_BUILD_CORES "''${kernelMakeFlags[@]}" V=1 \
        ${pkgs.lib.concatStringsSep " " (map (stem: stem + ".o") bootloaderControlAuditObjects)}
      runHook postBuild
    '';
    installPhase = old.installPhase + bootloaderControlAuditInstall;
  });
  bootloaderControlImage =
    (watchdogKernelFrom inputs.linux-shiba-selector-control ./pkgs/kernel-bootloader-control/config false).overrideAttrs (old: {
      pname = "shiba-bootloader-control-kernel";
      postConfigure = (old.postConfigure or "") + ''
        python3 ${./pkgs/kernel-bootloader-control/verify-profile.py} .config
      '';
      makeFlags = (old.makeFlags or [ ]) ++ bootloaderControlAuditFlags;
      buildPhase = ''
        runHook preBuild
        # The generic reboot objects remain unlinked, but are retained for audit.
        make -j$NIX_BUILD_CORES "''${kernelMakeFlags[@]}" V=1 Image
        make -j$NIX_BUILD_CORES "''${kernelMakeFlags[@]}" V=1 \
          ${pkgs.lib.concatStringsSep " " (map (stem: stem + ".o") bootloaderControlAuditObjects)}
        runHook postBuild
      '';
      installPhase = old.installPhase + bootloaderControlAuditInstall + ''
        python3 -I -B ${./tests/selector-image-profile.py} \
          --output "$out" --kernel-source ${inputs.linux-shiba-selector-control} \
          --validator ${./pkgs/kernel-bootloader-control/verify-profile.py} \
          --evidence "$out/audit/selector-image-profile.json"
      '';
    });
in {
  mobile-headless-source = mobileHeadlessSource;
  mobile-watchdog-source = mobileWatchdogSource;
  mobile-network-source = mobileNetworkSource;
  mobile-device-source = mobileDeviceSource;
  mobile-ram-root-source = mobileRamRootSource;
  mobile-physical-root-source = mobilePhysicalRootSource;
  mobile-touch-root-source = pkgs.applyPatches {
    name = "mobile-nixos-shiba-touch-root";
    src = mobilePhysicalRootSource;
    patches = [ ./patches/mobile-touch-unlock.patch ];
  };
  ufs-image-receiver = ufsImageReceiver;
  # Standalone read-only diagnostic, excluded from the boot profiles.
  shiba-keymint-info = pkgs.callPackage ./pkgs/keymint-info { };
  shiba-keymint-test = pkgs.callPackage ./pkgs/keymint-info { disposable = true; };
  shiba-keymint-root = pkgs.callPackage ./pkgs/keymint-info { developmentRoot = true; };
  shiba-storage-proxy-test = pkgs.callPackage ./pkgs/storage-proxy { };
  ufs-filesystem-worker = ufsFilesystemWorker;
  ufs-image-restore-worker = ufsImageRestoreWorker;
  ufs-reopen-worker = ufsReopenWorker;
  ufs-gpt-worker = ufsGptWorker;
  gpt-original-receiver = gptOriginalReceiver;
  bootloader-reboot = bootloaderReboot;
  selector-control-helper = selectorControlHelper;
  selector-debug-utils = selectorDebugUtils;
  bootloader-debug-utils = pkgs.callPackage ./pkgs/bootloader-debug-utils {
    mobileNixosSrc = inputs.mobile-nixos;
    inherit bootloaderReboot;
  };
  gpt-parser-check = pkgs.callPackage ./pkgs/gpt-parser-check {
    kernelSrc = inputs.linux-shiba-gpt;
  };
  gpt-parser-loop = gptParserLoop;
  gpt-repair-check = pkgs.callPackage ./pkgs/gpt-repair-check { };
  gpt-header-first-check = pkgs.callPackage ./pkgs/gpt-header-first-check {
    kernelSrc = inputs.linux-shiba-gpt-header-first;
  };
  gpt-primary-header-pilot-check = pkgs.callPackage ./pkgs/gpt-header-first-check {
    kernelSrc = inputs.linux-shiba-gpt-primary-header-pilot;
    primaryHeaderPilot = true;
  };
  gpt-primary-crc-pilot-check = pkgs.callPackage ./pkgs/gpt-header-first-check {
    kernelSrc = inputs.linux-shiba-gpt-primary-header-pilot;
    primaryHeaderPilot = true;
    primaryCrcPilot = true;
  };
  ufs-gpt-rollback-worker = pkgs.callPackage ./pkgs/ufs-gpt-rollback-worker {
    kernelSrc = inputs.linux-shiba-gpt-rollback;
  };
  ufs-gpt-forward-worker = pkgs.callPackage ./pkgs/ufs-gpt-rollback-worker {
    kernelSrc = inputs.linux-shiba-gpt-header-first;
    headerFirst = true;
  };
  ufs-gpt-primary-header-pilot-worker = pkgs.callPackage ./pkgs/ufs-gpt-rollback-worker {
    kernelSrc = inputs.linux-shiba-gpt-primary-header-pilot;
    headerFirst = true;
    primaryHeaderPilot = true;
  };
  ufs-gpt-primary-crc-pilot-worker = pkgs.callPackage ./pkgs/ufs-gpt-rollback-worker {
    kernelSrc = inputs.linux-shiba-gpt-primary-header-pilot;
    headerFirst = true;
    primaryHeaderPilot = true;
    primaryCrcPilot = true;
  };
  gpt-repair-policy-check = pkgs.callPackage ./pkgs/gpt-repair-policy-check {
    kernelSrc = inputs.linux-shiba-gpt-repair;
  };
  gpt-parser-debug-utils = pkgs.callPackage ./pkgs/gpt-parser-debug-utils {
    mobileNixosSrc = inputs.mobile-nixos;
    inherit ufsGptWorker gptOriginalReceiver gptParserLoop;
  };
  gpt-debug-utils = pkgs.callPackage ./pkgs/gpt-debug-utils {
    mobileNixosSrc = inputs.mobile-nixos;
    inherit ufsGptWorker gptOriginalReceiver;
  };
  crypto-debug-utils = cryptoDebugUtils;
  ufs-debug-utils = pkgs.callPackage ./pkgs/ufs-debug-utils {
    inherit cryptoDebugUtils ufsFilesystemWorker ufsImageRestoreWorker ufsImageReceiver;
  };
  kernel-config = pkgs.callPackage ./pkgs/kernel { kernelSrc = inputs.linux-shiba; };
  kernel = pkgs.callPackage ./pkgs/kernel {
    kernelSrc = inputs.linux-shiba;
    configOnly = false;
  };
  kernel-watchdog-core-config = watchdogKernel ./pkgs/kernel/config-watchdog-core true;
  kernel-watchdog-core = watchdogKernel ./pkgs/kernel/config-watchdog-core false;
  kernel-watchdog-trace-config = watchdogKernel ./pkgs/kernel/config-watchdog-trace true;
  kernel-watchdog-trace = watchdogKernel ./pkgs/kernel/config-watchdog-trace false;
  kernel-crypto-ram-config = watchdogKernel ./pkgs/kernel/config-crypto-ram true;
  kernel-crypto-ram = watchdogKernel ./pkgs/kernel/config-crypto-ram false;
  kernel-ufs-filesystem-config = ufsKernel "filesystem" ./pkgs/kernel/config-ufs-filesystem true;
  kernel-ufs-filesystem = ufsKernel "filesystem" ./pkgs/kernel/config-ufs-filesystem false;
  kernel-ufs-image-restore-config = ufsKernel "restore" ./pkgs/kernel/config-ufs-image-restore true;
  kernel-ufs-image-restore = ufsKernel "restore" ./pkgs/kernel/config-ufs-image-restore false;
  kernel-stage2-readonly-config = ufsKernel "stage2-readonly" ./pkgs/kernel/config-stage2-readonly true;
  kernel-stage2-readonly = stage2ReadonlyKernel;
  kernel-stage2-mobile = pkgs.callPackage ./pkgs/kernel-mobile {
    kernel = stage2ReadonlyKernel;
    # These are override controls, not injectable packages/registries.
    kernelPatches = [ ];
    features = { };
    randstructSeed = "";
  };
  kernel-system-config = ufsKernel "system-readonly" ./pkgs/kernel-system/config true;
  kernel-root-config = ufsKernelFrom inputs.linux-shiba-root "system-root" ./pkgs/kernel-root/config true;
  kernel-root = rootKernel;
  kernel-display-probe-config = displayProbeKernelFrom true;
  kernel-display-probe = displayProbeKernelFrom false;
  kernel-display-console-config = displayConsoleKernelFrom true;
  kernel-display-console = displayConsoleKernelFrom false;
  kernel-handheld-config = handheldKernelFrom true;
  kernel-handheld = handheldKernelFrom false;
  kernel-handheld-stable-config = stableHandheldKernelFrom true;
  kernel-handheld-stable = stableHandheldKernelFrom false;
  kernel-handheld-stable-mobile = pkgs.callPackage ./pkgs/kernel-mobile {
    kernel = stableHandheldKernelFrom false;
    profile = "system-root";
    configFile = "${stableHandheldKernelFrom true}/config";
    kernelPatches = [ ];
    features = { };
    randstructSeed = "";
  };
  bcm4398-link-check = pkgs.callPackage ./pkgs/bcm4398 { kernel = handheldKernelFrom false; };
  shiba-phosh-preview = import ./pkgs/shiba-phosh-preview { inherit inputs pkgs; };
  shiba-station = import ./pkgs/shiba-station { inherit pkgs; };
  shiba-wireless-regdb = pkgs.wireless-regdb;
  kernel-handheld-mobile = pkgs.callPackage ./pkgs/kernel-mobile {
    kernel = handheldKernelFrom false;
    profile = "system-root";
    configFile = "${handheldKernelFrom true}/config";
    kernelPatches = [ ];
    features = { };
    randstructSeed = "";
  };
  kernel-gpt-config = ufsKernelFrom inputs.linux-shiba-gpt "gpt-original" ./pkgs/kernel-gpt/config true;
  kernel-gpt = ufsKernelFrom inputs.linux-shiba-gpt "gpt-original" ./pkgs/kernel-gpt/config false;
  kernel-gpt-repair-config = gptRepairKernelConfig;
  kernel-gpt-repair-objects = gptRepairKernelObjects;
  kernel-gpt-header-first-objects =
    gptPolicyKernelObjects (gptHeaderFirstKernelFrom true) "shiba-gpt-header-first-kernel-objects";
  kernel-gpt-header-first = gptHeaderFirstKernelFrom false;
  kernel-gpt-primary-header-pilot-objects =
    gptPolicyKernelObjects (gptPrimaryHeaderPilotKernel true) "shiba-gpt-primary-header-pilot-kernel-objects";
  kernel-gpt-primary-header-pilot = gptPrimaryHeaderPilotKernel false;
  kernel-gpt-rollback-objects = gptPolicyKernelObjects (gptRollbackKernelFrom true) "shiba-gpt-rollback-kernel-objects";
  kernel-gpt-rollback = gptRollbackKernelFrom false;
  kernel-bootloader-config = bootloaderKernelConfig;
  kernel-bootloader-objects = bootloaderKernelObjects;
  kernel-bootloader = bootloaderKernelFrom false;
  kernel-bootloader-control-config = bootloaderControlConfig;
  kernel-bootloader-control-objects = bootloaderControlObjects;
  kernel-bootloader-control = bootloaderControlImage;
  bootloader-control-check = pkgs.callPackage ./pkgs/bootloader-control-check {
    kernelSrc = inputs.linux-shiba-selector-control;
    defaultOffConfig = bootloaderControlDefaultOffConfig;
  };
  kernel-root-mobile = pkgs.callPackage ./pkgs/kernel-mobile {
    kernel = rootKernel;
    profile = "system-root";
    kernelPatches = [ ];
    features = { };
    randstructSeed = "";
  };
  kernel-system-mobile = pkgs.callPackage ./pkgs/kernel-mobile {
    kernel = systemReadonlyKernel;
    profile = "system-readonly";
    kernelPatches = [ ];
    features = { };
    randstructSeed = "";
  };
  kernel-display-probe-mobile = pkgs.callPackage ./pkgs/kernel-mobile {
    kernel = displayProbeKernelFrom false;
    profile = "system-root";
    configFile = displayProbeConfig;
    kernelPatches = [ ];
    features = { };
    randstructSeed = "";
  };
  kernel-display-console-mobile = pkgs.callPackage ./pkgs/kernel-mobile {
    kernel = displayConsoleKernelFrom false;
    profile = "system-root";
    configFile = "${displayConsoleKernelFrom true}/config";
    kernelPatches = [ ];
    features = { };
    randstructSeed = "";
  };
}
