# Real private sparse-file I/O, BusyBox children, descriptor passing and hashing.
# PID 1, block-device metadata, sysfs and the kernel grant effect are modeled.
NATIVE = ENV['SHIBA_NATIVE_FIXTURE'] != nil
unless NATIVE
  require 'json'
  require 'tmpdir'
  require 'fileutils'
end

if NATIVE
  TASK = nil
  MODE = ENV['SHIBA_NATIVE_CASE']
  PRIMARY = BACKUP = nil
  EXPECTED = ENV['SHIBA_NATIVE_DIGEST']
  TOOLS = ENV['SHIBA_NATIVE_TOOLS']
else
  TASK, MODE, PRIMARY, BACKUP, EXPECTED, TOOLS = ARGV
end
$fixture = NATIVE ? ENV['SHIBA_NATIVE_FIXTURE'] : Dir.mktmpdir('shiba-physical-root-', '/dev/shm')
$trace = []
$spawned = []
$grant_children = []
$program_names = {}
$ticks = 0
LEGACY_RELEASE = '7.3.0-rc7-shiba-mobile-root1'
RELEASE = NATIVE ? LEGACY_RELEASE : (ARGV[6] || LEGACY_RELEASE)
RUNNING_RELEASE = NATIVE ? nil : ARGV[7]
GRANT = '/sys/class/block/sda/device/scsi_disk/0:0:0:0/shiba_root_write'

def mapped(path)
  return $fixture + '/disk' if path == '/dev/sda'
  return $fixture + path if path == '/run' || path.start_with?('/run/', '/sys/')
  path
end

