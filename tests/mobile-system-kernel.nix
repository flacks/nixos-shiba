{ inputs, mobileSource, dtb, authorizedKey }:
let
  e = import ../nix/evaluate-shiba.nix {
    inherit inputs mobileSource dtb;
    authorizedKeys = [ (builtins.readFile authorizedKey) ];
  };
  c = e.config;
  k = c.boot.kernelPackages.kernel;
  # These correspond to consumers in the evaluated system, beyond NixOS's
  # generic predicates: boot ID, OpenSSH login timer, firewall, PrivateNetwork.
  required = [
    "SYSCTL" "POSIX_TIMERS" "NAMESPACES" "NET_NS" "IPV6" "RD_XZ"
    "NETFILTER" "NF_CONNTRACK" "NF_TABLES" "NF_TABLES_INET"
    "NF_TABLES_IPV4" "NF_TABLES_IPV6" "NFT_CT" "NETFILTER_XTABLES"
    "NFT_COMPAT" "NETFILTER_XT_MATCH_CONNTRACK" "NETFILTER_XT_MATCH_PKTTYPE"
  ];
in {
  missing = builtins.filter (name: !(k.config.isYes name)) required;
  failures = map (v: v.message) (builtins.filter (v: !v.assertion) c.assertions);
  predicates = builtins.length c.system.requiredKernelConfig;
  kernel = { drv = k.drvPath; out = k.outPath; release = k.modDirVersion; };
  stage1Kernel = c.mobile.boot.stage-1.kernel.package.drvPath;
  firewall = {
    inherit (c.networking.firewall) enable backend package;
    ipv6 = c.networking.enableIPv6;
  };
}
