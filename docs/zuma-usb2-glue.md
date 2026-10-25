# Zuma USB2 peripheral glue

Stage27 source cfe52ebfdaa39cf7d34019e30d08f57be3ca436b implements CONFIG_USB_DWC3_ZUMA, default off, for fixed peripheral /
high-speed operation. This is source qualification; Shiba board clients and
production kernel/configuration remain at the hardware-qualified stage22.
The glue owns BLKCON 0x11100000/0x200 and synchronously probes one DWC3 core at
0x11210000/0x10000. The existing eUSB PHY/repeater keep separate resources.

The initial profile retains real ref/link/bus clocks, exclusive reference-rate
protection and an extra runtime-PM usage reference while bound. Platform core
attaches the required domain; DWC3 owns runtime-PM enable/disable. System sleep
is excluded, runtime suspend is rejected, and the required PHY/LPM disable
properties prevent autonomous suspend in this profile. No dummy clock aliases,
combo-PHY or PMU writes are introduced.

BLKCON initialization uses checked masked writes, preserving unrelated fields.
It clears force-high VBUS bits, applies pinned QACT/filter timing, asserts link
reset, selects the USB2 pipe fallback and eUSB-only calibration route, then
releases reset. Clearing force-high is not proven force-low.

The core, PHY and gadget remain initialized across cable events. Connection
requires both a TCPM DEVICE data grant and a physical PRESENT == 1 snapshot.
The glue's role switch accepts NONE/DEVICE only, with no userspace override.
It reports the requested grant, not evidence of an electrical connection.
Unknown/error/malformed VBUS observations deny connection. Notifications are
asynchronous/coalescing; this is neither ordered edge delivery nor a hardware
interlock.

google,vbus-source identifies the TCPC device for blocking supply
notifications. The glue reads PRESENT only within a matching live callback;
it never retains or looks up a supply/provider pointer. The association is
deliberately non-owning: a standard reciprocal supply dependency would prevent
TCPM from probing, because TCPM acquires its role switch before registering
its supply. The notifier is registered before that switch; initial state
remains unknown until a notification. Normal TCPC teardown must revoke NONE.
Arbitrary provider disappearance without that contract is not qualified.

Callbacks only update state and queue work. Slow UDC stop/start runs outside
TCPM's port mutex and outside role-switch callbacks. The worker sets force-high
before permitting UDC VBUS, and removes UDC permission before clearing forcing.
A readback or synchronous connection-control failure latches glue failure,
attempts stop/mask and prevents automatic re-enable. Dependencies remain held
while bound. Neither a failed stop nor clearing forcing proves quiescence.

Common UDC changes initialize VBUS absence before list/device publication and
add a synchronous VBUS setter under connect_lock. VBUS gating stays separate
from function deactivation, so FunctionFS readiness cannot be overridden.
Explicit connect while absent does not leave a stale connected flag that
would suppress a later VBUS-rise pullup. Use one VBUS producer API for a gadget;
mixing the asynchronous and synchronous writers is outside this profile.

The DWC3 profile is an internal glue software property, default false for
legacy users. It starts the UDC with VBUS absent and latches hardware connect/
stop failures even when reached later through bind, FunctionFS or explicit
pullup. The common connect path propagates gadget-start errors and attempts
its own stop after a partial RUN_STOP failure, preserving the primary error.
A failed cleanup is logged; the latch prevents reuse but cannot guarantee that
hardware stopped. Existing profiles retain retry behavior.

Role-switch unregister now drains active callbacks and rejects queued ones
under the same mutex before driver data can be destroyed. Removal marks the
glue stopping, drains role and supply callbacks, cancels work, revokes UDC
VBUS, removes the core, resets BLKCON and releases dependencies. Forced removal
remains best effort; devres destruction does not retain recovery ownership.

The 109 actual-C UBSan cases pass (30 connection, 14 publication, 51 glue and
14 role lifetime). The suites execute UDC connection/activation, complete gadget
publication/unwind/stop, DWC3 soft connect/disconnect, complete glue probe/work/
remove, and role class callbacks. Kernel/hardware boundaries are modeled.
The glue's deterministic work model covers requeued changes during operations;
the role test uses real pthread contention. This does not qualify electrical
timing, workqueue scheduling under load, supplier-death recovery, DMA, or wire
enumeration.

    python3 tests/usb2-connection-gate.py /path/to/linux
    python3 tests/usb-gadget-publication.py /path/to/linux
    python3 tests/zuma-usb2-glue.py /path/to/linux
    python3 tests/usb-role-lifetime.py /path/to/linux

Independent source review passes the final tree. It also runs 30 cases through
the actual DWC3 pullup wrapper, checks 194 pinned-vendor BLKCON final-field
comparisons and rejects five targeted mutants. The binding meta-schema and
compiled example pass; nine invalid DT variants are rejected. Recursive
schema loading retains one inherited common extcon typing diagnostic.
Checkpatch reports no errors; new-file MAINTAINERS warnings, pinned busy-delay
checks and the surrounding header extern style remain documented.

Native pyrocene compilation passes for all five changed objects with
KCFLAGS=-Werror, persistent /var/cache/ccache and local jobs disabled.
All 95 requested settings survive Kconfig. Both core.o paths are preserved;
every returned object is AArch64 ELF64 ET_REL. The Zuma object is 14,544 bytes,
SHA256 19426ca3374336eedd304878c6e25701223b32f6aa211470bde234efbf408c26.
All 96,098 fetched source entries match the reviewed Git tree. Derivation:
/nix/store/apajf11vn25y8f93nms8w0w31pn611n9-shiba-zuma-usb2-glue-compile-review-7.3-rc7.drv
Full object/config/source identities are in native-result.json.
This qualifies built-in objects only; no MODPOST/link or Image was produced.

Next activation work: real Shiba CCF/genpd, repeater rails and RESETB ownership,
remove the temporary address3e diagnostic before binding the repeater, then
qualify the combined PHY/glue/core path, DMA/IOMMU/security and USB2 peripheral
enumeration with a fresh RAM-trial envelope. RNDIS remains unqualified.

Pinned vendor source: soc/gs 057ab18a9cc0e318538b419eafc565a7fbe1d320,
BLKCON C/SFR artifacts and the stage22 ownership audit.
Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-zuma-usb2-glue-27/.
