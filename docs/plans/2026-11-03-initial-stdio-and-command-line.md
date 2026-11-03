# Establish early stdio and preserve the Pixel boot command line

Stage84 reached the kernel and read-only UFS, then `/init` exited1. Linux could
not open its initial console. The exact stripped ARM MRuby loader reproduces
exit1 before bytecode when all three standard descriptors are closed; BusyBox
survives that condition. The wrapper mounts devtmpfs but never reopens stdio.

1. Append a Shiba-only shell fragment after Mobile's existing `/dev` setup:
   stdin from `/dev/null`, stdout/stderr to `/dev/kmsg`, before MRuby starts.
   Keep the existing logging mount setup and utility package. Run the actual
   fragment and loader natively, with only device paths redirected into private
   public-fixture files; retain the closed-descriptor failure as a control.
2. Publish the stage2 public SSH identity through `/dev/kmsg`, which is the
   available early UART logging path. Add `printk.devkmsg=on` to the intended
   kernel arguments. No host or LUKS private key is printed.
3. The actual kernel's `boot_command_line` symbol is only2048 bytes. Stage84's
   command line reaches that boundary before any requested Mobile trial,
   generation or console arguments. Increase the ARM64 input buffer to8192 in
   the private kernel fork, preserving firmware arguments. Verify the size in
   the new native ELF; the next phone trial must still prove that firmware
   actually passes the complete requested arguments.

Review and privately integrate the kernel change, update only the downstream
Linux input pin, then review the combined Nix/profile changes before building.
Use the existing exact compiler/persistent-cache/native-builder gates. Inspect
the actual new wrapper/unit/kernel buffer and all root/initrd size constraints,
then construct and freeze a new matched encrypted root and RAM boot image.

Stage84 is closed: GrapheneOS B is independently verified back, no partition
data write/upload/unlock occurred, capture ended at its existing1800s cap.
Its boot approval is consumed. A new hardware trial requires its own reviewed
candidate and owner approval. Development battery minimum is10% per the owner.
