# Bind physical-root initialization to previously reviewed GPT structures.
class Tasks::ShibaPhysicalRoot < SingletonTask
  DIRECTORY = "/run/shiba-physical-root"
  SOURCE = "/dev/disk/by-partlabel/nixos-root"
  KERNEL_RELEASE = "7.3.0-rc7-shiba-mobile-root1"

  def self.canonical_metadata(primary, backup)
    unless primary.is_a?(String) && backup.is_a?(String) &&
        primary.bytesize == 24576 && backup.bytesize == 20480
      raise ArgumentError.new("Unexpected native GPT snapshot lengths")
    end
    # MRuby strings are bytes. Keep the host Ruby check independent of encoding.
    primary = primary.unpack("C*").pack("C*")
    backup = backup.unpack("C*").pack("C*")
    "shiba-physical-root-layout-v1\0" + primary[0, 512] + primary[4096, 92] +
      primary[8192, 16384] + backup[0, 16384] + backup[16384, 92]
  end

  def initialize()
    @policy = Configuration["shibaPhysicalRoot"]
    @started = false
    @worker = nil
    @verified = false
    add_dependency(:Target, :Environment)
    add_dependency(:Mount, "/run")
    add_dependency(:Mount, "/proc")
    add_dependency(:Mount, "/sys")
    add_dependency(:Task, Tasks::UDev.instance)
    add_dependency(:Devices, "/dev/sda")
    add_dependency(:Task, Tasks::DropbearSSHD.instance)
    add_dependency(:Task, Tasks::ProgressSocket.instance)
  end

  def run()
    raise "Physical root requires PID 1" unless Process.pid == 1
    raise "Physical-root verification was already consumed" if @started
    @started = true
    validate_policy()
    unless File.read("/proc/sys/kernel/osrelease") == @policy["kernelRelease"] + "\n"
      raise "Wrong physical-root kernel release"
    end
    unless File.read("/proc/mounts").split("\n").any? { |line| line.split(" ")[1..2] == ["/run", "tmpfs"] }
      raise "Physical-root capture requires a mounted /run tmpfs"
    end
    require_scalar("/sys/class/block/sda/dev", "8:0\n")
    require_scalar("/sys/class/block/sda/size", "499490816\n")
    require_scalar("/sys/class/block/sda/queue/logical_block_size", "4096\n")
    require_scalar("/sys/class/block/sda/ro", "1\n")
    @run_device = File.stat("/run").dev
    Dir.mkdir(DIRECTORY, 0700)
    Progress.update({label: "Checking the installed encrypted-root layout."})
    File.open("/dev/sda", File::RDONLY | File::NOFOLLOW | File::NONBLOCK) do |source|
      source.close_on_exec = true
      stat = source.stat
      raise "Wrong physical-root block source" unless stat.blockdev? && stat.rdev == 0x800
      capture(source, "primary", 6, 0)
      capture(source, "backup", 5, 62436347)
      primary = read_capture("primary", 24576)
      backup = read_capture("backup", 20480)
      canonical = self.class.canonical_metadata(primary, backup)
      write_private("canonical", canonical)
      File.open(DIRECTORY + "/canonical", File::RDONLY | File::NOFOLLOW) do |input|
        input.close_on_exec = true
        File.open(DIRECTORY + "/hash", File::WRONLY | File::CREAT | File::EXCL | File::NOFOLLOW, 0600) do |output|
          output.close_on_exec = true
          execute("sha256sum", [], input, output)
        end
      end
      File.chmod(0400, DIRECTORY + "/hash")
      unless read_capture("hash", 68) == @policy["layoutDigest"] + "  -\n"
        raise "GPT fingerprint differs from the reviewed root layout"
      end
      activate_grant()
    end
    ["primary", "backup", "canonical", "hash", "grant-request"].each do |name|
      File.delete(DIRECTORY + "/" + name)
    end
    ready = JSON.generate({"protocol" => 1, "layoutDigest" => @policy["layoutDigest"], "source" => SOURCE})
    write_private("ready.json", ready)
    @verified = true
    Progress.update({label: nil})
  end

  def validate_policy()
    unless @policy.is_a?(Hash) && @policy["enabled"] == true &&
        @policy["layoutDigest"].is_a?(String) && @policy["layoutDigest"].match(/\A[0-9a-f]{64}\z/) &&
        @policy["helperSeconds"].is_a?(Integer) && @policy["helperSeconds"] >= 1 && @policy["helperSeconds"] <= 30 &&
        @policy["kernelRelease"] == KERNEL_RELEASE
      raise "Invalid physical-root boot policy"
    end
  end

  def verify_generation(selected)
    raise "Physical-root layout was not verified" unless @verified
    mapper = File.stat("/dev/mapper/mobile-root")
    raise "Physical root is not a block mapping" unless mapper.blockdev?
    devices = Dir.glob("/sys/class/block/dm-*/dm/name").select do |path|
      File.read(path) == "mobile-root\n"
    end
    raise "Physical-root mapping is absent or ambiguous" unless devices.length == 1
    device = devices.first.split("/")[-3]
    unless File.read("/sys/class/block/" + device + "/dm/uuid").match(/\ACRYPT-LUKS2-[0-9a-f]{32}-mobile-root\n\z/)
      raise "Physical root is not a LUKS2 mapping"
    end
    actual = File.stat("/dev/" + device)
    unless actual.blockdev? && actual.rdev == mapper.rdev
      raise "Physical-root mapping device differs"
    end
    slaves = Dir.glob("/sys/class/block/" + device + "/slaves/*")
    unless slaves == ["/sys/class/block/" + device + "/slaves/sda35"]
      raise "Physical-root mapping has the wrong backing device"
    end
    number = File.read("/sys/class/block/sda35/dev").match(/\A(0|[1-9][0-9]*):(0|[1-9][0-9]*)\n\z/)
    unless number && number[1].length <= 4 && number[2].length <= 7 &&
        number[1].to_i > 0 && number[1].to_i <= 4095 && number[2].to_i <= 1048575
      raise "Invalid physical-root partition device number"
    end
    major, minor = number[1].to_i, number[2].to_i
    expected = ((major & 0xfff) << 8) | (minor & 0xff) | ((minor & ~0xff) << 12)
    partition = File.stat("/dev/sda35")
    unless partition.blockdev? && partition.rdev == expected
      raise "Physical-root partition device differs"
    end
    source = File.stat(SOURCE)
    unless source.blockdev? && source.rdev == partition.rdev
      raise "Physical-root source device differs"
    end
    mount = File.lstat("/mnt")
    mounts = File.read("/proc/mounts").split("\n").map { |line| line.split(" ") }.select { |line| line[1] == "/mnt" }
    unless mount.directory? && !mount.symlink? && mount.dev == mapper.rdev &&
        mounts.length == 1 && mounts.first[2] == "ext4" && mounts.first[3].split(",").include?("rw")
      raise "Physical root is not the expected writable ext4 mount"
    end
    generation = selected.path(nil, readlink: true)
    unless generation.is_a?(String) && generation.match(%r{\A/nix/store/[0-9a-z]{32}-nixos-system-[A-Za-z0-9+._-]+\z})
      raise "Invalid physical-root generation path"
    end
    root = File.lstat("/mnt" + generation)
    unless root.directory? && !root.symlink? && root.uid == 0 && root.dev == mapper.rdev && (root.mode & 0222) == 0
      raise "Invalid physical-root generation directory"
    end
    check_generation_file(selected.mounted_path("init", readlink: true), mapper.rdev, true)
    if ::ShibaWatchdog.enabled?
      check_generation_file(selected.mounted_path("shiba-watchdog-handoff.json", readlink: true), mapper.rdev, false)
    end
    true
  end

  def check_generation_file(path, device, executable)
    unless path.is_a?(String) && path.match(%r{\A/mnt/nix/store/[0-9a-z]{32}-[^/]+/[^/]+\z})
      raise "Invalid mounted physical-root artifact path"
    end
    stat = File.lstat(path)
    unless stat.file? && !stat.symlink? && stat.uid == 0 && stat.dev == device &&
        (stat.mode & 0222) == 0 && (!executable || stat.executable?)
      raise "Invalid mounted physical-root artifact"
    end
  end

  def require_scalar(path, expected)
    raise "Unexpected physical-root kernel state" unless File.read(path) == expected
  end

  def write_private(name, data)
    File.open(DIRECTORY + "/" + name, File::WRONLY | File::CREAT | File::EXCL | File::NOFOLLOW, 0400) do |file|
      raise "Incomplete physical-root metadata write" unless file.write(data) == data.bytesize
    end
  end

  def capture(source, name, count, skip)
    source.seek(0)
    path = DIRECTORY + "/" + name
    File.open(path, File::WRONLY | File::CREAT | File::EXCL | File::NOFOLLOW, 0600) do |output|
      output.close_on_exec = true
      # Reopen our inherited descriptor so BusyBox applies O_DIRECT itself.
      execute("dd", ["if=/proc/self/fd/0", "iflag=direct", "bs=4096",
                     "count=#{count}", "skip=#{skip}"], source, output)
    end
    File.chmod(0400, path)
  end

  def read_capture(name, size)
    path = DIRECTORY + "/" + name
    before = File.lstat(path)
    unless before.file? && !before.symlink? && before.uid == 0 && before.dev == @run_device &&
        before.nlink == 1 && before.size == size && (before.mode & 0222) == 0
      raise "Invalid physical-root capture file"
    end
    File.open(path, File::RDONLY | File::NOFOLLOW | File::NONBLOCK) do |file|
      stat = file.stat
      unless stat.dev == before.dev && stat.ino == before.ino && stat.size == size && stat.nlink == 1
        raise "Physical-root capture identity changed"
      end
      data = file.read(size + 1)
      raise "Incomplete physical-root capture" unless data && data.bytesize == size
      data
    end
  end

  def activate_grant()
    require_scalar("/sys/class/block/sda35/ro", "1\n")
    attributes = Dir.glob("/sys/class/block/sda/device/scsi_disk/*/shiba_root_write")
    unless attributes.length == 1 && attributes.first.match(%r{\A/sys/class/block/sda/device/scsi_disk/[0-9]+:[0-9]+:[0-9]+:0/shiba_root_write\z})
      raise "Physical-root grant interface is absent or ambiguous"
    end
    attribute = attributes.first
    require_scalar(attribute, "0\n")
    stat = File.lstat(attribute)
    raise "Wrong physical-root grant node" unless stat.file? && !stat.symlink? && stat.uid == 0
    write_private("grant-request", "1\n")
    File.open(DIRECTORY + "/grant-request", File::RDONLY | File::NOFOLLOW) do |input|
      input.close_on_exec = true
      File.open(attribute, File::WRONLY | File::NOFOLLOW) do |output|
        output.close_on_exec = true
        # The child owns the potentially blocking sysfs write while PID 1 pings.
        execute("cat", [], input, output)
      end
    end
    require_scalar(attribute, "1\n")
    require_scalar("/sys/class/block/sda/ro", "0\n")
    require_scalar("/sys/class/block/sda35/ro", "0\n")
  end

  def progress()
    ::ShibaWatchdog.tick
    Progress.send_state()
    sleep(0.05)
  end

  def wait_worker(deadline)
    loop do
      result = Process.wait(@worker, Process::WNOHANG)
      if result
        raise "Unexpected physical-root helper wait result" unless result == @worker
        @worker = nil
        success = $?.success? == true
        return success && ::ShibaWatchdog.milliseconds < deadline
      end
      return nil if ::ShibaWatchdog.milliseconds >= deadline
      progress()
    end
  end

  def execute(name, arguments, input, output)
    command = System.which(name)
    unless command && command.start_with?("/") && !command.include?(" ") &&
        File.file?(command) && File.stat(command).executable?
      raise "Physical-root helper could not be resolved"
    end
    @worker = Kernel.spawn(command, *arguments, in: input.fileno, out: output.fileno)
    deadline = ::ShibaWatchdog.milliseconds + @policy["helperSeconds"] * 1000
    status = wait_worker(deadline)
    raise "Physical-root helper timed out" if status.nil? || ::ShibaWatchdog.milliseconds >= deadline
    raise "Physical-root helper failed" unless status
  ensure
    if @worker
      result = Process.wait(@worker, Process::WNOHANG)
      if result
        @worker = nil
      else
        Process.kill(9, @worker)
        status = wait_worker(::ShibaWatchdog.milliseconds + 5000)
        raise "Physical-root helper did not retire" if status.nil?
      end
    end
  end
end
