def expect(condition, message)
  raise message unless condition
end

module Configuration
  class << self
    attr_accessor :data
    def [](name); data[name]; end
  end
end

file = File.join(ARGV.fetch(0), 'boot/init/lib/shiba_watchdog.rb')
expect(File.file?(file), 'Mobile PID1 watchdog owner is missing')
load file

module ShibaWatchdog::File
  def self.method_missing(*_args)
    raise 'disabled owner touched filesystem'
  end
end
Configuration.data = {}
ShibaWatchdog.start
ShibaWatchdog.tick
puts 'PASS disabled watchdog owner performs no filesystem operation'

module ShibaWatchdog::Process
  def self.pid; 42; end
end
Configuration.data = { 'shibaWatchdog' => { 'enabled' => true } }
refused=false
begin
  ShibaWatchdog.start
rescue ShibaWatchdog::Error => error
  refused=error.message.include?('pid1')
end
expect(refused, 'non-PID1 watchdog adoption was accepted')
puts 'PASS watchdog adoption refuses ordinary processes before filesystem access'

module ShibaWatchdog::Process
  CLOCK_MONOTONIC = ::Process::CLOCK_MONOTONIC
  class << self
    attr_accessor :model_pid, :seconds
    def pid; model_pid; end
    def clock_gettime(_clock); seconds; end
  end
end

module ShibaWatchdog::File
  WRONLY = ::File::WRONLY
  class CharacterStat
    def chardev?; true; end
    def rdev; 249 << 8; end
  end
  class Descriptor
    attr_accessor :close_on_exec
    attr_reader :writes, :closes
    def initialize; @writes=[]; @closes=0; end
    def fileno; 5; end
    def syswrite(bytes); @writes << bytes; bytes.bytesize; end
    def close; @closes+=1; end
  end
  class << self
    attr_accessor :opened, :descriptor, :reads, :opens, :overrides
    def read(path)
      reads << path
      root='/sys/class/watchdog/watchdog0'
      return overrides[path] if overrides.key?(path)
      {
        root+'/identity' => "S3C2410 Watchdog\n",
        root+'/nowayout' => "1\n", root+'/timeout' => "60\n",
        root+'/dev' => "249:0\n", root+'/state' => opened ? "active\n" : "inactive\n",
        root+'/timeleft' => opened ? "60\n" : "59\n",
        root+'/device/of_node/compatible' => "google,zuma-wdt\0",
      }.fetch(path)
    end
    def realpath(path)
      raise 'unexpected driver lookup' unless path=='/sys/class/watchdog/watchdog0/device/driver'
      '/sys/bus/platform/drivers/s3c2410-wdt'
    end
    def symlink?(_path); false; end
    def stat(path)
      raise 'unexpected device stat' unless ['/dev/watchdog0','/proc/self/fd/5'].include?(path)
      CharacterStat.new
    end
    def open(path,flags)
      opens << [path,flags]
      opened=true
      self.opened=true
      self.descriptor=Descriptor.new
    end
  end
end

def reset_owner
  ShibaWatchdog.instance_variables.each { |name| ShibaWatchdog.remove_instance_variable(name) }
  Configuration.data={'stage'=>1,'shibaWatchdog'=>{'enabled'=>true}}
  ShibaWatchdog::Process.model_pid=1
  ShibaWatchdog::Process.seconds=100.0
  ShibaWatchdog::File.opened=false
  ShibaWatchdog::File.descriptor=nil
  ShibaWatchdog::File.reads=[]
  ShibaWatchdog::File.opens=[]
  ShibaWatchdog::File.overrides={}
end

reset_owner
ShibaWatchdog.start
fd=ShibaWatchdog::File.descriptor
expect(ShibaWatchdog::File.opens==[['/dev/watchdog0',::File::WRONLY]] && fd && fd.close_on_exec,
       'healthy owner did not adopt exactly one close-on-exec watchdog descriptor')
expect(fd.writes.empty? && fd.closes==0, 'adoption added an unnecessary ping or closed ownership')
puts 'PASS standard Zuma adoption owns one close-on-exec descriptor without extra ping'

