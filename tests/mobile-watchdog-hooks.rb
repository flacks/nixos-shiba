require 'singleton'
require 'json'
def expect(value,message); raise message unless value; end
class TestLogger
  def method_missing(*_args); end
end
$logger=TestLogger.new
module ShibaWatchdog
  class << self
    attr_accessor :ticks, :prepared
    def tick; self.ticks+=1; end
    def enabled?; true; end
    def prepare(_marker,_root); self.prepared=true; end
  end
end
ShibaWatchdog.ticks=0
ShibaWatchdog.prepared=false
module Hal
  module Recovery
    def self.wants_recovery?; false; end
  end
end
module Configuration
  def self.[](_key); nil; end
end
module Progress
  def self.update(_value); end
end
source=ARGV.fetch(0)
load File.join(source,'boot/init/lib/task.rb')
# Match startup: the real task namespace exists before the scheduler ticks.
watchdog_file=File.join(source,'boot/init/tasks/shiba_watchdog.rb')
expect(File.file?(watchdog_file),'early watchdog adoption task missing')
load watchdog_file
class WaitingTask < Task
  def initialize; @tries=0; end
  def dependencies_fulfilled?; @tries+=1; @tries>=3; end
  def depends_on_any_unfulfilled_task?; false; end
  def dependencies; [self]; end
  def fulfilled?; @tries>=3; end
  def pretty_name; 'public fixture'; end
  def run; end
end
Tasks.instance_variable_set(:@singletons_to_be_instantiated,[])
Tasks.instance_variable_set(:@tasks,[])
WaitingTask.new
Tasks.go
expect(ShibaWatchdog.ticks>=3,'dependency resolution loop blocked watchdog owner')
puts 'PASS actual task scheduler yields while dependencies remain unresolved'

load File.join(source,'boot/init/lib/progress.rb')
module Progress
  class << self
    attr_accessor :reply_round
    def each_replies
      self.reply_round+=1
      return if reply_round<3
      yield({'type'=>'reply','identifier'=>get(:command)[:identifier],'value'=>'public fixture'})
    end
  end
end
Progress.reply_round=0
before=ShibaWatchdog.ticks
expect(Progress.ask('fixture')=='public fixture','actual prompt lost its reply')
expect(ShibaWatchdog.ticks-before>=3,'progress input wait blocked watchdog owner')
puts 'PASS actual progress input wait yields while preserving its reply'

STAGE=1
load File.join(source,'boot/init/tasks/switch_root.rb')
module System
  class ExecReached < StandardError; end
  def self.run(*_args)
    raise 'mount moves started before watchdog bridge admission' unless ShibaWatchdog.prepared
  end
  def self.which(_name); '/fixture/switch_root'; end
  def self.exec(*_args); raise ExecReached; end
end
module FileUtils
  def self.mkdir_p(*_args); end
end
module Tasks
  class UDev
    def self.instance; self; end
    def self.teardown; end
  end
end
task=Tasks::SwitchRoot.send(:allocate)
def task.selected_generation; Struct.new(:path).new('/nix/store/'+'0'*32+'-nixos-system-shiba'); end
def task.will_kexec?; false; end
def task.record_boot_attempt; end
def task.log(*_args); end
def task.generation_file(_name); '/mnt/nix/store/'+'0'*32+'-nixos-system-shiba/shiba-watchdog-handoff.json'; end
reached=false
begin; task.run; rescue System::ExecReached; reached=true; end
expect(reached && ShibaWatchdog.prepared,'actual switch-root did not transfer watchdog ownership')
puts 'PASS actual switch-root admits the bridge before moving its mount paths'

module Dependencies
  class Boundary
    attr_reader :args
    def initialize(*args); @args=args; end
  end
  class Target < Boundary; end
  class Mount < Boundary; end
  class Devices < Boundary; end
  class Task < Boundary; end
end
class TargetBoundary
  def add_dependency(*_args); end
end
Targets=Hash.new { |hash,key| hash[key]=TargetBoundary.new }
Tasks.send(:remove_const,:UDev)
load watchdog_file
load File.join(source,'boot/init/tasks/udev.rb')
watchdog=Tasks::ShibaWatchdog.instance
deps=watchdog.dependencies.map { |dep| [dep.class.name.split('::').last,*dep.args] }
expect([['Target',:Environment],['Mount','/dev'],['Mount','/proc'],['Mount','/sys'],
        ['Mount','/run'],['Devices','/dev/watchdog0']].all? { |dep| deps.include?(dep) },
       'watchdog adoption task lacks its OS/environment prerequisites')
expect(Tasks::UDev.instance.dependencies.any? { |dep| dep.is_a?(Dependencies::Task) && dep.args==[watchdog] },
       'udev may start before watchdog ownership')
puts 'PASS actual task dependency graph adopts before udev startup'
