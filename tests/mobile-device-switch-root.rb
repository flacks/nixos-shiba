SYSTEM_MOUNT_POINT = '/mnt'
module Configuration
  def self.[](_name); nil; end
end
class SingletonTask
  def log(_message); end
end
module System
  class Stop < StandardError; end
  class << self
    attr_accessor :events
    def which(name); '/bin/' + name; end
    def run(*args)
      raise 'unexpected switch-root command' unless args[0..1] == ['mount', '--move']
      events << [:mount, args]
    end
    def exec(*args)
      events << [:exec, args]
      raise Stop
    end
  end
end
module FileUtils
  def self.mkdir_p(_path); end
end
module ShibaWatchdog
  def self.enabled?; true; end
  def self.prepare(*_args); System.events << [:watchdog]; end
end
module Tasks
  class DropbearSSHD
    def self.instance; self; end
    def self.teardown; System.events << [:ssh]; end
  end
  class UDev
    def self.instance; self; end
    def self.teardown; System.events << [:udev]; end
  end
end
load ARGV.fetch(0)
class FixtureGeneration
  def path; '/nix/store/test-nixos-system-shiba'; end
end
class FixtureSwitchRoot < Tasks::SwitchRoot
  def initialize(); end
  def selected_generation; FixtureGeneration.new; end
  def will_kexec?; false; end
  def record_boot_attempt; System.events << [:attempt]; end
  def generation_file(_name); '/mnt/generation-marker'; end
end
System.events = []
begin
  FixtureSwitchRoot.new.run
rescue System::Stop
end
names = System.events.map(&:first)
unless names[0..3] == [:attempt, :ssh, :watchdog, :udev] && names[4..7] == [:mount] * 4 && names.last == :exec
  raise "stage1 SSH retirement is missing or outside the required switch-root order: #{names.inspect}"
end
raise 'run mount was not carried into the new root' unless
  System.events.include?([:mount, ['mount', '--move', '/run', '/mnt/run']])
puts 'PASS actual switch-root retires SSH before watchdog handoff, udev and all mount moves'
