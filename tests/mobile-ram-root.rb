# Actual Mobile scheduler/LUKS dependency, real private host file I/O and child
# helpers. Upload, root ownership, PID1 and cryptsetup are modeled explicitly.
require 'singleton'
require 'json'
require 'tmpdir'
require 'digest'

SOURCE = ARGV.fetch(0)
MODE = ARGV[1] || 'valid'
GENERATION = '/nix/store/' + ('1' * 32) + '-nixos-system-shiba'
$fixture = Dir.mktmpdir('shiba-ram-root-', ENV.fetch('SHIBA_TEST_TMPDIR', '/dev/shm'))
$now_ms = 0
$ticks = 0
$trace = []
$payload = 'x' * 4096
$uploaded = false
$spawned = []
$helper_clock = nil
def mapped(path)
  return $fixture + '/run' + path.delete_prefix('/run') if path == '/run' || path.start_with?('/run/')
  return $fixture + '/mnt' + path.delete_prefix('/mnt') if path == '/mnt' || path.start_with?('/mnt/')
  path
end
class << File
  alias_method :real_open, :open
  alias_method :real_read, :read
  def open(path, *args, &block); real_open(mapped(path), *args, &block); end
  def read(path, *args)
    if path == '/proc/sys/kernel/random/boot_id'
      raise Errno::ENOENT, path  # The exact minimal target kernel has SYSCTL=n.
    end
    return "tmpfs /run tmpfs rw 0 0\n" if path == '/proc/mounts'
    real_read(mapped(path), *args)
  end
  [:exist?, :symlink?, :file?, :directory?, :stat, :lstat, :delete, :realpath, :readlink].each do |name|
    alias_method "real_#{name}", name
    define_method(name) { |path| send("real_#{name}", mapped(path)) }
  end
  alias_method :real_chmod, :chmod
  def chmod(mode, path); real_chmod(mode, mapped(path)); end
  alias_method :real_symlink, :symlink
  def symlink(target, path); real_symlink(target, mapped(path)); end
end
class File::Stat
  def uid; MODE == 'foreign-owner' ? 1 : 0; end  # Modeled ownership boundary.
end
class << Dir
  alias_method :real_mkdir, :mkdir
  alias_method :real_glob, :glob
  def mkdir(path, *args); real_mkdir(mapped(path), *args); end
  def glob(path, *args); real_glob(mapped(path), *args); end
end
Dir.mkdir('/run', 0700)
class << Process
  def pid; 1; end  # Real child spawn/wait/signal operations remain intact.
end
module Configuration
  def self.[](name)
    {
      'luksPasswordInput' => 'ssh',
      'ramRoot' => { 'enabled' => true, 'maximumBytes' => 3 * 1024**3,
                     'deliverySeconds' => MODE == 'late-receipt' ? 1 : 900,
                     'hashSeconds' => MODE == 'hash-timeout' ? 1 : 120 },
    }[name]
  end
end
class ProbeLogger
  def debug(*args); end
  def info(*args); end
  def warn(*args); end
end
$logger = ProbeLogger.new
module ShibaWatchdog
  def self.enabled?; true; end
  def self.tick; $ticks += 1; end
  def self.milliseconds
    $now_ms + ($helper_clock ? ((Process.clock_gettime(Process::CLOCK_MONOTONIC) - $helper_clock) * 1000).to_i : 0)
  end
end
module Hal
  module Recovery
    def self.wants_recovery?; false; end
  end
end
module Progress
  def self.update(*args); end
  def self.send_state; end
end
module System
  def self.which(name)
    return $fixture + '/sha256sum' if name == 'sha256sum' && ['hash-failed', 'hash-timeout'].include?(MODE)
    File.join(File.dirname(File.real_realpath('/run/current-system/sw/bin/' + name)), name)
  end
  def self.failure(*args); raise 'Scheduler unexpectedly failed'; end
