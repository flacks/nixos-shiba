# Shiba Mobile NixOS

Nix build, board integration and working notes for running Mobile NixOS on a
Google Pixel 8 ("Shiba", Zuma/Tensor G3). The kernel source is in
`jean/linux-shiba`. Topic notes live in `docs/`.

## Where it stands

The development Pixel boots [Linux 7.3.11 from confirmed slot B](docs/handheld.md#installing-the-7311-side-buttons-with-wi-fi)
with automatic KeyMint unlock and Wi-Fi startup. The kernel and embedded
initrd live in `boot_b`. The encrypted root and installed NixOS generation
live on `nixos-root`. The installed kernel keeps system suspend disabled.

- Stage 1 checks the provisioned layout, grants writes to `nixos-root`,
  and offers a Goodix touch keyboard and authenticated USB SSH for LUKS.
- The installed [USB reconnect profile](docs/handheld.md#usb-reconnect)
  arms the port at boot on the tested high-speed host. SSH recovered after
  unplugging at the passphrase keyboard and after switching between a
  direct cable and USB-Cereal. The host must restore its RNDIS address.
- Stage 2 runs systemd with the inherited display, Shoreline backlight,
  USB networking and watchdog handoff.
- The [Wi-Fi client kernel](docs/wlan-driver.md#starting-a-station) joins
  a US network after either a USB boot or a normal boot from B. Use
  private firmware and a [workstation profile](docs/wlan-profile.md). Choose
  local IPv4, internet access or [automatic startup after disk
  unlock](docs/wlan-profile.md#automatic-startup-after-unlock). USB
  remains the management connection. On a provisioned phone,
  [restart the station](docs/wlan-profile.md#restart-the-station-on-the-installed-system)
  with `shiba-wifi run cycle`. An [experimental USB
  kernel](docs/wlan-driver.md#installed-root-radio-results) completed
  ten radio starts and full shutdowns across two boots with the
  encrypted root mounted. Four further USB boots completed
  [28 task freezes](docs/wlan-driver.md#task-freezer-results) with
  Wi-Fi off, then rejoined and passed traffic after every thaw.
  [UFS counters](docs/wlan-driver.md#ufs-observation-results) recorded
  no new host commands during the last 14 holds. On another USB boot
  we [drained and reopened all four disk queues](docs/wlan-driver.md#queue-drain-results)
  seven times. Direct reads and Wi-Fi traffic passed after every thaw.
  A [SCSI quiesce test](docs/wlan-driver.md#scsi-quiesce-results) then
  verified PM-only admission and recovery on all four disks over seven
  more cycles. A [powered UFS test](docs/wlan-driver.md#powered-ufs-callback-results)
  ran the device and host callbacks seven times while the disks were
  quiesced. Wi-Fi rejoined and carried traffic after every thaw.
  The experimental [device management queue test](docs/wlan-driver.md#device-wlun-results)
  hit an allocation fault after Wi-Fi rejoined.
  A [follow-up comparison](docs/wlan-driver.md#packet-drain-comparison)
  found balanced streaming DMA totals on 16 radio shutdowns across
  awake and task-freezer boots.
  [Packet ID checks](docs/wlan-driver.md#packet-id-results) then
  accounted for every saved ID on 19 more shutdowns. Unused receive
  buffers explained the extra DMA maps on all 11 stops with batch counters.
  [Local socket tests](docs/wlan-driver.md#local-socket-results)
  verified 163,840 sends across 14 more freezes with storage powered.
  A subsequent [allocator test](docs/wlan-driver.md#ordinary-allocator-results)
  faulted while SLUB was draining a spare batch of objects during
  Wi-Fi transmit completion. **Both panics remain unresolved.**
  In the [RAM comparison](docs/ram-sleep.md#task-freezer-comparison-results),
  7.3-rc7 and 7.3.11 each passed eight Wi-Fi cycles and seven task
  freezes with the encrypted root closed. Neither reproduced the panic.
  Two [higher traffic runs](docs/ram-sleep.md#spare-batch-results) on
  7.3.11 checked 40,219 full batches before bulk free without detecting
  a changed pointer. The observer stops before the lock is released.
  Keep experimental radio power cycling and freezer tests on a RAM root.
  The [7.3.11 storage tests](docs/wlan-driver.md#linux-7311-storage-performance)
  measured median TCP rates of 632 Mbit/s sent and 905 Mbit/s received
  over seven pairs on three boots. The same image booted over USB
  received 417 Mbit/s. Compare driver changes with the same boot method.
  The installed kernel permits one radio activation per boot.
- Thirteen [RAM test kernels](docs/ram-sleep.md) each completed
  three timed suspend-to-idle cycles. The [PCIe test](docs/ram-sleep.md#wi-fi-pcie-host)
  stopped the Wi-Fi host, put UFS into device sleep with link Hibern8
  and detected the BCM4398 again after a successful storage read.
  The [ninth build](docs/ram-sleep.md#dma-and-masked-msi) also tested
  host DMA mappings and a masked MSI vector before and after sleep.
  The [tenth](docs/ram-sleep.md#dhd-attachment) exercised the Broadcom
  driver and its interrupt handler setup and teardown on both sides
  of sleep. Endpoint bus mastering and radio firmware stayed off.
  The [eleventh](docs/ram-sleep.md#radio-firmware) started firmware,
  verified interrupt delivery and drained DMA on each enumeration.
  The station stayed down during that test. The
  [twelfth](docs/ram-sleep.md#isolated-station-results) joined an
  isolated WPA2 network and exchanged UDP packets before and after
  the three wakes. It shut Wi-Fi down completely before sleep.
  The [thirteenth](docs/ram-sleep.md#repeated-station-shutdown-results)
  completed eight Wi-Fi cycles on each of three boots. The
  [repeat test](docs/ram-sleep.md#endpoint-pme-results) also checked
  that the driver handled pending PCIe power events before unbind.
  The [7.3.11 RAM test](docs/ram-sleep.md#linux-7311-suspend-to-idle-results)
  completed three timer wakes and eight Wi-Fi sessions with the disk
  locked. A [follow-up test](docs/ram-sleep.md#wi-fi-between-wakes-on-linux-7311)
  rejoined after each of nine wakes across three boots. The radio was
  off during sleep. The AP sometimes kept the station listed after
  local shutdown. [Waiting for the firmware to confirm the join](docs/ram-sleep.md#station-departure-results)
  before disconnecting gave 16 prompt departures in two more RAM boots.
  In a [separate RAM test](docs/ram-sleep.md#power-wake-from-suspend-to-idle)
  the physical Power button woke Linux from suspend-to-idle before
  the fallback timer. That test excluded storage, display, Wi-Fi and USB data.
  With [read-only UFS](docs/ram-sleep.md#power-wake-with-read-only-ufs)
  enabled, the storage device and link resumed after both the timer
  and Power wakes. All three direct reads matched.
  The [display test](docs/ram-sleep.md#display-blanking-and-redraw)
  verified panel blanking, brightness restoration and a framebuffer
  redraw after both timer and Power wakes with read-only storage.
  The screen went from blue to dark and showed green after Power woke it.
  The [SPI20 controller](docs/ram-sleep.md#spi20-host-suspend)
  then suspended and resumed twice on timer wakes. The touchscreen
  was excluded from this test.
  The [ACPM test](docs/ram-sleep.md#acpm-communication-across-suspend)
  read the S2MPG14 power controller's chip ID before sleep and after
  each of two timer wakes with the regulator drivers disabled.
  The [Samsung PMIC driver](docs/ram-sleep.md#samsung-pmic-driver)
  returned the same ID at all three checkpoints in a separate run.
  Both [touchscreen supply controls](docs/ram-sleep.md#touchscreen-supply-controls)
  retained their programmed settings through two timer wakes.
  The [regulator driver](docs/ram-sleep.md#touchscreen-regulator-registration)
  then registered both supplies and passed two more wakes with
  PMIC writes blocked and the Goodix driver disabled.
  The [resource test](docs/ram-sleep.md#touchscreen-resource-acquisition)
  claimed the reset line and both regulator handles. Reset read low
  and both supplies stayed disabled across two timer wakes.
  The [reset test](docs/ram-sleep.md#holding-touchscreen-reset-low)
  found that reset started as an input. Linux drove it
  low once and verified that it remained a low output after both wakes.
  With reset held low, [three power cycles](docs/ram-sleep.md#cycling-the-touchscreen-supplies)
  returned both touch supplies to their disabled settings.
  The [powered reset test](docs/ram-sleep.md#releasing-reset-while-powered)
  released and reasserted reset before sleep and after both wakes.
  Reset still read high immediately after assertion and low 2 ms later.
  The [Goodix identity test](docs/ram-sleep.md#reading-the-touchscreen-identity)
  received the same checksummed 28-byte reply before sleep and after
  two timer wakes. The [post-resume tap test](docs/ram-sleep.md#one-tap-after-the-second-wake)
  recorded one finger press and release across 40 valid frames on
  the Pixel. The timer woke Linux before the tap.
  The [Goodix input test](docs/ram-sleep.md#goodix-input-across-suspend)
  kept the Berlin driver bound across two more timer wakes. A tap
  after resume produced six Linux input reports including a press
  and release. The touchscreen powered down on driver removal.
  In the [combined test](docs/ram-sleep.md#power-wake-with-the-goodix-driver)
  Power woke the Pixel after 5.35 seconds. The display lit up and the
  same touchscreen device delivered a fresh press and release.
  In a separate [USB controller test](docs/ram-sleep.md#idle-usb-peripheral),
  DWC3 completed five suspend and resume cycles with no USB function
  attached. With [Gadget Zero](docs/ram-sleep.md#usb-loopback-across-suspend)
  attached, the host saw five new enumerations and verified a 64 KiB
  echo after each. With [RNDIS](docs/ram-sleep.md#usb-networking-across-suspend),
  fresh SSH connections over USB carried 64 KiB in each direction after
  each resume. The same checks passed with the
  [MAX77759 alert](docs/ram-sleep.md#usb-c-alert-across-suspend) armed
  on the connection inherited from the bootloader. The cable stayed
  attached throughout those cycles. In the [replug test](docs/ram-sleep.md#physical-usb-replug-after-resume),
  Linux took over the port on the first unplug after the final wake.
  The same SSH host key authenticated a new connection after replug.
  With [TCPM managing the port](docs/ram-sleep.md#suspend-with-a-managed-usb-c-sink)
  before device suspend, USB SSH returned after both device PM controls
  and all three timer wakes. The cable stayed attached during sleep.
  [Power wake with touch and USB](docs/ram-sleep.md#power-wake-with-touch-and-usb)
  passed on the same RAM boot as a timer wake. The display returned,
  Linux received a tap and release, and USB SSH carried 64 KiB in
  both directions before sleep and after each wake.
  On the installed encrypted root, a [Phosh freezer test](docs/phosh.md#freezing-the-installed-phosh-session)
  passed with Wi-Fi disabled and UFS powered. The locked shell and
  keyboard kept their processes. A separate [SCSI bus rehearsal](docs/phosh.md#scsi-bus-rehearsal)
  exercised suspend and resume on all seven logical units with the
  UFS link active. The [device PM preparation test](docs/phosh.md#device-preparation-on-the-encrypted-root)
  completed every prepared entry on two boots and verified the UFS
  power reference in both phases. In the [synchronous device test](docs/phosh.md#synchronous-device-suspend-and-resume),
  two USB boots each ran 393 suspend and 393 resume callbacks.
  Touch input worked after resume. Two [late suspend tests](docs/phosh.md#late-suspend-and-early-resume)
  restored runtime PM for every entry after fixing direct completion
  across sync-only device links. Two [device IRQ tests](docs/phosh.md#suspending-device-interrupts)
  each suspended and restored 14 interrupt lines. A physical tap
  worked after resume. Two [timer tests](docs/phosh.md#timer-delivery-with-device-interrupts-suspended)
  then delivered a 200 ms timer with the same 14 lines suspended.
  On two more USB boots, the [Linux suspend-to-idle loop](docs/phosh.md#timer-wake-from-the-suspend-to-idle-loop)
  returned in 212 ms and 208 ms on the primary timer. A
  [physical Power press](docs/phosh.md#power-wake-from-the-suspend-to-idle-loop)
  woke that loop before the seven-second fallback. Phosh stayed
  locked and evdev delivered the press and release. The
  [repeat test](docs/phosh.md#three-suspend-to-idle-cycles-on-one-phosh-boot)
  then passed three consecutive timer wakes on each of two USB boots.
  Phosh and wvkbd kept running across each set of three. On two
  further boots, [PCIe enumeration after the third wake](docs/phosh.md#enumerating-wi-fi-pcie-after-the-third-wake)
  found the BCM4398 and shut the link down cleanly. The Wi-Fi
  driver stayed unbound for that test. In the [Wi-Fi startup test](docs/phosh.md#starting-wi-fi-after-three-phosh-wakes)
  two USB boots each completed three timed wakes with the radio off,
  then loaded firmware, joined the saved network and passed traffic
  both ways before and after a reconnect. The [radio restart test](docs/phosh.md#restarting-a-connected-station-around-phosh-idle)
  also joined the network before sleep. On two USB boots the host
  stopped Wi-Fi, ran three timed cycles, restarted Wi-Fi and verified
  traffic after rejoining. A [temporary service on the Pixel](docs/phosh.md#letting-the-pixel-restart-wi-fi-after-phosh-idle)
  then managed shutdown and rejoin itself. It passed both a timer
  control and a physical Power wake followed by two timed wakes.
  The [per-wake Wi-Fi test](docs/phosh.md#rejoining-wi-fi-after-each-phosh-wake)
  restored association and IPv4 after each of six wakes across two
  USB boots. All six connections passed two-way traffic, DNS and HTTPS.
  A [temporary service without an open SSH session](docs/phosh.md#running-three-wi-fi-sleep-cycles-without-ssh)
  then handled another six stops and rejoins on two boots. The Pixel
  checked DNS and HTTPS after every wake. The physical test used
  Volume Up to start and Power to wake the first cycle. With
  [watchdog checks during Wi-Fi startup](docs/phosh.md#watching-the-watchdog-during-wi-fi-startup),
  all nine wakes on three more USB boots restored IPv4 within
  16.4 seconds of the kernel returning control to userspace.
  A [30-wake timer test on one USB boot](docs/phosh.md#thirty-wakes-on-a-single-usb-boot)
  restored Wi-Fi and passed DNS and HTTPS on every wake. Median time
  to IPv4 was 16.58 seconds after the kernel returned to userspace.
  On battery, [three timer wakes with USB unplugged](docs/phosh.md#three-timer-wakes-on-battery)
  restored IPv4 in 16.35–16.46 seconds and passed DNS and HTTPS each time.
  The USB controller and storage stay powered during these Wi-Fi tests,
  which skip driver noirq callbacks. A separate
  [wired test](docs/phosh.md#driver-callbacks-with-interrupts-suspended)
  ran six suspend and eight resume callbacks with Wi-Fi off. The
  touchscreen and USB port controller both worked after resume.
  Two fresh boots also passed a [timed idle wake with these callbacks](docs/phosh.md#timer-wake-with-driver-callbacks).
  The primary timer woke the idle loop in about 208 ms on both boots.
  The [combined Wi-Fi and driver callback test](docs/phosh.md#rejoining-wi-fi-after-driver-noirq-callbacks)
  then completed six timer wakes on two USB boots. The Pixel stopped
  Wi-Fi before each freeze, regained IPv4 in 16.16–16.40 seconds after
  thaw and passed DNS and HTTPS on every wake.
  A [Power wake followed by two timer wakes](docs/phosh.md#power-wake-with-driver-callbacks-and-wi-fi)
  also passed. Wi-Fi regained IPv4 16.35 seconds after the first thaw.
  With [USB unplugged and the callbacks enabled](docs/phosh.md#driver-callbacks-with-usb-unplugged),
  all three timer wakes restored Wi-Fi and passed DNS and HTTPS.
  A [Power wake on battery](docs/phosh.md#power-wake-with-usb-unplugged)
  then returned the locked desktop before the fallback timer fired.
  Wi-Fi regained IPv4 within 16.5 seconds of thaw on that wake and
  both subsequent timer wakes.
  The [fuel-gauge test](docs/phosh.md#current-samples-around-a-ten-second-idle-wait)
  completed three ten-second idle waits. Discharge measured 455–483 mA
  immediately after device resume. Average sleep current remains unknown.
  [Three longer waits](docs/phosh.md#checking-the-watchdog-before-thaw)
  lasted 18.16–19.75 seconds. CL0 still had 36–37 seconds left before
  thaw, and Wi-Fi regained IPv4 within 16.42 seconds of each thaw.
  [Tickless idle](docs/phosh.md#comparing-tickless-and-periodic-idle)
  reduced timer interrupts across nine CPUs from 2,250 to 14.3 per
  second. All six wakes passed. The gauge samples taken after resume
  leave the effect on average idle current unresolved.
  [Power domain readings](docs/phosh.md#power-domain-status-around-the-idle-wait)
  showed all eight sampled domains reporting power at five checkpoints
  on each of three tickless wakes, including the GPU and display.
  [Two GPU rails](docs/phosh.md#power-on-the-gpu-core-and-l2-rails)
  averaged 11.14 mW combined across three device PM cycles. The meter
  includes entry and resume and leaves other GPU supplies unmeasured.
  In a [separate three-cycle test](docs/phosh.md#power-on-the-memory-interface-interconnect-and-little-cpu-rails),
  VDD_INT averaged 120.5 mW, the two little CPU rails 100.0 mW
  combined and the memory interface 40.4 mW. These four rails alone
  exceeded the power budget for 29 mA at the observed battery voltage.
  [Clock samples](docs/phosh.md#memory-and-interconnect-clocks-across-idle)
  showed memory at its lowest listed rate of 421 MHz at all 15
  checkpoints. Three interconnect paths kept the same configuration.
  The fourth had a stable source at just one checkpoint.
  Across three [per-core WFI measurements](docs/phosh.md#per-core-time-in-the-wfi-path),
  the nine CPUs spent 99.990% of their combined time in the
  wait-for-interrupt path. Actual hardware sleep depth remains unknown.
  These trials stop Wi-Fi during sleep and keep storage powered.
  B still disables system suspend.
- With A selected on the development USB image, [`shiba-boot --restart`](docs/handheld.md#button-free-restart-from-nixos)
  runs one unattended restart from the paired workstation. It requests
  fastboot over SSH, boots the verified image and checks that the installed
  NixOS system returns with a new boot ID. Use `shiba-boot --ready` to
  check the live prerequisites without restarting the phone.
- The [side button profile](docs/handheld.md#side-buttons-on-an-awake-pixel)
  adds standard GPIO input for Power and both volume buttons. All
  three delivered press and release events while the Pixel was awake.
- The development USB image registers a [read-only battery gauge](docs/handheld.md#read-only-battery-gauge)
  at boot. Linux reports capacity, temperature, voltage, current and
  a charge counter. The manual profile still tests registration and removal.
- A separate [USB diagnostic](docs/handheld.md#hardware-info-probe) reached
  Trusty KeyMint before LUKS unlock and again in the installed system.
  The [two-boot test](docs/handheld.md#disposable-keymint-round-trip-across-boots)
  encrypted a disposable message with a TEE AES-256-GCM key and recovered
  it before disk unlock. Recovery worked after a clean restart and
  after [powering off in fastboot](docs/handheld.md#recovery-after-power-off)
  and starting the same USB image again. KeyMint rejected an altered tag
  in both tests. In the [RAM volume test](docs/handheld.md#disposable-luks2-volume),
  KeyMint opened a temporary LUKS2 volume. A separate recovery passphrase
  reopened it after a changed tag caused KeyMint to refuse the request.
  The [Mobile NixOS provider](docs/handheld.md#disposable-mobile-nixos-provider-across-boots)
  also passed recovery on the first boot and automatically reopened the
  same disposable volume after a restart. The [enrollment check](docs/handheld.md#physical-root-enrollment-readiness)
  confirmed an unlocked bootloader on the USB test. An opt-in
  [development USB image](docs/handheld.md#development-root-unlock)
  passed automatic KeyMint unlock of the installed root and independent
  passphrase recovery. Other boot images may also be able to request
  key release while the bootloader remains unlocked.
- The read-only RAM profiles remain available for recovery and experiments.

**The development Pixel boots Mobile NixOS from [internal storage](docs/handheld.md#wi-fi-storage-trial).**
A plain `systemctl reboot` on the phone returned to NixOS, unlocked the
encrypted root with KeyMint and rejoined Wi-Fi automatically. No workstation
loader or passphrase was needed. The bootloader is unlocked. Keep a
passphrase recovery image available.

The development Pixel now starts at the [Phosh lock screen](docs/phosh.md#opt-in-installed-session)
with 200% scaling and Instantnoodle's wvkbd. A short Power press
locks and blanks the display. Press Power again or tap the display
to wake it. The [Wi-Fi kernel with side buttons](docs/phosh.md#power-and-volume-buttons-with-wi-fi)
also reports both volume keys. Screen blanking leaves Linux running.
The console profile and its
[temporary preview](docs/phosh.md#temporary-preview) remain available.
The Phosh profile is opt-in for new installations.

GrapheneOS A remains successful with its System Updater paused. The paired
USB loader requires A selected. Read the [slot history](docs/handheld.md#slot-ownership)
before changing boot images or resuming Android updates. An Android update
can overwrite NixOS on B.

NixOS [read the Wi-Fi PCI configuration](docs/wlan-pcie.md#pixel-8-inventory-result)
at `01:00.0`. The Broadcom device `14e4:4444` reports subsystem
`14e4:4398` and three 64-bit memory BARs. Its
[capability list](docs/wlan-pcie.md#pixel-8-endpoint-capability-result) advertises
power management and up to 32 MSI messages with 64-bit addressing.
The [sizing test](docs/wlan-pcie.md#pixel-8-bar-sizing-result) measured
64 KiB, 4 MiB and 1 MiB at Gen1 ×1 and verified restoration of all
six BAR words. The three resources fit in 6 MiB with bridge padding.
[Six controller samples](docs/wlan-pcie.md#pixel-8-memory-window-result)
showed both outbound memory regions disabled from reset through link-up.
With the Wi-Fi chip in reset, the controller accepted the
[6 MiB range](docs/wlan-pcie.md#pixel-8-disabled-region-result).
A second USB boot [enabled and disabled region 1](docs/wlan-pcie.md#pixel-8-region-1-enable-result)
and verified that the original addresses were restored.
The [bridge memory test](docs/wlan-pcie.md#pixel-8-bridge-memory-result)
programmed the same range in the root port and restored it with
address translation off. With the link up, a separate
[BAR assignment test](docs/wlan-pcie.md#pixel-8-bar-assignment-result)
verified all three addresses and restored the original values.
The [combined test](docs/wlan-pcie.md#pixel-8-combined-layout-result)
then read all three BARs with the bridge window and outbound translation
configured together. Memory decoding and bus mastering stayed off.
The [memory decoding test](docs/wlan-pcie.md#pixel-8-memory-decoding-result)
enabled decoding on the Wi-Fi chip and bridge, then restored both
commands. Bus mastering stayed off. The [BAR0 selector test](docs/wlan-pcie.md#pixel-8-bar0-selector-result)
found `0x18001000` after reset, one page above ChipCommon. The
[page switch](docs/wlan-pcie.md#pixel-8-chipcommon-page-result)
selected `0x18000000` and restored the original page with the BARs
unassigned. The first [ChipCommon ID read](docs/wlan-pcie.md#pixel-8-chipcommon-id-result)
returned `0x60034398` through BAR0, confirming BCM4398 revision 3
with an NCI interconnect. Linux brcmfmac lacks NCI core discovery.
Two [enumeration ROM pointer reads](docs/wlan-pcie.md#pixel-8-nci-pointer-result)
returned `0x18007118`, indicating 35 entries in the first table.
The [out-of-band router](docs/wlan-pcie.md#pixel-8-nci-router-result)
reported 11 more, giving an estimated capacity of **46 cores**.
The [first EROM1 entry](docs/wlan-pcie.md#pixel-8-first-erom1-result)
identifies DAP (`0x865`), revision 0, with two interfaces.
The [full EROM1 inventory](docs/wlan-pcie.md#pixel-8-erom1-inventory)
confirmed all 35 entries, including three PHY descriptors.
The [11 router descriptors](docs/wlan-pcie.md#pixel-8-router-inventory)
identify the three D11 Wi-Fi MAC entries, PCIe Gen2, ARM Cortex-A7
and system memory. The [30 router interfaces](docs/wlan-pcie.md#pixel-8-router-interface-result)
describe nine candidate register windows. The three D11 windows
start at `0x18082000`, `0x18084000` and `0x18086000`. The
[36 EROM1 interfaces](docs/wlan-pcie.md#pixel-8-erom1-interface-result)
confirm all nine windows through matching bridge descriptors.
That accounts for all **66 advertised interfaces**. Two
[PCI header reads](docs/wlan-pcie.md#pixel-8-rom-and-interrupt-result)
found the expansion ROM disabled at base zero and interrupt pin
INTA with line zero. All [eight extended capabilities](docs/wlan-pcie.md#pixel-8-extended-list-result)
matched across two passes. They include Latency Tolerance Reporting,
Resizable BAR and L1 PM Substates. The [disabled ROM sizing test](docs/wlan-pcie.md#pixel-8-rom-sizing-result)
returned zero and verified the original header twice. Linux would
assign no ROM resource from this response.

The [PCIe control test](docs/wlan-pcie.md#pixel-8-pcie-control-result)
verified byte, 16-bit and 32-bit configuration reads at the Wi-Fi
endpoint. It reported a 128-byte payload setting and a 64-byte read
completion boundary matching the root port. L1 and latency reporting
were supported and disabled. The [PCI bus read test](docs/wlan-pcie.md#pixel-8-pci-bus-read-result)
repeated all 59 endpoint reads through Linux PCI operations and
checked the root port with 25 more reads. Both ends use 128-byte
payloads. The [extended test](docs/wlan-pcie.md#pixel-8-root-port-class-result)
verified the normal PCI bridge class through a private read callback.
The hardware still reports class zero. An offline
[PCI probe model](docs/wlan-pcie.md#pci-probe-model) traced 24
sizing writes and four control writes with native latency reporting
enabled. With it disabled, only the error forwarding bit stayed
changed. The [Bridge Control test](docs/wlan-pcie.md#pixel-8-bridge-error-forwarding-result)
set and restored that bit with the Wi-Fi chip held in reset.
On the live Gen1 ×1 link the [RCB test](docs/wlan-pcie.md#pixel-8-endpoint-rcb-result)
wrote the existing 16-bit Link Control value once. The endpoint
header, controls and link status remained unchanged.
The [power management reads](docs/wlan-pcie.md#pixel-8-pmcsr-result)
found both devices in D0 with wake events enabled only on the
Wi-Fi chip. The [PME test](docs/wlan-pcie.md#pixel-8-endpoint-pme-result)
disabled and restored wake events on the live link. The chip
reported `4108 → 4008 → 4108`. No event was pending in the
samples. The [interrupt checks](docs/wlan-pcie.md#pixel-8-interrupt-capability-result)
found MSI disabled on both ends and no MSI-X.
The [Linux PCI core](docs/wlan-pcie.md#pixel-8-pci-core-discovery-result)
confirmed both devices on the live link and found the expected
power management, MSI and PCIe capabilities. Its 46 reads ran
on private buses with configuration writes blocked. The
[size check](docs/wlan-pcie.md#pixel-8-configuration-size-result)
reported 4 KiB for each device after reading the first extended
header on each side. The [root port](docs/wlan-pcie.md#pixel-8-retry-control-result)
advertises retry visibility. With Wi-Fi held in reset, the Pixel
[enabled and restored it](docs/wlan-pcie.md#pixel-8-retry-visibility-result)
using two 16-bit writes. The root Command word stayed zero.
Separate INTx tests on the [root port](docs/wlan-pcie.md#pixel-8-root-intx-result)
and [Wi-Fi chip](docs/wlan-pcie.md#pixel-8-endpoint-intx-result)
toggled Command bit 10 and restored it with Status unchanged.
The Pixel also [set and restored both common-clock bits](docs/wlan-pcie.md#pixel-8-common-clock-result)
with the Gen1 ×1 link in L0. A separate [retrain request](docs/wlan-pcie.md#pixel-8-retraining-result)
brought the link up at Gen3 ×1. Both ends
[advertised L1.1 and L1.2](docs/wlan-pcie.md#pixel-8-l1-substate-result)
with all enables clear on the initial Gen1 link. Replaying those
values in Linux [requested five timing writes](docs/wlan-pcie.md#replay-of-the-pixel-timings)
even with LTR disabled. With ASPM disabled for one USB boot,
Linux [searched both extended capability lists](docs/wlan-pcie.md#pixel-8-pci-extended-discovery-result)
in 32 header reads with no PCI configuration writes.
The BCM4398 [advertised only Virtual Channel 0](docs/wlan-pcie.md#pixel-8-virtual-channel-result).
Replaying the two measured capability words in Linux
[requested eight bytes of VC state](docs/wlan-pcie.md#virtual-channel-sizing-during-registration).
The host model also covers [readiness and ARI forwarding](docs/wlan-pcie.md#immediate-readiness-and-ari-forwarding),
[wake acknowledgement](docs/wlan-pcie.md#power-management-during-device-registration)
and [MSI initialization](docs/wlan-pcie.md#interrupt-controls-during-device-registration).
These steps still need verification on the Pixel.
The [root port sizing test](docs/wlan-pcie.md#pixel-8-root-port-sizing-result)
found a 1 MiB BAR and a 64 KiB ROM range with Wi-Fi held in reset.
The [combined root test](docs/wlan-pcie.md#pixel-8-root-setup-result)
reproduced Linux's first 14 configuration writes in order, verified
all five masks and restored the original values. It checked the
15th request by reading power status to avoid clearing a wake event.
The Pixel's PCI core [registered and removed the root port](docs/wlan-pcie.md#pixel-8-root-scan-result)
using a snapshot of the controller. All 16 configuration writes
stayed in RAM, including a second wake acknowledgement at removal.
A [paired snapshot scan](docs/wlan-pcie.md#pixel-8-bcm4398-scan-result)
registered the BCM4398 on bus 1 and verified all three BAR sizes.
The [live scan](docs/wlan-pcie.md#pixel-8-live-scan-result) repeated
registration with 227 reads from the powered link. Linux removed
the endpoint before the bridge. All 35 PCI writes stayed in RAM.
Linux [reserved and released all three BARs](docs/wlan-pcie.md#pixel-8-pci-resource-claim-result)
under a 6 MiB bridge window. The BCM4398 [read back the same
addresses](docs/wlan-pcie.md#pixel-8-bar-match-result) while Linux
owned them. The driver restored the BARs before releasing the ranges.
The [bridge and outbound region](docs/wlan-pcie.md#pixel-8-owned-bridge-window-result)
also matched the 6 MiB reservation. Both memory decoders stayed off.
A subsequent USB boot [enabled and cleared both memory decoders](docs/wlan-pcie.md#pixel-8-owned-memory-decoding-result)
under the same reservations. It left bus mastering off and the BARs unmapped.
The [ChipCommon test](docs/wlan-pcie.md#pixel-8-chipcommon-result-under-linux-resource-ownership)
then read the expected BCM4398 ID through a temporary BAR0 mapping.
The [live configuration test](docs/wlan-pcie.md#pixel-8-live-configuration-result)
forwarded 32 PCI writes and verified both configuration images after
cleanup. The [driver link check](docs/wlan-driver.md) builds Broadcom
DHD separately from the boot profiles. The [host tool](docs/wlan-firmware.md)
prepares firmware and calibration privately. You can [save a test
network](docs/wlan-profile.md) on the workstation for later boots.
The [retained host](docs/wlan-host.md) kept the endpoint online for 33
chip ID reads. The client profile then delivered MSI interrupts and
transferred data in both directions over Wi-Fi. See the
[station results](docs/wlan-driver.md#station-results-on-the-pixel-8)
for reconnect and shutdown coverage.

The [Wi-Fi bring-up notes](docs/wlan-pcie.md) cover the BCM4398
reference, PCIe channel 1 resources, PHY isolation, HSI2 clocks and
local reset controls. Three [PHY power controls](docs/wlan-pcie.md#channel-1-phy-power-controls)
matched the stock values for clearing power-down. Two USB boots
[measured both PLLs](docs/wlan-pcie.md#internal-lock-during-external-pll-startup)
with the oscillator selected and the endpoint in reset. The external
PLL locked and returned to its original state. Internal status stayed
zero throughout the samples. In [six stock clock cycles](docs/wlan-pcie.md#clock-selection-and-shutdown)
the PHY locked after source selection and kept the external source
selected at shutdown. A later NixOS probe found the original oscillator
selected again. NixOS restored the [level clock](docs/wlan-pcie.md#level-clock-with-the-phy-on-the-oscillator)
on two boots. Two more [tested both clocks together](docs/wlan-pcie.md#level-clock-and-external-pll-under-reset).
The external PLL stayed locked across the level switch. All 16 internal
status samples were zero with the oscillator still selected.
The [PHY input gate](docs/wlan-pcie.md#phy-input-gate-across-the-clock-cycle)
read `0x04` at all four checkpoints on two further boots.
In [five stock cycles](docs/wlan-pcie.md#stock-input-gate-readback),
writing `3` gave `0x07` and writing `0` restored `0x04`.
NixOS reproduced that [gate cycle on three boots](docs/wlan-pcie.md#gate-and-source-tests-under-reset)
and switched to the external PLL and back on two of them.
Internal lock stayed clear in all four samples with that source selected.
On two further boots the [controller type and pending-request setting](docs/wlan-pcie.md#inherited-controller-setup)
read `4` and `0` in all 66 reports. The stock driver sets the latter
to `1` between reset assertion and PHY programming.
Three [stock reset cycles](docs/wlan-pcie.md#stock-reset-and-shutdown-results)
matched all 83 calibration offsets in order. Shutdown pulsed the
controller power reset before the PHY power-down writes.
NixOS issued the [controller reset sequence](docs/wlan-pcie.md#controller-power-reset-under-perst)
on two USB boots with the radio off. Both read back `0x0f` after
release. All five controller settings and 27 clock settings matched
their starting values on all 16 follow-up checks.
The [shutdown diagnostic](docs/wlan-pcie.md#nixos-shutdown-results)
then found a second PMU state. After the ten PHY power-down writes,
PMU `0x3ec8` read `0xc1` twice, outside the active-state check for
`0x01`. The driver restored isolation but could not verify full
shutdown. The [stock driver](docs/wlan-pcie.md#stock-pmu-results)
read and wrote the external PLL gate at `0xc1` during probe and at
`0x4c1` on four later shutdowns. A [single NixOS read](docs/wlan-pcie.md#external-pll-gate-after-power-down)
at `0xc1` returned `0x10141`, with the request still set. A further
[shutdown test](docs/wlan-pcie.md#external-pll-request-clear) cleared
bit 0 and read back `0x10140`. [Two samples after the clear](docs/wlan-pcie.md#clock-readback-after-the-clear)
showed zero lock status and the level clock still at `0x14`.
The [level restore test](docs/wlan-pcie.md#level-restoration-after-power-down)
returned it to zero and verified all four clock words twice.
The [shutdown repeat](docs/wlan-pcie.md#clock-and-isolation-recovery)
passed with eight matching controller and clock checks. The driver
skipped the analog reads at `0xc1`. A temporary NixOS kernel then
[calibrated the PCIe PHY](docs/wlan-pcie.md#nixos-calibration-result)
under reset on the Pixel 8. Internal PLL lock, clock recovery and
offset calibration passed. The driver restored the pending control,
clocks and isolation while the Wi-Fi chip stayed disabled.
On a [second calibration boot](docs/wlan-pcie.md#settings-on-the-pixel-8),
UDBG `0xc710` stayed at `0x0c00` and ELBI `0x1078` stayed at zero
through controller reset and calibration. [Two more boots](docs/wlan-pcie.md#register-restoration-on-the-pixel-8)
verified that NixOS can change and restore each setting independently
while the endpoint stays in reset. [Eight reads of UDBG `0xc800`](docs/wlan-pcie.md#power-gating-on-the-pixel-8)
matched the stock target `0x421` with PMU bit 10 clear.
Two [local PCIe configuration reads](docs/wlan-pcie.md#root-port-capability-pointer)
returned the root port capability pointer `0x40` with the external
PLL gated and the radio disabled. [Six Gen3 register reads](docs/wlan-pcie.md#pixel-8-gen3-calibration-result)
returned `0x2001` before calibration, after lock and after switching
back to TCXO. The [Gen3 cycle](docs/wlan-pcie.md#pixel-8-gen3-cycle-result)
then verified `0x2001 → 0x12000 → 0x2001` with the radio held in
reset. Both changed bits read back correctly with PMU bit 10 clear.
The [combined test](docs/wlan-pcie.md#ordered-settings-on-the-pixel-8)
kept L2 gating set across PHY input closure, verified L1 exit and
Gen3 alongside it, then restored all three in reverse order.
The [stock power trace](docs/wlan-pcie.md#pixel-8-endpoint-timing)
captured 16 link starts. Both power-ups gave the chip over 200 ms
before the first controller clock request.
On NixOS, a [Wi-Fi enable pulse](docs/wlan-pcie.md#pixel-8-enable-result)
with PERST held low and the PHY isolated brought CLKREQ low in
10 consecutive samples. It returned high when enable went low.
The [CLKREQ test](docs/wlan-pcie.md#pixel-8-clkreq-result) then
selected PCIe function 2 with Wi-Fi enabled, checked all five pin
settings under reset and restored them before power-off.
With the same pins selected, the [powered clock test](docs/wlan-pcie.md#pixel-8-powered-source-result)
locked the external PLL, selected it and returned to the oscillator.
The observed clock values matched the run with the chip disabled.
On two more USB boots, the Pixel completed [controller reset and
PHY calibration](docs/wlan-pcie.md#pixel-8-powered-reset-and-calibration-results)
with Wi-Fi enabled. PERST stayed low throughout both tests.
The [powered settings test](docs/wlan-pcie.md#pixel-8-powered-settings-result)
then applied L2 gating, L1 exit and Gen3 together and restored
all three in reverse order.
A [one-shot USB test](docs/wlan-pcie.md#pixel-8-retention-result)
set channel 1 PMU bit 10 under reset. The bit remained set after
radio shutdown and was clear on return to the regular USB image.
With the radio powered, [paired UDBG reads](docs/wlan-pcie.md#udbg-across-the-bit-10-request)
returned the stock value `0x421` both before and after setting bit 10.
A [separate USB test](docs/wlan-pcie.md#pixel-8-reset-release-result)
released PERST once and verified reset again before restoring Gen3.
On a second boot, [paired reads of five PCIe controller registers](docs/wlan-pcie.md#pixel-8-controller-samples-across-reset)
showed that releasing reset left all five unchanged. Each still
differed from the stock driver's next setting. Link training
stayed disabled throughout both tests.
The [L1 exit mode test](docs/wlan-pcie.md#pixel-8-l1-mode-restoration)
requested `0x11` and read back `0x01` on both sides of reset.
The driver restored zero and verified the idle clocks on the
same boot. The effect of bit 4 remains unknown.
The [manual link-down reset test](docs/wlan-pcie.md#pixel-8-link-down-reset-result)
selected `0x2` at `0x03a0`, confirmed it under reset and restored
zero before clearing L1 mode.
The [transfer pending test](docs/wlan-pcie.md#pixel-8-transfer-pending-result)
showed that the request at `0x0074` survives endpoint reset.
Clearing it left the selector and L1 mode unchanged.
The [Q-channel test](docs/wlan-pcie.md#pixel-8-q-channel-result)
cleared the clock gating fields at `0x03a8` and restored `0x577`
under reset while transfer pending stayed set.
The [master NAK test](docs/wlan-pcie.md#pixel-8-master-nak-result)
set `0x0474` to `1`, confirmed it under reset and restored all
five setup words in reverse order. During the [powered link state
test](docs/wlan-pcie.md#pixel-8-link-state-result), the controller
reported D0 and Detect.Quiet at all 13 checkpoints with training
disabled. With Wi-Fi off, the
[root port](docs/wlan-pcie.md#pixel-8-root-port-result) already
advertised Gen3 ×1 and targeted Gen3. [Reset and calibration](docs/wlan-pcie.md#pixel-8-calibrated-root-port-result)
left the single-lane controls and all nine earlier words unchanged.
The [timing test](docs/wlan-pcie.md#pixel-8-timing-result) applied
the stock auxiliary clock and L1 timing settings with DBI write
override off, then verified both original values under reset.
The [bridge comparison](docs/wlan-pcie.md#pixel-8-bridge-result)
found bus mastering, I/O and memory decoding disabled before and
after calibration. All three sampled outbound controls were zero.
L1 exit latency and completion timeout remain at their initial values.
The [Wi-Fi PCIe link](docs/wlan-pcie.md#pixel-8-training-result)
reached L0 on three USB boots. The third run verified shutdown and
restored the controller settings and clocks before reboot. The
retained PMU request still needs a restart to clear. The regular
development image keeps isolation read-only.

## How it fits together

Everything is composed in layers over a few shared sources:

- `flake.nix` pins each kernel tree by revision. The handheld build applies
  `patches/shiba-handheld.patch` to `linux-shiba-display`.
- `packages.nix` derives each kernel from a qualified base config plus a small
  fragment (`pkgs/kernel-*/config`), and Kconfig normalizes the result. Role
  guards (`verify-profile.py`) reject a config that weakens its profile.
- Mobile NixOS sources are patched in `patches/` and evaluated by
  `nix/evaluate-shiba.nix`, which selects the RAM-root or physical-root profile
  and the kernel for that role.
- `devices/google-shiba/` is the board definition; `modules/` and `profiles/`
  add policy on top; `tools/` holds the host-side image and audit helpers.
- `tests/` exercises the real C and Ruby against modeled kernel boundaries;
  hardware qualification stays separate.

## Common commands

Evaluate, then build on the aarch64 builders with ccache:

```sh
nix eval --raw .#packages.aarch64-linux.kernel-root-mobile.drvPath
nix build --max-jobs 0 --builders '@/etc/nix/machines' \
  .#packages.aarch64-linux.kernel-root-mobile
```

Run the host checks from the root of this repository. Set `linux_shiba` to
your local `linux-shiba` checkout on `master`.

```sh
linux_shiba=../linux/pixel8-shiba/linux
python3 -B tests/display-probe-kernel-config.py
python3 -B tests/hsi2c11-topology.py "$linux_shiba"
python3 -B tests/spi20-topology.py "$linux_shiba"
```

Stock boot audit and image reproduction are in
[docs/stock-boot-audit.md](docs/stock-boot-audit.md); the physical-root
procedure is in [docs/physical-root.md](docs/physical-root.md).

## Documentation

- [Handheld build, unlock and boot milestones](docs/handheld.md)
- [Driver bring-up notes](docs/bringup.md)
- [Physical encrypted root](docs/physical-root.md)
- [HSI2C11 / I2C path](docs/hsi2c11.md)
- [Full history of probes and stages](docs/history.md)

Raw captures, firmware and per-trial device records stay outside Git under
`~/Sources/linux/pixel8-shiba/`.

## Source and licensing

The canonical repositories are [nixos-shiba](https://git.4ray.co/jean/nixos-shiba)
and [linux-shiba](https://git.4ray.co/jean/linux-shiba). Both use the
`master` branch.

| Source | GitHub | Tangled |
| --- | --- | --- |
| Mobile NixOS integration | [flacks/nixos-shiba](https://github.com/flacks/nixos-shiba) | [4ray.co/nixos-shiba](https://tangled.org/4ray.co/nixos-shiba) |
| Linux kernel | [flacks/linux-shiba](https://github.com/flacks/linux-shiba) | [4ray.co/linux-shiba](https://tangled.org/4ray.co/linux-shiba) |

Original work in this repository is licensed under the
[GNU General Public License version 2 only](LICENSE) (`GPL-2.0-only`)
unless a file or section specifies different terms. Existing SPDX
identifiers and copyright notices apply to the material they cover.
Third-party code, including code reproduced in patches, retains its
original terms. See the [MIT license](LICENSES/MIT.txt) and the
[Linux syscall exception](LICENSES/Linux-syscall-note.txt) where indicated.

The Linux repository carries its own license notices. Obtain any
required device firmware separately and keep it out of Git.
