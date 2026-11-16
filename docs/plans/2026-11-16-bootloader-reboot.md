# Shiba requested bootloader reboot

The next storage-coexistence prerequisite is proving a recovery destination that
keeps Android off. Stage 95 proved a normal SSH reboot to GrapheneOS; it did not
prove this property. Prepare the first, intact-media requested-reboot control
before attempting a prearmed watchdog test or any GPT change.

## Source boundary

Keep the 44 existing derivations and their source inputs unchanged. Add a
separate source pin and native kernel profile with the qualified USB, watchdog
and read-only UFS path. Exclude all experimental UFS write grants, loop devices,
raw SCSI interfaces, modules and `/dev/mem`. Enable only the standard built-in
`syscon-reboot-mode` selector, not another restart handler. The diagnostic DT
child belongs under the registered secure Zuma PMU and supplies offset `0x0810`
and bootloader value `0xfc`. Request warm reset using `reboot=warm` and a fixed,
no-argument `RESTART2("bootloader")` utility.

Use a minimal RAM init with the existing watchdog, RNDIS and authenticated SSH
components. Do not include GPT workers, receivers, storage grants or an encrypted
root upload. The generic reboot notifier ignores zero modes and write errors;
it provides neither arm-now nor checked clearing. This control must not claim
those capabilities.

## Work and verification

1. Verify the exact saved public bootloader bundle and independently trace its
   selector consumer, PMIC fallback, classifier and clear sites. If bounded
   instruction replay is possible, keep all input register and PMIC state in
   synthetic host RAM and retain explicit limits on hardware conclusions.
2. Add the separate profile and fixed reboot utility. Test argument refusal and
   the exact syscall contract without rebooting the build host. Reject storage
   grants in both requested and normalized configuration. Compare every old
   derivation with the saved baseline.
3. Review the source snapshot. Before realizing the exact new Image, prove
   `CC == HOSTCC`, the cached wrapper and its persistent `/var/cache/ccache`
   configuration. Build on native Pyrocene with local jobs disabled; inspect the
   returned Image, config, symbols and audited objects.
4. Assemble a new Android boot image using a one-use producer. Bind source,
   kernel, config, DT and packed utilities; independently unpack it and validate
   archive membership, boot fields and memory windows. Review the concrete image
   and a bounded host packet before requesting a new hardware approval.

## Hardware acceptance remains separate

No phone operation, selector write, reboot or partition write is authorized by
this plan or a source finding. The first proposed trial is one RAM boot on intact
media and one requested warm reboot, followed by actual Fastboot endpoint
validation and owner-coordinated normal recovery. A negative result is useful.

Only after that control may a separate reviewed interface attempt fixed-value
arm/readback/clear operations and inherited watchdog expiry. Its capture must
cover the full feed deadline, observed reset latency and endpoint dwell. Neither
warm Fastboot arrival nor offline ABL replay establishes watchdog retention,
power-loss behavior, one-shot clearing or permission for a GPT write.