begin
  unless NATIVE
    FileUtils.mkdir_p($fixture + '/run')
    attributes = {
      '/sys/class/block/sda/dev' => "8:0\n",
      '/sys/class/block/sda/size' => "499490816\n",
      '/sys/class/block/sda/queue/logical_block_size' => "4096\n",
      '/sys/class/block/sda/ro' => "1\n",
      '/sys/class/block/sda35/ro' => "1\n",
      GRANT => "0\n",
    }
    attributes.each do |path, value|
      FileUtils.mkdir_p(File.dirname(mapped(path)))
      File.write(mapped(path), value)
    end
    File.delete(mapped('/sys/class/block/sda35/ro')) if MODE == 'old-layout'
    File.open($fixture + '/disk', 'wb') do |file|
      file.truncate(62436352 * 4096)
      primary = File.binread(PRIMARY)
      primary.setbyte(8192, primary.getbyte(8192) ^ 1) if MODE == 'changed-copy'
      file.write(primary)
      file.seek(62436347 * 4096)
      file.write(File.binread(BACKUP))
  end
  $device_identity = File.stat($fixture + '/disk')
  if MODE == 'existing-directory'
    FileUtils.mkdir_p(mapped('/run/shiba-physical-root'))
    File.write(mapped('/run/shiba-physical-root/sentinel'), 'preserve')
  end
  if ['hash-timeout', 'hash-failed'].include?(MODE)
    helper = $fixture + '/hash-probe'
    File.write(helper, '#!' + RbConfig.ruby + "\n" + (MODE == 'hash-timeout' ? "sleep 30\n" : "exit 7\n"))
    File.chmod(0555, helper)
  end
  end
  $device_identity = File.stat($fixture + '/disk')

  class << File
    alias_method :real_open, :open
    alias_method :real_read, :read
    alias_method :real_write, :write
    alias_method :real_chmod, :chmod
    def open(path, *args, &block); real_open(mapped(path), *args, &block); end
    def read(path, *args)
      return "tmpfs /run tmpfs rw 0 0\nsysfs /sys sysfs rw 0 0\n" if path == '/proc/mounts'
      return (RUNNING_RELEASE || (MODE == 'wrong-release' ? 'wrong' : RELEASE)) + "\n" if path == '/proc/sys/kernel/osrelease'
      real_read(mapped(path), *args)
    end
    def write(path, *args); real_write(mapped(path), *args); end
    def chmod(mode, path); real_chmod(mode, mapped(path)); end
    [:exist?, :symlink?, :file?, :directory?, :stat, :lstat, :delete, :realpath, :readlink].each do |name|
      alias_method "real_#{name}", name
      define_method(name) { |path| send("real_#{name}", mapped(path)) }
    end
  end
  class File::Stat
    alias_method :real_blockdev?, :blockdev?
    alias_method :real_rdev, :rdev
    alias_method :real_uid, :uid
    def fixture_device?; dev == $device_identity.dev && ino == $device_identity.ino; end
    def blockdev?; fixture_device? ? MODE != 'wrong-device' : real_blockdev?; end
    def rdev; fixture_device? ? 0x800 : real_rdev; end
    def uid; NATIVE ? real_uid : 0; end
  end
  class << Dir
    alias_method :real_mkdir, :mkdir
    alias_method :real_glob, :glob
    def mkdir(path, *args); real_mkdir(mapped(path), *args); end
    def glob(path, *args)
      real_glob(mapped(path), *args).map { |item| item.start_with?($fixture + '/') ? item.delete_prefix($fixture) : item }
    end
  end
  class << Process
    alias_method :real_wait, :wait
    unless NATIVE
      def pid; 1; end
    end
    def wait(*args)
      result = real_wait(*args)
      if result && $grant_children.include?(result) && $?.success?
        File.real_write(mapped('/sys/class/block/sda/ro'), "0\n")
        File.real_write(mapped('/sys/class/block/sda35/ro'), "0\n")
      end
      result
    end
  end
  class << Kernel
    alias_method :real_spawn, :spawn
    def spawn(command, *args)
      name = $program_names.fetch(command)
      if name == 'dd'
        raise 'Source descriptor was not used for direct input' unless args.include?('if=/proc/self/fd/0') && args.include?('iflag=direct')
        raise 'Unexpected metadata read scope' unless args.include?('bs=4096') &&
          ((args.include?('count=6') && args.include?('skip=0')) ||
           (args.include?('count=5') && args.include?('skip=62436347')))
      end
      $trace << name
      pid = real_spawn(command, *args)
      $spawned << pid
      $grant_children << pid if name == 'cat'
      pid
    end
  end
  class SingletonTask
    def add_dependency(*args); end
  end
  module Tasks
    class UDev; def self.instance; self; end; end
    class DropbearSSHD; def self.instance; self; end; end
    class ProgressSocket; def self.instance; self; end; end
  end
  module Configuration
    def self.[](name)
      return { 'enabled' => true, 'layoutDigest' => MODE == 'bad-digest' ? '0' * 64 : EXPECTED,
               'helperSeconds' => MODE == 'hash-timeout' ? 1 : 10, 'kernelRelease' => RELEASE } if name == 'shibaPhysicalRoot'
      nil
    end
  end
  module ShibaWatchdog
    def self.tick; $ticks += 1; end
    def self.milliseconds; (File.read('/proc/uptime').split(' ').first.to_f * 1000).to_i; end
  end
  module Progress
    def self.update(*args); end
    def self.send_state; end
  end
  module System
    def self.which(name)
      raise 'Unexpected helper' unless ['dd', 'sha256sum', 'cat'].include?(name)
      path = name == 'sha256sum' && ['hash-timeout', 'hash-failed'].include?(MODE) ? $fixture + '/hash-probe' : TOOLS + '/' + name
      $program_names[path] = name
      path
    end
  end
  load TASK
  task = Tasks::ShibaPhysicalRoot.new
  expected_failure = MODE != 'valid'
  refused = false
  begin
    task.run
  rescue => error
    raise error unless expected_failure
    expected_messages = {
      'bad-digest' => 'GPT fingerprint differs', 'changed-copy' => 'GPT fingerprint differs',
      'old-layout' => 'GPT fingerprint differs', 'wrong-release' => 'Wrong physical-root kernel release',
      'wrong-policy' => 'Invalid physical-root boot policy',
      'wrong-device' => 'Wrong physical-root block source', 'hash-failed' => 'Physical-root helper failed',
      'hash-timeout' => 'Physical-root helper timed out',
    }
    expected = expected_messages[MODE]
    raise error if expected && !error.to_s.include?(expected)
    refused = true
  end
  raise 'Wrong acceptance result' unless refused == expected_failure
  raise 'Owned worker survived' unless task.instance_variable_get(:@worker).nil?
  $spawned.each do |pid|
    begin
      Process.real_wait(pid, Process::WNOHANG)
      raise 'A child was left live or unreaped'
    rescue Errno::ECHILD
    end
  end
  if expected_failure
    if ['wrong-release', 'wrong-policy'].include?(MODE)
      raise 'Release mismatch ran a disk helper' unless $trace.empty?
    end
    raise 'Unverified layout requested a grant' if $trace.include?('cat') || File.read(GRANT) != "0\n"
    raise 'Unverified layout published success' if File.exist?('/run/shiba-physical-root/ready.json')
    if MODE == 'existing-directory'
      raise 'An unowned directory was modified' unless File.read('/run/shiba-physical-root/sentinel') == 'preserve'
    end
  else
    raise 'Wrong helper order' unless $trace == ['dd', 'dd', 'sha256sum', 'cat']
    raise 'Grant was not requested' unless File.read(GRANT) == "1\n"
    raise 'Disk was not made writable' unless File.read('/sys/class/block/sda/ro') == "0\n"
    ready = JSON.parse(File.read('/run/shiba-physical-root/ready.json'))
    raise 'Wrong readiness binding' unless ready['layoutDigest'] == EXPECTED && ready['protocol'] == 1
    names = Dir.glob('/run/shiba-physical-root/*').map { |path| File.basename(path) }
    raise 'Raw capture files remained after success' unless names == ['ready.json']
    raise 'Watchdog was not serviced during helpers' unless $ticks > 0
  end
  puts JSON.generate(mode: MODE, accepted: true, helpers: $trace, workers_retired: true)
ensure
  FileUtils.remove_entry($fixture) if !NATIVE && $fixture && File.directory?($fixture)
end
