{ config, ... }:
let
  kernel = config.boot.kernelPackages.kernel;
in {
  # NixOS treats the presence of kernel.features as proof that requirements
  # were handled by the kernel builder. Recheck every consumer predicate for
  # this fixed external profile instead of inheriting that assumption.
  assertions = [
    {
      assertion = kernel.shibaMobileKernelInterface or false;
      message = "The Shiba kernel validation module requires its fixed-profile kernel interface.";
    }
    {
      assertion = config.system.requiredKernelConfig != [ ];
      message = "The Shiba kernel consumer must not erase system.requiredKernelConfig.";
    }
  ] ++ map (entry: {
    assertion = entry.assertion kernel.config;
    inherit (entry) message;
  }) config.system.requiredKernelConfig;
}
