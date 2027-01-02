# SPDX-License-Identifier: GPL-2.0-only
# The public SSH key and reviewed layout are machine-specific inputs.
{ inputs, authorizedKey, layoutFile }:
let
  inherit (inputs.nixpkgs) lib;
  lines = file: lib.filter (line: line != "") (lib.splitString "\n" (builtins.readFile file));
  keys = lines authorizedKey;
  hashes = lines layoutFile;
  ramdisk = ramdiskFor false;
  ramdiskFor = stable: configuration: (buildFor stable configuration).initialRamdisk;
  buildFor = stableHandheld: configuration:
    let
      inherit (import ./evaluate-shiba.nix {
        inherit configuration inputs stableHandheld;
        profile = "physical-root-touch";
        authorizedKeys = keys;
        rootLayoutDigest = builtins.head hashes;
      }) config;
      failures = map (item: item.message) (lib.filter (a: !a.assertion) config.assertions);
    in
    assert lib.assertMsg (failures == [ ]) (builtins.toJSON failures);
    config.system.build;
  clientKernel = kernel: initialRamdisk: import ./handheld-v4.nix {
    inherit kernel initialRamdisk;
    inherit (import inputs.nixpkgs { system = "aarch64-linux"; }) fetchzip;
    storageFollow = true;
    developmentRoot = true;
    wlanPhyTest = true;
    wlanRetainTest = true;
    wlanReleaseTest = true;
    wlanHost = true;
    wlanClient = true;
  };
  freezerKernel = kernel: initialRamdisk: wlanSlab: import ./handheld-v4.nix {
    inherit kernel initialRamdisk wlanSlab;
    inherit (import inputs.nixpkgs { system = "aarch64-linux"; }) fetchzip;
    storageFollow = true;
    developmentRoot = true;
    wlanPhyTest = true;
    wlanRetainTest = true;
    wlanReleaseTest = true;
    wlanHost = true;
    wlanClient = true;
    wlanAwake = true;
    wlanFreezer = true;
  };
  # Preserve the short test's budgets, but require a detached, idle
  # USB sink. Allow room for a complete on-device log without UART.
  unpluggedKernel = kernel: { pname, extraPatch ? "" }: kernel.overrideAttrs (old: {
    inherit pname;
    postConfigure = old.postConfigure + ''
      grep '^CONFIG_' .config > wired.enabled
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-wifi-unplugged.patch}
    '' + extraPatch + ''
      bash scripts/config --enable SHIBA_PHOSH_WIFI_UNPLUGGED_TEST --set-val LOG_BUF_SHIFT 22
      make "''${kernelMakeFlags[@]}" olddefconfig
      grep -Fxq CONFIG_SHIBA_PHOSH_WIFI_UNPLUGGED_TEST=y .config
      grep -Fxq CONFIG_LOG_BUF_SHIFT=22 .config
      grep '^CONFIG_' .config | grep -Fxv CONFIG_SHIBA_PHOSH_WIFI_UNPLUGGED_TEST=y \
        | sed 's/^CONFIG_LOG_BUF_SHIFT=22$/CONFIG_LOG_BUF_SHIFT=17/' > unplugged.enabled
      cmp wired.enabled unplugged.enabled
    '';
  });
in
assert lib.assertMsg (builtins.length keys == 1 && lib.hasPrefix "ssh-ed25519 " (builtins.head keys))
  "Provide one Ed25519 public key.";
assert lib.assertMsg (builtins.length hashes == 1 && builtins.match "[a-f0-9]{64}" (builtins.head hashes) != null)
  "Provide the reviewed physical-root layout fingerprint.";