end
module Kernel
  alias_method :real_sleep, :sleep
  def sleep(seconds)
    $now_ms += 1000 unless $helper_clock
    if MODE != 'delivery-timeout' && !$uploaded && $now_ms >= (MODE == 'late-receipt' ? 1000 : 70_000) && File.exist?('/run/shiba-ram-root/ready.json')
      ready = JSON.parse(File.read('/run/shiba-ram-root/ready.json'))
      raise 'Wrong attempt readiness' unless ready['attemptId'].match?(/\A[0-9a-f]{64}\z/)
      File.open('/run/shiba-ram-root/payload.luks', File::CREAT | File::EXCL | File::WRONLY, 0400) { |f| f.write($payload) }
      receipt = { 'protocol' => 1, 'attemptId' => ready['attemptId'], 'bytes' => $payload.bytesize,
                  'sha256' => Digest::SHA256.hexdigest($payload), 'generation' => GENERATION }
      receipt['attemptId'] = '0' * 64 if MODE == 'wrong-attempt'
      receipt['sha256'] = '0' * 64 if MODE == 'bad-hash'
      receipt['bytes'] = 3 * 1024**3 + 4096 if MODE == 'oversize'
      File.chmod(0600, '/run/shiba-ram-root/payload.luks') if MODE == 'writable'
      if MODE == 'symlink'
        File.delete('/run/shiba-ram-root/payload.luks')
        File.symlink('/run/shiba-ram-root/other.luks', '/run/shiba-ram-root/payload.luks')
      end
      if MODE == 'payload-fifo'
        File.delete('/run/shiba-ram-root/payload.luks')
        binary = File.join(File.dirname(File.real_realpath('/run/current-system/sw/bin/mkfifo')), 'mkfifo')
        raise 'Fixture FIFO creation failed' unless Kernel.system(binary, mapped('/run/shiba-ram-root/payload.luks'))
        File.chmod(0400, '/run/shiba-ram-root/payload.luks')
      end
      if MODE == 'existing-target'
        File.open('/run/shiba-ram-root/root.luks', File::CREAT | File::EXCL | File::WRONLY, 0400) { |f| f.write('sentinel') }
      end
      text = MODE == 'large-receipt' ? 'x' * 4096 : JSON.generate(receipt)
      if MODE == 'receipt-fifo'
        binary = File.join(File.dirname(File.real_realpath('/run/current-system/sw/bin/mkfifo')), 'mkfifo')
        raise 'Fixture FIFO creation failed' unless Kernel.system(binary, mapped('/run/shiba-ram-root/complete.json'))
        File.chmod(0400, '/run/shiba-ram-root/complete.json')
      else
        File.open('/run/shiba-ram-root/complete.json', File::CREAT | File::EXCL | File::WRONLY, 0400) { |f| f.write(text) }
      end
      $uploaded = true
      $trace << :upload
    end
    real_sleep(0.001)
  end
end
class << Kernel
  alias_method :real_spawn, :spawn
  def spawn(command, *args, **options)
    $helper_clock ||= Process.clock_gettime(Process::CLOCK_MONOTONIC)
    pid = real_spawn(command, *args.map { |arg| arg.is_a?(String) ? mapped(arg) : arg }, **options)
    $spawned << pid
    pid
  end
end

