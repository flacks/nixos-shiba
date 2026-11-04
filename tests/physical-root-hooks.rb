# Execute the actual LUKS constructor and switch-root method. The task boundary
# records ordering; physical I/O and generation verification have separate tests.
SOURCE, MODE = ARGV
$events = []
$physical = MODE != 'disabled'
module Configuration
  def self.[](name)
    return { 'enabled' => $physical } if name == 'shibaPhysicalRoot'
    return 'ssh' if name == 'luksPasswordInput'
    nil
  end
end
class Task
  def add_dependency(*value); (@dependencies ||= []) << value; end
  def dependencies; @dependencies || []; end
end
class SingletonTask < Task
  def log(*args); end
end
class Boundary
  def self.instance; self; end
end
module Tasks
  class Splash < Boundary; end
  class ProgressSocket < Boundary; end
  class UDev < Boundary
    def self.teardown; $events << :udev; end
  end
  class DropbearSSHD < Boundary
    def self.teardown; $events << :ssh; end
  end
  class ShibaPhysicalRoot < Boundary
    SOURCE = '/dev/disk/by-partlabel/nixos-root'
    def self.verify_generation(selected)
      raise 'Wrong generation passed to physical-root verification' unless selected.path == '/nix/store/fixture-system'
      $events << :verify
      raise 'Fixture verification refusal' if MODE == 'refused'
    end
  end
end
module ShibaWatchdog
  def self.enabled?; true; end
  def self.prepare(*args); $events << :watchdog; end
end
module System
  class Stop < StandardError; end
  def self.which(name); '/bin/' + name; end
  def self.run(*args)
    raise 'Unexpected switch-root command' unless args[0..1] == ['mount', '--move']
    $events << :mount
  end
  def self.exec(*args); $events << :exec; raise Stop; end
end
module FileUtils
  def self.mkdir_p(*args); end
end
load SOURCE + '/boot/init/tasks/luks.rb'
task = Tasks::Luks.new(Tasks::ShibaPhysicalRoot::SOURCE, 'mobile-root', {})
unless task.dependencies.include?([:Task, Tasks::ShibaPhysicalRoot]) == $physical
  raise 'LUKS does not depend on physical-root verification in the enabled profile'
end
if $physical
  Tasks::Luks.registry.clear
  refused = false
  begin
    Tasks::Luks.new('/dev/wrong', 'mobile-root', {})
  rescue => error
    raise error unless error.to_s.include?('Wrong physical root source')
    refused = true
  end
  raise 'Physical-root LUKS accepted a different source' unless refused
end
load SOURCE + '/boot/init/tasks/switch_root.rb'
class FixtureGeneration
  def path; '/nix/store/fixture-system'; end
end
class FixtureSwitchRoot < Tasks::SwitchRoot
  def initialize; end
  def selected_generation; FixtureGeneration.new; end
  def will_kexec?; false; end
  def record_boot_attempt; $events << :attempt; end
  def generation_file(*args); '/mnt/fixture-marker'; end
end
begin
  FixtureSwitchRoot.new.run
rescue System::Stop
rescue => error
  raise error unless MODE == 'refused' && error.to_s.include?('Fixture verification refusal')
end
expected = MODE == 'refused' ? [:verify] :
  ($physical ? [:verify] : []) + [:attempt, :ssh, :watchdog, :udev, :mount, :mount, :mount, :mount, :exec]
raise 'Physical-root verification happened after handoff or did not block it' unless $events == expected
puts 'PASS actual LUKS and switch-root physical verification: ' + MODE
