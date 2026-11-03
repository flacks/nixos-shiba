# Static USB network and kernel capabilities

Stage87 booted the encrypted RAM root through systemd and passed authenticated
SSH, a real PTY and more than 300 seconds of PID1 watchdog feeding. Physical UFS
remained read-only, and GrapheneOS B returned with capture and host cleanup
verified. However, networkd reported usb0 as `routable (failed)` despite its
service being active: SSH used the address inherited from early boot.

The generated network omitted LLDP settings. The pinned systemd 262 defaults to
receiving LLDP from routers, which opens an AF_PACKET socket. This kernel has
CONFIG_PACKET=n and MODULES=n; the observed address-family failure is consistent
with that capability gap. The networkd sandbox permits AF_PACKET.

The headless profile explicitly disables LLDP reception and emission on this
fixed USB management link. The kernel and early-boot configuration are unchanged.
`tests/mobile-usb-network.nix` evaluates the actual generated `.network` file and
the selected kernel's PACKET capability. Pass that JSON to
`python3 tests/mobile-usb-network.py` to check compatibility, including controls
for implicit reception, enabled reception and enabled emission without sockets.

Host configuration checks do not prove the fix on the phone. The next trial must
require networkd's usb0 link to reach `configured`, alongside working RNDIS,
authenticated SSH/PTY, encrypted-root identity and sustained watchdog feeding.