begin
  load File.join(SOURCE, 'boot/init/lib/dependencies.rb')
  load File.join(SOURCE, 'boot/init/lib/task.rb')
  load File.join(SOURCE, 'boot/init/tasks/target.rb')
  module Dependencies
    class Mount < BaseDependency
      def initialize(*args); end
      def fulfilled?; true; end
      def depends_on?(*args); false; end
    end
  end
  module Tasks
    class UDev < SingletonTask
      def run; end
    end
    class DropbearSSHD < SingletonTask
      def run; $trace << :ssh; end
    end
    class ProgressSocket < SingletonTask
      def run; end
    end
  end
  load File.join(SOURCE, 'boot/init/tasks/luks.rb')
  task_path = File.join(SOURCE, 'modules/stage-1/tasks/ram-root-task.rb')
  if File.exist?(task_path)
    load task_path
  else
    class Tasks::RamRootDelivery < SingletonTask
      def run; raise 'RAM delivery is absent'; end
    end
  end
  [:Environment, :Networking].each { |name| Targets[name].instance_variable_set(:@ran, true) }
  delivery = Tasks::RamRootDelivery.instance
  luks = Tasks::Luks.new('/run/shiba-ram-root/root.luks', 'mobile-root', {})
  gate = luks.dependencies.find { |dep| dep.is_a?(Dependencies::Task) && dep.instance_variable_get(:@instance).equal?(delivery) }
  raise 'LUKS can run without delivery completion' unless gate && !gate.fulfilled?
  class Tasks::Luks
    def run
      raise 'LUKS started before verified publication' unless Tasks::RamRootDelivery.instance.ran &&
        File.read('/run/shiba-ram-root/root.luks') == $payload
      $trace << :unlock
    end
  end
  if ['hash-failed', 'hash-timeout'].include?(MODE)
    File.open($fixture + '/sha256sum', File::CREAT | File::EXCL | File::WRONLY, 0555) do |f|
      f.write("#!/nix/store/x5y7r23d2j2g0rq7dqfvka9zqc3qfhz8-ruby-3.3.10/bin/ruby\n" +
        (MODE == 'hash-failed' ? "exit 7\n" : "sleep 30\n"))
    end
  end
  refusals = { 'late-receipt' => 'RAM root delivery timed out', 'wrong-attempt' => 'Invalid RAM root completion receipt',
    'bad-hash' => 'RAM root ciphertext hash mismatch', 'oversize' => 'Invalid RAM root completion receipt',
    'writable' => 'Invalid RAM root file identity', 'foreign-owner' => 'Invalid RAM root file identity',
    'existing-target' => 'RAM root target already exists', 'large-receipt' => 'RAM root receipt exceeds limit',
    'delivery-timeout' => 'RAM root delivery timed out', 'hash-failed' => 'RAM root helper failed',
    'hash-timeout' => 'RAM root helper timed out', 'symlink' => 'Invalid RAM root file identity',
    'receipt-fifo' => 'Invalid RAM root file identity', 'payload-fifo' => 'Invalid RAM root file identity' }
  begin
    Tasks.go
  rescue => error
    raise error unless refusals[MODE] && error.message.include?(refusals[MODE])
    raise 'Refusal still ran LUKS' if $trace.include?(:unlock) || delivery.ran
    if MODE == 'existing-target'
      raise 'Existing root was modified' unless File.read('/run/shiba-ram-root/root.luks') == 'sentinel'
    else
      raise 'Rejected root was published' if File.exist?('/run/shiba-ram-root/root.luks')
    end
    raise 'Helper ownership survived refusal' unless delivery.instance_variable_get(:@worker).nil?
    $spawned.each do |pid|
      begin
        Process.wait(pid, Process::WNOHANG)
        raise 'Helper remained unreaped'
      rescue Errno::ECHILD
      end
    end
    puts 'PASS ' + MODE + ' refuses publication/unlock and retires owned helpers'
    exit(0)
  end
  raise 'Invalid delivery accepted' if refusals[MODE]
  raise 'Late delivery did not precede unlock' unless $uploaded && $now_ms >= 70_000 &&
    $trace.index(:upload) < $trace.index(:unlock) && $trace.index(:ssh) < $trace.index(:upload)
  raise 'Watchdog progress lost' unless $ticks > 60
  raise 'Published file is not exclusive/read-only' unless File.stat('/run/shiba-ram-root/root.luks').nlink == 1 &&
    (File.stat('/run/shiba-ram-root/root.luks').mode & 0222) == 0
  puts 'PASS actual scheduler waits through a late verified RAM upload before LUKS unlock'
  if ARGV[1] == 'generation'
    require 'fileutils'
    FileUtils.mkdir_p('/mnt' + GENERATION)
    File.open('/mnt' + GENERATION + '/init', File::WRONLY | File::CREAT, 0555) { |f| f.write('# fixture init') }
    File.open('/mnt' + GENERATION + '/shiba-watchdog-handoff.json', File::WRONLY | File::CREAT, 0400) { |f| f.write('{}') }
    FileUtils.mkdir_p('/mnt/nix/var/nix/profiles')
    File.symlink(GENERATION, '/mnt/nix/var/nix/profiles/system-1-link')
    File.symlink('system-1-link', '/mnt/nix/var/nix/profiles/system')
    module System
      class Stop < StandardError; end
      def self.which(name); '/bin/' + name; end
      def self.run(*args)
        raise 'Unexpected mount operation' unless args[0..1] == ['mount', '--move']
        $trace << :mount
      end
      def self.exec(*args); $trace << :exec; raise Stop; end
    end
    module ShibaWatchdog
      def self.prepare(*args); $trace << :watchdog; end
    end
    class Tasks::DropbearSSHD
      def teardown; $trace << :ssh_stop; end
    end
    class Tasks::UDev
      def teardown; $trace << :udev; end
    end
    load File.join(SOURCE, 'boot/init/tasks/switch_root.rb')
    class FixtureGeneration < Tasks::SwitchRoot::NixOSGeneration
      def path(target = nil, readlink: false)
        $trace << :resolve_generation if readlink
        super
      end
    end
    class FixtureSwitchRoot < Tasks::SwitchRoot
      def initialize(path); @fixture_generation = FixtureGeneration.new(path); end
      def selected_generation; @fixture_generation; end
      def will_kexec?; false; end
      def log(*args); end
      def record_boot_attempt; $trace << :attempt; end
      def generation_file(name); @fixture_generation.mounted_path(name, readlink: true); end
    end
    before = $trace.dup
    refused = false
    begin
      FixtureSwitchRoot.send(:new, GENERATION.sub('1' * 32, '2' * 32)).run
    rescue System::Stop
    rescue RuntimeError => error
      refused = error.message.include?('RAM root generation mismatch')
    end
    raise 'Wrong RAM generation reached switch-root or boot-attempt accounting' unless refused &&
      !$trace[before.length..-1].include?(:attempt) && !$trace[before.length..-1].include?(:ssh_stop)
    $trace.clear
    begin
      FixtureSwitchRoot.send(:new, '/nix/var/nix/profiles/system').run
    rescue System::Stop
    end
    raise 'Generation verification was not before SSH/watchdog handoff' unless
      $trace.index(:resolve_generation) < $trace.index(:attempt) &&
      $trace.index(:attempt) < $trace.index(:ssh_stop) && $trace.index(:ssh_stop) < $trace.index(:watchdog)
    puts 'PASS actual switch-root binds the mounted generation before attempt/SSH/watchdog changes'
  end
ensure
  require 'fileutils'
  live = $spawned.any? do |pid|
    begin
      Process.wait(pid, Process::WNOHANG).nil?
    rescue Errno::ECHILD
      false
    end
  end
  if live
    warn 'Retained fixture while helper retirement remains unconfirmed: ' + $fixture
  else
    FileUtils.remove_entry($fixture)
  end
end
