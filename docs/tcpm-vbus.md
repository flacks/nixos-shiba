# TCPM physical VBUS observations

Stage26 fixes the signed `get_vbus()` boundary before BLKCON/DWC3 consumes a
connection signal. Source `78689cf92281dc3dfe7c9b70824372d4b9519ece` changes
TCPM only. It adds no glue driver or board binding. Production kernel pins,
configuration and the hardware-qualified stage22 image stay unchanged.

Both the VBUS event and initialization paths previously converted the
controller's signed return value to `bool`; a TCPCI register-read `-EIO`
therefore became VBUS-on. They now validate the signed sample first. A failed
event read calls neither VBUS-on/off nor VSAFE0V handling and still processes
other event bits. Failed initialization sampling preserves the previous
voltage flags, including `vbus_never_low`, instead of deriving voltage state
from an error.

The supply's new standard `PRESENT` property reports a separate physical
sample: zero/one, or the last negative read errno. `ONLINE` retains its charging
policy meaning. The snapshot starts at `-ENODATA` before supply publication,
is invalidated before controller reset (including failed hardware init), and
is invalidated after the worker is stopped but before hardware teardown.
Ordinary detach does not imply absence: VBUS can remain physically present.

The getter performs no controller I/O and takes no TCPM mutex, allowing a
future role callback to read it while TCPM holds its port lock. Single-copy
reads/writes protect the signed snapshot; changed samples notify the supply.
Notifications are asynchronous and may coalesce. This is the latest validated
sample, not a fresh measurement on demand, ordered edge delivery, or a hardware
interlock. A later successful event/reset sample restores validity.
The in-kernel supply notifier runs before userspace uevent construction;
some returned errnos can abort that uevent. Do not require a userspace event
for every changed sample or error.

Existing policy continues using its last good voltage flags on errors. This
slice does not quarantine the whole TCPM state machine, stop every timer or
add automatic retries. In particular, synthetic FRS sourcing can update policy
state without authorizing the physical `PRESENT` snapshot. Future consumers
must reject unknown/error snapshots and separately require a data-role grant.

The actual-C UBSan harness executes the complete event handler, initialization,
sample helpers, property dispatcher and unregister function. Its 497 cases
cover negative/noncanonical positive samples, previous voltage-flag states,
VSAFE0V variants, repeated errors, recovery, combined/pending events, FRS,
unchanged `ONLINE`, lockless reads and worker-drain teardown ordering. Updated
registration/reset tests execute those actual functions and check pre-init
publication and invalidation before failed hardware init. Framework, transport
and adjacent policy callbacks are modeled; there is no hardware qualification.

```sh
python3 tests/tcpm-vbus.py /path/to/linux
python3 tests/tcpm-init.py /path/to/linux
python3 tests/tcpm-init.py /path/to/linux --no-init
```

Independent review passes the final 497 cases and both init modes, repeats
497 cases through the actual TCPCI `get_vbus()` callback, and rejects ten
targeted mutants. Strict checkpatch passes with no errors, warnings or checks.

Native pyrocene compilation passes with `KCFLAGS=-Werror`, persistent
`/var/cache/ccache` and local jobs disabled. All 93 requested settings survive
normalization. The returned built-in `tcpm.o` is a 109,352-byte AArch64 ELF,
SHA256 `325a2f458fc6425c0c831185133cc92e44aec58eea2e388cd64535f057cbc201`.
The focused derivation is
`/nix/store/y4yg7k45gzvyh0gc1kz8hd1zfxx4ya8b-shiba-tcpm-vbus-compile-review-7.3-rc7.drv`.
This qualifies the object only, without module-link/MODPOST or a new Image.

## BLKCON/DWC3 continuation

The source review narrowed this slice after finding the fabricated VBUS-on
path. The next functional driver still needs one BLKCON owner at
`0x11100000/0x200` and one DWC3 owner at `0x11210000/0x10000`, keeping the existing
eUSB PHY owner separate. Use the synchronous DWC3 core API and coordinate its
runtime-PM setup; keep real clock/domain references held in the initial profile.

The pinned BLKCON SFR defines `force_bvalid`/`force_vbusvalid` as force-high
controls. Clearing them only removes forcing; it is not proven force-low.
Pair physical VBUS/data-role policy with software gadget gating and test the
initial UDC publication ordering. DWC3's generic role switch maps `NONE` to a
default role rather than a strict detached state. Its `skip_core_init_mode`
still initializes the PHY/core, and normal removal unconditionally exits the
configured mode. Avoid duplicate core initialization or double gadget exit.

TCPM acquires its role switch before registering its supply. A glue probe that
requires that supply before publishing the switch would create a probe cycle;
resolve the supplier lifecycle explicitly. USB2 pipe-clock/calibration routing,
consumer PHY cleanup errors, Shiba rails/RESETB, CCF/genpd, and removal of the
temporary address3e diagnostic still gate activation and RNDIS.

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-tcpm-vbus-26/`.
