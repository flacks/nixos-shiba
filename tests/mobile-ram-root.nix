{ inputs, repository, mobileSource, dtb, authorizedKey, configuration ? { }, includeProducts ? true }:
let
  e = import (repository + "/nix/evaluate-shiba.nix") {
    inherit inputs mobileSource dtb configuration;
    authorizedKeys = [ (builtins.readFile authorizedKey) ];
  };
  c = e.config;
  hasOption = e.options.mobile.boot.stage-1 ? ramRoot;
in { inherit hasOption; } // (if !hasOption then { } else {
  enabled = c.mobile.boot.stage-1.ramRoot.enable;
  policy = c.mobile.boot.stage-1.bootConfig.ramRoot or null;
  source = c.boot.initrd.luks.devices.mobile-root.device;
  root = c.fileSystems."/".device;
  failures = map (entry: entry.message) (builtins.filter (entry: !entry.assertion) c.assertions);
  requirements = builtins.length c.system.requiredKernelConfig;
  kernel = c.mobile.boot.stage-1.kernel.package.drvPath;
}) // (if !hasOption || !includeProducts then { } else {
  initrd = { drv = c.system.build.initialRamdisk.drvPath; out = c.system.build.initialRamdisk.outPath; };
  system = { drv = c.system.build.toplevel.drvPath; out = c.system.build.toplevel.outPath; };
})