ShibaWatchdog::Process.seconds=104.9
ShibaWatchdog.tick
expect(fd.writes.empty?, 'watchdog fed before its interval')
ShibaWatchdog::Process.seconds=105.0
ShibaWatchdog.tick
ShibaWatchdog.tick
expect(fd.writes==["\0"] && fd.closes==0,
       'watchdog did not issue one unbuffered keepalive at its interval')
puts 'PASS watchdog feeds once per interval from its owning loop'

{
  'identity'=>"other watchdog\n", 'nowayout'=>"0\n", 'timeout'=>"59\n",
  'state'=>"active\n", 'dev'=>"250:0\n", 'timeleft'=>"4\n",
  'device/of_node/compatible'=>"other,device\0",
}.each do |name,value|
  reset_owner
  ShibaWatchdog::File.overrides['/sys/class/watchdog/watchdog0/'+name]=value
  refused=false
  begin; ShibaWatchdog.start; rescue ShibaWatchdog::Error; refused=true; end
  expect(refused && ShibaWatchdog::File.opens.empty?, 'unsafe '+name+' reached watchdog open')
end
puts 'PASS standard watchdog guards refuse wrong hardware/state before open'

reset_owner
ShibaWatchdog.start
fd=ShibaWatchdog::File.descriptor
ShibaWatchdog::File.overrides['/sys/class/watchdog/watchdog0/timeleft']="50\n"
ShibaWatchdog::Process.seconds=105.0
refused=false
begin; ShibaWatchdog.tick; rescue ShibaWatchdog::Error; refused=true; end
expect(refused && fd.writes.length==1 && fd.closes==0, 'bad ping readback did not retain failed ownership')
ShibaWatchdog::File.overrides={}
ShibaWatchdog::Process.seconds=120.0
refused=false
begin; ShibaWatchdog.tick; rescue ShibaWatchdog::Error; refused=true; end
expect(refused && fd.writes.length==1 && fd.closes==0, 'failed owner resumed feeding or closed its descriptor')
puts 'PASS readback failure latches feeding off and retains the descriptor'

reset_owner
ShibaWatchdog.start
fd=ShibaWatchdog::File.descriptor
ShibaWatchdog::Process.seconds=99.0
refused=false
begin; ShibaWatchdog.tick; rescue ShibaWatchdog::Error; refused=true; end
expect(refused && fd.writes.empty? && fd.closes==0, 'clock regression fed or closed the watchdog')
puts 'PASS monotonic regression fails without feeding or closing'
require 'json'


# Files/processes below are the modeled OS boundary; prepare/tick are actual
# reconstructed production Ruby. Nothing here opens a real watchdog.
module ShibaWatchdog::Process
  WNOHANG = ::Process::WNOHANG
  class << self
    attr_accessor :child_exited, :signals
    def wait(pid, flags)
      raise 'unexpected child wait' unless pid == 99 && flags == WNOHANG
      child_exited ? 99 : nil
    end
    def kill(signal, pid); signals << [signal,pid]; 1; end
  end
end
module ShibaWatchdog::Kernel
  class << self
    attr_accessor :spawns
    def spawn(*args, **options); spawns << [args,options]; 99; end
  end
end
module ShibaWatchdog::Dir
  def self.mkdir(path)
    raise 'wrong bridge directory' unless path == '/run/shiba-watchdog'
  end
end
module ShibaWatchdog::System
  def self.which(name)
    raise 'wrong bridge program' unless name == 'shiba-watchdog-bridge'
    '/stage1/bin/shiba-watchdog-bridge'
  end
end
module ShibaWatchdog::File
  class RegularStat
    def initialize(mode=0100444); @mode=mode; end
    def file?; true; end
    def uid; 0; end
    def mode; @mode; end
    def nlink; 1; end
    def executable?; true; end
  end
  class << self
    alias_method :original_stat, :stat
    alias_method :original_read, :read
    attr_accessor :fixture
    def read(path)
      return fixture.fetch(path) if fixture && fixture.key?(path)
      original_read(path)
    end
    def stat(path)
      return RegularStat.new(path.end_with?('/bridge.ready') ? 0100600 : 0100444) if fixture && fixture.key?(path)
      original_stat(path)
    end
    def exist?(path); fixture && fixture.key?(path); end
    def file?(path); exist?(path); end
    def chmod(mode,path)
      raise 'wrong bridge directory mode' unless mode==0700 && path=='/run/shiba-watchdog'
    end
    def join(*parts); ::File.join(*parts); end
  end