rec {
  initialRamdisk = ramdisk { };
  autoReconnectRamdisk = ramdisk ../profiles/handheld-usb-reconnect.nix;
  developmentRootRamdisk = ramdisk ../profiles/handheld-development-root.nix;
  # Stage 2 only. The selected boot image already supplies stage 1.
  stablePhoshSystem = stablePhoshSystemFor { };
  stablePhoshSystemFor = settings: (buildFor true {
    imports = [ ../profiles/handheld-development-root.nix ../modules/shiba-phosh.nix ];
    mobile.shiba.phosh = settings // { enable = true; };
  }).toplevel;
  stableRootRamdisk = ramdiskFor true ../profiles/handheld-development-root.nix;
  developmentRootKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = developmentRootRamdisk;
    storageFollow = true;
    developmentRoot = true;
  };
  gaugeKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = developmentRootRamdisk;
    storageFollow = true;
    developmentRoot = true;
    gauge = true;
  };
  sideKeysKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = developmentRootRamdisk;
    storageFollow = true;
    developmentRoot = true;
    sideKeys = true;
  };
  wlanPhyTestKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = developmentRootRamdisk;
    storageFollow = true;
    developmentRoot = true;
    wlanPhyTest = true;
  };
  wlanRetainTestKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = developmentRootRamdisk;
    storageFollow = true;
    developmentRoot = true;
    wlanPhyTest = true;
    wlanRetainTest = true;
  };
  wlanReleaseTestKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = developmentRootRamdisk;
    storageFollow = true;
    developmentRoot = true;
    wlanPhyTest = true;
    wlanRetainTest = true;
    wlanReleaseTest = true;
  };
  wlanHostKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = developmentRootRamdisk;
    storageFollow = true;
    developmentRoot = true;
    wlanPhyTest = true;
    wlanRetainTest = true;
    wlanReleaseTest = true;
    wlanHost = true;
  };
  wlanTransportKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = developmentRootRamdisk;
    storageFollow = true;
    developmentRoot = true;
    wlanPhyTest = true;
    wlanRetainTest = true;
    wlanReleaseTest = true;
    wlanHost = true;
    wlanTransport = true;
  };
  wlanMsiPreflightKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = developmentRootRamdisk;
    storageFollow = true;
    developmentRoot = true;
    wlanPhyTest = true;
    wlanRetainTest = true;
    wlanReleaseTest = true;
    wlanHost = true;
    wlanTransport = true;
    wlanMsiPreflight = true;
  };
  wlanAttachKernel = import ./handheld-v4.nix {
    inherit kernel;
    inherit (import inputs.nixpkgs { system = "aarch64-linux"; }) fetchzip;
    initialRamdisk = developmentRootRamdisk;
    storageFollow = true;
    developmentRoot = true;
    wlanPhyTest = true;
    wlanRetainTest = true;
    wlanReleaseTest = true;
    wlanHost = true;
    wlanClient = true;
    wlanAttach = true;
  };
  wlanClientKernel = clientKernel kernel developmentRootRamdisk;
  # Retain the exact kernel identity paired with existing station profiles.
  stableWlanOriginalKernel = clientKernel
    (import ../packages.nix { inherit inputs; }).kernel-handheld-stable stableRootRamdisk;
  # USB-only observer. Keep the provisioned client and its identity unchanged.
  stableWlanRejoinKernel = stableWlanOriginalKernel.overrideAttrs (old: {
    pname = "shiba-wlan-rejoin";
    postPatch = old.postPatch + ''
      patch -p1 --fuzz=0 < ${../pkgs/bcm4398/shiba-disconnect-source.patch}
      patch -d "$target" -p1 --fuzz=0 < ${../pkgs/bcm4398/shiba-rejoin.patch}
    '';
    postInstall = (old.postInstall or "") + "\ntest -s $out/Image\n";
  });
  # Same USB recorder, with the queued disconnect experiment enabled.
  stableWlanLeaveKernel = stableWlanRejoinKernel.overrideAttrs (old: {
    postPatch = old.postPatch + ''
      patch -p1 --fuzz=0 < ${../pkgs/bcm4398/shiba-disconnect-complete.patch}
      patch -p1 --fuzz=0 < ${../pkgs/bcm4398/cfg80211-queued-disconnect.patch}
    '';
  });
  # Default client without the caller tags, driver recorder or completion log.
  stableWlanQueueKernel = stableWlanOriginalKernel.overrideAttrs (old: {
    postPatch = old.postPatch + ''
      patch -p1 --fuzz=0 < ${../pkgs/bcm4398/cfg80211-leave.patch}
      patch -p1 --fuzz=0 < ${../pkgs/bcm4398/cfg80211-queued-disconnect.patch}
    '';
  });
  stableWlanClientKernel = stableWlanQueueKernel;
  # USB trial on the normal Phosh root. Preserve the existing paired client.
  stableWlanKeysKernel = stableWlanClientKernel.overrideAttrs (old: {
    pname = "shiba-wlan-keys";
    postPatch = old.postPatch + ''
      patch -p1 --fuzz=0 < ${../patches/shiba-gpio-keys-awake.patch}
    '';
    postConfigure = old.postConfigure + ''
      cp .config wlan-client.config
      bash scripts/config --enable INPUT_KEYBOARD --enable KEYBOARD_GPIO --disable KEYBOARD_ATKBD
      make "''${kernelMakeFlags[@]}" olddefconfig
      python3 ${../pkgs/kernel-handheld/verify-wlan-keys.py} \
        ${../pkgs/kernel-handheld/verify-embedded.py} normalized.config wlan-client.config .config
    '';
  });
  # Isolate the installed desktop from radio startup for one powered UFS test.
  stablePhoshFreezerKernel = phoshFreezerKernel false;
  stablePhoshScsiKernel = phoshFreezerKernel true;
  # Build the device PM lists without offering system sleep or CPU hotplug.
  stablePhoshPrepareKernel = stablePhoshScsiKernel.overrideAttrs (old: {
    pname = "shiba-phosh-prepare";
    postConfigure = old.postConfigure + ''
      # Introduce the new PM option only after the exact base config check.
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-prepare.patch}
      bash scripts/config --enable SHIBA_PHOSH_PREPARE_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      python3 ${../pkgs/kernel-handheld/verify-phosh-freezer.py} --prepare wlan-keys.config .config
    '';
  });
  # Run only regular callbacks, with UFS and USB retained.
  stablePhoshDevpmKernel = stablePhoshPrepareKernel.overrideAttrs (old: {
    pname = "shiba-phosh-devpm";
    postConfigure = old.postConfigure + ''
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-devpm.patch}
      bash scripts/config --enable SHIBA_PHOSH_DEVPM_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      python3 ${../pkgs/kernel-handheld/verify-phosh-freezer.py} --devpm wlan-keys.config .config
    '';
  });
  # Retain pin state while the PM core disables and restores runtime PM.
  stablePhoshLateKernel = stablePhoshDevpmKernel.overrideAttrs (old: {
    pname = "shiba-phosh-late";
    postConfigure = old.postConfigure + ''
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-late.patch}
      bash scripts/config --enable SHIBA_PHOSH_LATE_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      python3 ${../pkgs/kernel-handheld/verify-phosh-freezer.py} --late wlan-keys.config .config
    '';
  });
  # Pair device IRQ suspension with immediate resume, keeping noirq drivers off.
  stablePhoshNoirqKernel = stablePhoshLateKernel.overrideAttrs (old: {
    pname = "shiba-phosh-noirq";
    postConfigure = old.postConfigure + ''
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-noirq.patch}
      bash scripts/config --enable SHIBA_PHOSH_NOIRQ_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      python3 ${../pkgs/kernel-handheld/verify-phosh-freezer.py} --noirq wlan-keys.config .config
    '';
  });
  # Reverse immediately after running the checked platform noirq callbacks.
  stablePhoshCallbacksKernel = stablePhoshNoirqKernel.overrideAttrs (old: {
    pname = "shiba-phosh-callbacks";
    postConfigure = old.postConfigure + ''
      grep '^CONFIG_' .config > noirq.enabled
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-callbacks.patch}
      bash scripts/config --enable SHIBA_PHOSH_CALLBACKS_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      grep -Fxq CONFIG_SHIBA_PHOSH_CALLBACKS_TEST=y .config
      grep '^CONFIG_' .config | grep -Fxv CONFIG_SHIBA_PHOSH_CALLBACKS_TEST=y > callbacks.enabled
      cmp noirq.enabled callbacks.enabled
    '';
  });
  # Bound a single kernel timer wait inside the device IRQ transition.
  stablePhoshIrqTimerKernel = stablePhoshNoirqKernel.overrideAttrs (old: {
    pname = "shiba-phosh-irq-timer";
    postConfigure = old.postConfigure + ''
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-irq-timer.patch}
      bash scripts/config --enable SHIBA_PHOSH_IRQ_TIMER_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      python3 ${../pkgs/kernel-handheld/verify-phosh-freezer.py} --irq-timer wlan-keys.config .config
    '';
  });
  # Run the kernel's s2idle loop with only the test timers as wake sources.
  stablePhoshIdleLoopKernel = stablePhoshIrqTimerKernel.overrideAttrs (old: {
    pname = "shiba-phosh-idle-loop";
    postConfigure = old.postConfigure + ''
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-idle-loop.patch}
      bash scripts/config --enable SHIBA_PHOSH_IDLE_LOOP_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      python3 ${../pkgs/kernel-handheld/verify-phosh-freezer.py} --idle-loop wlan-keys.config .config
    '';
  });
  # Keep the driver noirq callbacks active across both timed waits.
  stablePhoshCallbacksIdleKernel = stablePhoshIdleLoopKernel.overrideAttrs (old: {
    pname = "shiba-phosh-callbacks-idle";
    postConfigure = old.postConfigure + ''
      grep '^CONFIG_' .config > idle.enabled
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-callbacks.patch}
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-callbacks-idle.patch}
      bash scripts/config --enable SHIBA_PHOSH_CALLBACKS_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      grep -Fxq CONFIG_SHIBA_PHOSH_CALLBACKS_TEST=y .config
      grep '^CONFIG_' .config | grep -Fxv CONFIG_SHIBA_PHOSH_CALLBACKS_TEST=y > callbacks.enabled
      cmp idle.enabled callbacks.enabled
    '';
  });
  # Follow the idle-loop control with a Power wake and a timer fallback.
  stablePhoshPowerWakeKernel = stablePhoshIdleLoopKernel.overrideAttrs (old: {
    pname = "shiba-phosh-power-wake";
    postConfigure = old.postConfigure + ''
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-power-wake.patch}
      bash scripts/config --enable SHIBA_PHOSH_POWER_WAKE_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      python3 ${../pkgs/kernel-handheld/verify-phosh-freezer.py} --power-wake wlan-keys.config .config
    '';
  });
  # Repeat bounded idle cycles on the same Phosh boot.
  stablePhoshIdleCyclesKernel = stablePhoshPowerWakeKernel.overrideAttrs (old: {
    pname = "shiba-phosh-idle-cycles";
    postConfigure = old.postConfigure + ''
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-idle-cycles.patch}
      bash scripts/config --enable SHIBA_PHOSH_IDLE_CYCLES_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      python3 ${../pkgs/kernel-handheld/verify-phosh-freezer.py} --idle-cycles wlan-keys.config .config
    '';
  });
  # Test the Wi-Fi PCIe host only after Phosh has thawed.
  stablePhoshThawPcieKernel = stablePhoshIdleCyclesKernel.overrideAttrs (old: {
    pname = "shiba-phosh-thaw-pcie";
    postConfigure = old.postConfigure + ''
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-thaw-pcie.patch}
      bash scripts/config --enable SHIBA_PHOSH_THAW_PCIE_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      python3 ${../pkgs/kernel-handheld/verify-phosh-freezer.py} --thaw-pcie wlan-keys.config .config
    '';
  });
  # Allow Wi-Fi client startup after the Phosh wake and PCIe checks.
  stablePhoshThawWifiKernel = stablePhoshThawPcieKernel.overrideAttrs (old: {
    pname = "shiba-phosh-thaw-wifi";
    postConfigure = old.postConfigure + ''
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-thaw-wifi.patch}
      patch -d drivers/net/wireless/broadcom/bcm4398 -p1 --fuzz=0 < ${../pkgs/bcm4398/shiba-firmware-preflight.patch}
      bash scripts/config --enable SHIBA_PHOSH_THAW_WIFI_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      python3 ${../pkgs/kernel-handheld/verify-phosh-freezer.py} --thaw-wifi wlan-keys.config .config
    '';
  });
  # Keep the same PM list walks, with one station lifetime on each side.
  stablePhoshWifiResumeKernel = stablePhoshIdleCyclesKernel.overrideAttrs (old: {
    pname = "shiba-phosh-wifi-resume";
    postPatch = old.postPatch + (import ../pkgs/bcm4398/awake.nix) + ''
      patch -d "$target" -p1 --fuzz=0 < ${../pkgs/bcm4398/shiba-firmware-preflight.patch}
    '';
    postConfigure = old.postConfigure + ''
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-thaw-pcie.patch}
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-thaw-wifi.patch}
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-wifi-resume.patch}
      bash scripts/config --enable SHIBA_WLAN_AWAKE_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      python3 ${../pkgs/kernel-handheld/verify-phosh-freezer.py} --wifi-resume wlan-keys.config .config
    '';
  });
  # Match one verified radio stop and restart to each numbered idle cycle.
  stablePhoshWifiCyclesKernel = stablePhoshWifiResumeKernel.overrideAttrs (old: {
    pname = "shiba-phosh-wifi-cycles";
    postConfigure = old.postConfigure + ''
      cp .config wifi-resume.config
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-wifi-cycles.patch}
      bash scripts/config --enable SHIBA_PHOSH_WIFI_CYCLES_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      grep -Fxq CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST=y .config
      grep '^CONFIG_' wifi-resume.config > resume.enabled
      grep '^CONFIG_' .config | grep -Fxv CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST=y > cycles.enabled
      cmp resume.enabled cycles.enabled
    '';
  });
  # Check driver noirq callbacks with the radio stopped for each timed wake.
  stablePhoshWifiCallbacksKernel = stablePhoshWifiCyclesKernel.overrideAttrs (old: {
    pname = "shiba-phosh-wifi-callbacks";
    postConfigure = old.postConfigure + ''
      grep '^CONFIG_' .config > cycles.enabled
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-callbacks.patch}
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-callbacks-idle.patch}
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-wifi-callbacks.patch}
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-wifi-power.patch}
      bash scripts/config --enable SHIBA_PHOSH_CALLBACKS_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      grep -Fxq CONFIG_SHIBA_PHOSH_CALLBACKS_TEST=y .config
      grep '^CONFIG_' .config | grep -Fxv CONFIG_SHIBA_PHOSH_CALLBACKS_TEST=y > callbacks.enabled
      cmp cycles.enabled callbacks.enabled
    '';
  });
  stablePhoshWifiUnpluggedKernel = unpluggedKernel stablePhoshWifiCyclesKernel {
    pname = "shiba-phosh-wifi-unplugged";
  };
  stablePhoshWifiCallbacksUnpluggedKernel = unpluggedKernel stablePhoshWifiCallbacksKernel {
    pname = "shiba-phosh-wifi-callbacks-unplugged";
    extraPatch = ''
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-callbacks-unplugged.patch}
    '';
  };
  # Keep the meter and the longer timer out of the installed and control images.
  stablePhoshWifiMeterKernel = stablePhoshWifiCallbacksUnpluggedKernel.overrideAttrs (old: {
    pname = "shiba-phosh-wifi-meter";
    postConfigure = old.postConfigure + ''
      grep '^CONFIG_' .config > unmetered.enabled
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-meter.patch}
      bash scripts/config --enable BATTERY_MAX17042 --enable SHIBA_MAX77759_GAUGE \
        --enable SHIBA_MAX77759_AUTO --enable SHIBA_PHOSH_METER_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      for option in BATTERY_MAX17042 SHIBA_MAX77759_GAUGE SHIBA_MAX77759_AUTO SHIBA_PHOSH_METER_TEST; do
        grep -Fxq "CONFIG_$option=y" .config
      done
      grep '^CONFIG_' .config | grep -Ev '^CONFIG_(BATTERY_MAX17042|SHIBA_MAX77759_(GAUGE|AUTO)|SHIBA_PHOSH_METER_TEST)=y$' > meter.enabled
      cmp unmetered.enabled meter.enabled
    '';
  });
  stablePhoshWifiMeterLongKernel = stablePhoshWifiMeterKernel.overrideAttrs (old: {
    pname = "shiba-phosh-wifi-meter-long";
    postConfigure = old.postConfigure + ''
      grep '^CONFIG_' .config > short-meter.enabled
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-meter-long.patch}
      bash scripts/config --enable SHIBA_PHOSH_METER_LONG_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      grep -Fxq CONFIG_SHIBA_PHOSH_METER_LONG_TEST=y .config
      grep '^CONFIG_' .config | grep -Fxv CONFIG_SHIBA_PHOSH_METER_LONG_TEST=y > long-meter.enabled
      cmp short-meter.enabled long-meter.enabled
    '';
  });
  # Use this binary for both nohz=on and the nohz=off control.
  stablePhoshWifiTicksKernel = stablePhoshWifiMeterLongKernel.overrideAttrs (old: {
    pname = "shiba-phosh-wifi-ticks";
    postConfigure = old.postConfigure + ''
      grep -Fxq CONFIG_HZ_PERIODIC=y .config
      grep '^CONFIG_' .config | grep -Fxv CONFIG_HZ_PERIODIC=y > periodic.enabled
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-ticks.patch}
      bash scripts/config --disable HZ_PERIODIC --enable NO_HZ_IDLE --enable SHIBA_PHOSH_TICK_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      for option in SHIBA_PHOSH_TICK_TEST NO_HZ_IDLE NO_HZ_COMMON TICK_ONESHOT; do
        grep -Fxq "CONFIG_$option=y" .config
      done
      grep '^CONFIG_' .config | grep -Ev '^CONFIG_(SHIBA_PHOSH_TICK_TEST|NO_HZ_IDLE|NO_HZ_COMMON|TICK_ONESHOT)=y$' > ticks.enabled
      diff -u periodic.enabled ticks.enabled
    '';
  });
  # Read only known Zuma domain status bits during the tickless trial.
  stablePhoshWifiDomainsKernel = stablePhoshWifiTicksKernel.overrideAttrs (old: {
    pname = "shiba-phosh-wifi-domains";
    postConfigure = old.postConfigure + ''
      grep '^CONFIG_' .config > before-domains.enabled
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-domains.patch}
      bash scripts/config --enable SHIBA_PHOSH_DOMAIN_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      grep -Fxq CONFIG_SHIBA_PHOSH_DOMAIN_TEST=y .config
      grep '^CONFIG_' .config | grep -Fxv CONFIG_SHIBA_PHOSH_DOMAIN_TEST=y > domains.enabled
      diff -u before-domains.enabled domains.enabled
    '';
  });
  # Clip WFI path intervals at the boundaries of each long wait.
  stablePhoshWifiWfiKernel = stablePhoshWifiDomainsKernel.overrideAttrs (old: {
    pname = "shiba-phosh-wifi-wfi";
    postConfigure = old.postConfigure + ''
      grep '^CONFIG_' .config > before-wfi.enabled
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-wfi.patch}
      bash scripts/config --enable SHIBA_PHOSH_WFI_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      grep -Fxq CONFIG_SHIBA_PHOSH_WFI_TEST=y .config
      grep '^CONFIG_' .config | grep -Fxv CONFIG_SHIBA_PHOSH_WFI_TEST=y > wfi.enabled
      diff -u before-wfi.enabled wfi.enabled
    '';
  });
  # Five passive observations per cycle, with no PMIC meter enabled.
  stablePhoshWifiRatesKernel = stablePhoshWifiDomainsKernel.overrideAttrs (old: {
    pname = "shiba-phosh-wifi-rates";
    postConfigure = old.postConfigure + ''
      grep '^CONFIG_' .config > before-rates.enabled
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-rates.patch}
      bash scripts/config --enable SHIBA_PHOSH_RATE_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      grep -Fxq CONFIG_SHIBA_PHOSH_RATE_TEST=y .config
      grep '^CONFIG_' .config | grep -Fxv CONFIG_SHIBA_PHOSH_RATE_TEST=y > rates.enabled
      diff -u before-rates.enabled rates.enabled
    '';
  });
  # The meter consumes all channel accumulations. Keep it USB trial only.
  stablePhoshWifiGpuMeterKernel = stablePhoshWifiDomainsKernel.overrideAttrs (old: {
    pname = "shiba-phosh-wifi-gpu-meter";
    postConfigure = old.postConfigure + ''
      grep '^CONFIG_' .config > before-gpu-meter.enabled
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-gpu-meter.patch}
      bash scripts/config --enable SHIBA_PHOSH_GPU_METER_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      grep -Fxq CONFIG_SHIBA_PHOSH_GPU_METER_TEST=y .config
      grep '^CONFIG_' .config | grep -Fxv CONFIG_SHIBA_PHOSH_GPU_METER_TEST=y > gpu-meter.enabled
      diff -u before-gpu-meter.enabled gpu-meter.enabled
    '';
  });
  # Reuse the meter implementation, selecting just the S2MPG14 channels.
  stablePhoshWifiMainMeterKernel = stablePhoshWifiDomainsKernel.overrideAttrs (old: {
    pname = "shiba-phosh-wifi-main-meter";
    postConfigure = old.postConfigure + ''
      grep '^CONFIG_' .config > before-main-meter.enabled
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-gpu-meter.patch}
      mv drivers/soc/samsung/shiba-gpu-meter.c drivers/soc/samsung/shiba-rail-meter.c
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-main-meter.patch}
      bash scripts/config --enable SHIBA_PHOSH_MAIN_METER_TEST
      make "''${kernelMakeFlags[@]}" olddefconfig
      grep -Fxq CONFIG_SHIBA_PHOSH_MAIN_METER_TEST=y .config
      grep '^CONFIG_' .config | grep -Fxv CONFIG_SHIBA_PHOSH_MAIN_METER_TEST=y > main-meter.enabled
      diff -u before-main-meter.enabled main-meter.enabled
    '';
  });
  # A separate opt-in image leaves the short radio profile at three wakes.
  stablePhoshWifiEnduranceKernel = stablePhoshWifiCyclesKernel.overrideAttrs (old: {
    pname = "shiba-phosh-wifi-endurance";
    postConfigure = old.postConfigure + ''
      grep '^CONFIG_' .config > short.enabled
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-wifi-endurance.patch}
      # The bootloader appends log_buf_len=1024K after the image command
      # line. Set the compiled minimum to retain all thirty wakes.
      bash scripts/config --enable SHIBA_PHOSH_WIFI_ENDURANCE_TEST --set-val LOG_BUF_SHIFT 22
      make "''${kernelMakeFlags[@]}" olddefconfig
      grep -Fxq CONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST=y .config
      grep -Fxq CONFIG_LOG_BUF_SHIFT=22 .config
      grep '^CONFIG_' .config | grep -Fxv CONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST=y \
        | sed 's/^CONFIG_LOG_BUF_SHIFT=22$/CONFIG_LOG_BUF_SHIFT=17/' > endurance.enabled
      cmp short.enabled endurance.enabled
    '';
  });
  phoshFreezerKernel = scsi: stableWlanKeysKernel.overrideAttrs (old: {
    pname = if scsi then "shiba-phosh-scsi" else "shiba-phosh-freezer";
    postPatch = old.postPatch + ''
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-freezer.patch}
    '' + (if scsi then ''
      patch -p1 --fuzz=0 < ${../patches/shiba-phosh-scsi.patch}
    '' else "");
    postConfigure = old.postConfigure + ''
      cp .config wlan-keys.config
      bash scripts/config --enable SHIBA_PHOSH_FREEZER_TEST ${if scsi then "--enable SHIBA_PHOSH_SCSI_TEST" else ""}
      make "''${kernelMakeFlags[@]}" olddefconfig
      python3 ${../pkgs/kernel-handheld/verify-phosh-freezer.py} ${if scsi then "--scsi" else ""} wlan-keys.config .config
    '';
  });
  wlanAwakeKernel = import ./handheld-v4.nix {
    inherit kernel;
    inherit (import inputs.nixpkgs { system = "aarch64-linux"; }) fetchzip;
    initialRamdisk = developmentRootRamdisk;
    storageFollow = true;
    developmentRoot = true;
    wlanPhyTest = true;
    wlanRetainTest = true;
    wlanReleaseTest = true;
    wlanHost = true;
    wlanClient = true;
    wlanAwake = true;
  };
  wlanFreezerKernel = freezerKernel kernel developmentRootRamdisk false;
  wlanSlabKernel = freezerKernel kernel developmentRootRamdisk true;
  keymintStageRamdisk = ramdisk ../profiles/handheld-keymint-stage.nix;
  keymintStageKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = keymintStageRamdisk;
    storageFollow = true;
  };
  storageProbeKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = autoReconnectRamdisk;
    storageProbe = true;
  };
  storageFirstKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = autoReconnectRamdisk;
    storageFirst = true;
  };
  storageCounterKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = autoReconnectRamdisk;
    storageCounter = true;
  };
  storageThirdKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = autoReconnectRamdisk;
    storageThird = true;
  };
  storageLastKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = autoReconnectRamdisk;
    storageLast = true;
  };
  storagePairKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = autoReconnectRamdisk;
    storagePair = true;
  };
  storageWalkKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = autoReconnectRamdisk;
    storageWalk = true;
  };
  storageOpenKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = autoReconnectRamdisk;
    storageOpen = true;
  };
  storageMissingKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = autoReconnectRamdisk;
    storageMissing = true;
  };
  storageFallbackKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = autoReconnectRamdisk;
    storageFallback = true;
  };
  storageFollowKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = autoReconnectRamdisk;
    storageFollow = true;
  };
  storageGenerateKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = autoReconnectRamdisk;
    storageGenerate = true;
  };
  storageReadyKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = autoReconnectRamdisk;
    storageReady = true;
  };
  ufsGeometryKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = autoReconnectRamdisk;
    geometryTest = true;
  };
  ufsReadyKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = autoReconnectRamdisk;
    readyTest = true;
  };
  autoReconnectKernel = import ./handheld-v4.nix {
    inherit kernel;
    initialRamdisk = autoReconnectRamdisk;
    reconnect = true;
  };
  kernel = (import ../packages.nix { inherit inputs; }).kernel-handheld;
  embeddedKernel = import ./handheld-v4.nix { inherit kernel initialRamdisk; };
  reconnectKernel = import ./handheld-v4.nix {
    inherit kernel initialRamdisk;
    reconnect = true;
  };
  maintenanceKernel = import ./handheld-v4.nix {
    inherit kernel initialRamdisk;
    maintenance = true;
  };
  keymintKernel = import ./handheld-v4.nix {
    inherit kernel initialRamdisk;
    keymint = true;
  };
  keymintTestKernel = import ./handheld-v4.nix {
    inherit kernel initialRamdisk;
    keymintTest = true;
  };
}
