# Selector RAM image

Build the reviewed selector driver into a separate RAM image while preserving
the existing 52 package identities. Reuse the read-only UFS, USB/SSH and
900-second PID 1 watchdog baseline. No Linux source or old input pin changes
are needed. Existing generic reboot-mode images remain separate.

The new DT constructor reuses the strict pinned stock-bundle parser and changes
only the inserted child's compatible. The new kernel export compiles Image and
all 14 audit objects explicitly; the generic mode-writer audit objects stay out
of the linked image. A new init admits only the selector release/trial, starts
networking/SSH and performs no automatic selector operation.

A fixed target helper opens the three sysfs attributes before effects and
allows no arbitrary path/value arguments. It attempts arm once and, after that
write call, one explicit clear even if the arm result or observation is
uncertain. Cached status is captured before fresh value reads, which otherwise
reset the driver's last_error. Cleanup success cannot erase a prior failure.
Signals are blocked across the transaction; SIGKILL, reset and power loss can
still prevent cleanup. The helper never reboots or touches block devices.

Verify actual DT bytes and helper/init behavior first, then source review,
native helper/payload realization and a fresh exact persistent-cache sandbox
gate before Image realization. Independently inspect the final Image, linked
symbols, DTs, newc archive, ELF relocation and Android v2 header. Preserve the
existing packed-image checks without replaying an old producer.

The next hardware packet is one temporary RAM boot for read/arm/readback/clear
on intact media, followed by an explicitly scoped normal return. It does not
test watchdog retention or modify physical UFS, slots or GPT. Its exact image,
command budgets and recovery path must be reviewable before fresh owner
approval. All approvals through stage 98 remain consumed.