end
def bridge_fixture
  reset_owner
  ShibaWatchdog::Process.child_exited = false
  ShibaWatchdog::Process.signals = []
  ShibaWatchdog::Kernel.spawns = []
  marker = '/mnt/nix/store/'+'0'*32+'-nixos-system-shiba/shiba-watchdog-handoff.json'
  bridge = '/nix/store/'+'1'*32+'-shiba-watchdog-bridge/bin/shiba-watchdog-bridge'
  ShibaWatchdog::File.fixture = {
    marker => {'protocol'=>1,'device'=>'/dev/watchdog0','timeoutSeconds'=>60,
               'bridgeSeconds'=>300,'bridge'=>bridge}.to_json,
    '/mnt'+bridge => 'public executable fixture',
    '/stage1/bin/shiba-watchdog-bridge' => 'public executable fixture',
    '/run/shiba-watchdog/bridge.ready' => "99 777\n",
    '/proc/99/stat' => '99 (shiba bridge) S 1 '+'0 '*17+"777 0\n",
  }
  ShibaWatchdog.start
  marker
end

marker = bridge_fixture
ShibaWatchdog.prepare(marker, '/mnt')
fd = ShibaWatchdog::File.descriptor
expect(ShibaWatchdog::Kernel.spawns == [[['/stage1/bin/shiba-watchdog-bridge','bridge'],{in: 5}]],
       'bridge did not inherit only the already-owned descriptor as stdin')
ShibaWatchdog::File.reads=[]
before=fd.writes.length
ShibaWatchdog::Process.seconds=110.0
ShibaWatchdog.tick
expect(fd.close_on_exec && fd.closes==0 && fd.writes.length==before && ShibaWatchdog::File.reads.empty?,
       'parent fed, closed or looked up moved sysfs after bridge admission')
puts 'PASS ready bridge takes keepalives without reopening or clearing parent CLOEXEC'

ShibaWatchdog::Process.child_exited=true
refused=false
begin; ShibaWatchdog.tick; rescue ShibaWatchdog::Error; refused=true; end
expect(refused && fd.closes==0 && fd.writes.length==before, 'retired bridge did not latch owner failure')
puts 'PASS unexpected bridge retirement stops parent feeding'

marker=bridge_fixture
ShibaWatchdog::File.fixture[marker]=JSON.parse(ShibaWatchdog::File.fixture[marker]).merge('timeoutSeconds'=>59).to_json
refused=false
begin; ShibaWatchdog.prepare(marker,'/mnt'); rescue ShibaWatchdog::Error; refused=true; end
expect(refused && ShibaWatchdog::Kernel.spawns.empty? && ShibaWatchdog::File.descriptor.closes==0,
       'wrong generation marker reached bridge launch or closed the watchdog')
puts 'PASS incompatible generation is refused before bridge launch'

module ShibaWatchdog
  class TestPark < StandardError; end
  def self.sleep(_time); raise TestPark; end
end
marker=bridge_fixture
ShibaWatchdog.prepare(marker,'/mnt')
fd=ShibaWatchdog::File.descriptor
before=fd.writes.length
parked=false
begin; ShibaWatchdog.fail_stop; rescue ShibaWatchdog::TestPark; parked=true; end
expect(parked && ShibaWatchdog::Process.signals==[[19,99]] && fd.closes==0 && fd.writes.length==before,
       'failed stage1 did not stop its bridge and park retaining ownership')
puts 'PASS fatal owner stops its still-owned child and parks without close or ping'

marker=bridge_fixture
ShibaWatchdog.prepare(marker,'/mnt')
parked=false
diagnostic=false
begin
  ShibaWatchdog.fail_stop do
    expect(ShibaWatchdog::Process.signals==[[19,99]], 'fatal diagnostics preceded bridge stop')
    diagnostic=true
    raise IOError.new('modeled output failure')
  end
rescue ShibaWatchdog::TestPark
  parked=true
end
expect(diagnostic && parked && ShibaWatchdog::File.descriptor.closes==0,
       'failed fatal diagnostics bypassed retained-descriptor park')
puts 'PASS actual fatal owner stops before diagnostics and parks through output exceptions'
