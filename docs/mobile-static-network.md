# Static link through headless Mobile boot

`mobile-network-source` layers explicit network controls over the qualified
headless/watchdog source. It changes only the network module and its task.
Existing source outputs and all kernel/utility packages retain their identities.

The future Shiba device profile selects these values:

```nix
mobile.boot.stage-1.networking = {
  enable = true;
  interface = "usb0";
  IP = "172.16.88.2";
  hostIP = "172.16.88.1";
  netmask = "255.255.255.252";
  dhcp.enable = false;
};
```

With an explicit interface, the actual task waits only for that interface and
refuses to configure another if it disappears. It passes the explicit mask to
ifconfig. Disabling DHCP skips both its config write and daemon launch, so
there is no stage-1 lease writer to inherit through switch-root. When DHCP is
enabled with an explicit mask, its subnet agrees with the interface mask.

Defaults retain the existing interface order (rndis0, usb0, eth0), implicit
ifconfig mask, exact DHCP config and DHCP daemon. The default DHCP subnet is
still 255.255.255.0. A null interface/netmask selects those legacy behaviors.

The focused host test reconstructs the patch with GNU patch and executes the
actual Ruby task at modeled filesystem/process boundaries. Actual Nix module
evaluation checks defaults, exported bootConfig, disabled task and invalid
interface names. The realized source has exactly two changed leaves and 829
unchanged leaves out of 831. The actual qualified ARM MRuby compiler and loader
also compile and execute the task with modeled sysfs/process/file boundaries:
four behavior groups pass. Source and native evidence are independently
accepted in `artifacts/mobile-static-network-20261102/`.

These checks do not exercise a live link, full generated initrd or switch-root.
The device/root profile must still pin gadget
identity/MACs, static stage-2 network ownership and authenticated SSH, then pass
the configured initrd build and hardware checks.
