# Execute the real gadget task with only filesystem/process operations modeled.
module Configuration
  class << self
    attr_accessor :data
    def [](name)
      data.fetch(name)
    end
  end
end
module Singleton; end
class SingletonTask
  def dependencies
    @dependencies ||= []
  end
  def add_dependency(*values)
    dependencies << values
  end
  def log(_message); end
end
module Tasks; end
class Target
  def add_dependency(*_values); end
end
Targets = { SwitchRoot: Target.new }
class Logger
  def debug(_message); end
  def fatal(message)
    raise message
  end
end
$logger = Logger.new
module System
  class << self
    attr_accessor :events, :fail_path
    def write(path, value)
      raise "modeled descriptor write failure" if path == fail_path
      events << [:write, path, value]
    end
    def symlink(source, target)
      events << [:symlink, source, target]
    end
  end
end
module FileUtils
  def self.mkdir_p(path)
    System.events << [:mkdir, path]
  end
end
class << Dir
  attr_accessor :controllers
  def children(path)
    raise "unexpected directory read: #{path}" unless path == '/sys/class/udc'
    controllers
  end
end
class << File
  alias_method :actual_exist?, :exist?
  def exist?(path)
    return Dir.controllers.include?(File.basename(path)) if path.start_with?('/sys/class/udc/')
    actual_exist?(path)
  end
end
load File.join(ARGV.fetch(0), 'modules/stage-1/tasks/usb-gadget-task.rb')
Configuration.data = {
  'boot' => { 'usb' => { 'features' => ['rndis'], 'functions' => { 'rndis' => 'rndis.usb0' } } },
  'usb' => { 'mode' => 'gadgetfs', 'idVendor' => '1d6b', 'idProduct' => '0104',
    'serialNumber' => 'shiba-mobile', 'maxPower' => 100,
    'gadgetfs' => { 'controller' => '11210000.usb',
      'descriptors' => { 'bDeviceClass' => '0xef', 'bDeviceSubClass' => '0x02',
        'bDeviceProtocol' => '0x01', 'bcdUSB' => '0x0200', 'bcdDevice' => '0x0100' },
      'rndis' => { 'hostAddress' => '02:68:00:00:00:01', 'deviceAddress' => '02:68:00:00:00:02' } } },
  'device' => { 'name' => 'google-shiba' },
  'nixos' => { 'boot' => { 'specialFileSystems' => {} } },
}
Dir.controllers = ['other.usb', '11210000.usb']
System.events = []
if ARGV[1] == 'legacy'
  Configuration.data['usb'].delete('serialNumber')
  Configuration.data['usb'].delete('gadgetfs')
  Tasks::SetupGadgetMode.new.run
  puts System.events.inspect
  exit
end
task = Tasks::SetupGadgetMode.new
raise 'gadget task does not wait for the exact selected controller' unless
  task.dependencies.include?([:Files, '/sys/class/udc/11210000.usb'])
task.run
root = '/sys/kernel/config/usb_gadget/g1'
expected = {
  root + '/strings/0x409/serialnumber' => 'shiba-mobile',
  root + '/functions/rndis.usb0/host_addr' => '02:68:00:00:00:01',
  root + '/functions/rndis.usb0/dev_addr' => '02:68:00:00:00:02',
  root + '/bDeviceClass' => '0xef', root + '/bDeviceSubClass' => '0x02',
  root + '/bDeviceProtocol' => '0x01', root + '/bcdUSB' => '0x0200', root + '/bcdDevice' => '0x0100',
}
bind = System.events.index([:write, root + '/UDC', '11210000.usb'])
raise 'gadget did not bind only the selected controller last' unless bind == System.events.length - 1
expected.each do |path, value|
  index = System.events.index([:write, path, value])
  raise "missing pre-bind identity: #{path}" unless index && index < bind
end
puts 'PASS selected UDC waits explicitly and stable identity/MAC/descriptors precede final bind'

Dir.controllers = ['other.usb']
System.events = []
refused = false
begin
  Tasks::SetupGadgetMode.new.run
rescue RuntimeError => error
  refused = error.message == 'Selected USB controller is unavailable'
end
raise 'missing exact controller fell back or bound another controller' unless refused &&
  System.events.none? { |event| event[0] == :write && event[1] == root + '/UDC' }
puts 'PASS missing selected controller refuses without fallback or UDC write'

Dir.controllers = ['other.usb', '11210000.usb']
System.events = []
System.fail_path = root + '/functions/rndis.usb0/host_addr'
refused = false
begin
  Tasks::SetupGadgetMode.new.run
rescue RuntimeError => error
  refused = error.message == 'modeled descriptor write failure'
end
raise 'failed MAC write still bound UDC' unless refused &&
  System.events.none? { |event| event[0] == :write && event[1] == root + '/UDC' }
puts 'PASS failed identity write leaves UDC unbound'

System.fail_path = nil
Configuration.data['boot']['usb']['functions']['rndis'] = 'gsi.rndis'
System.events = []
refused = false
begin
  Tasks::SetupGadgetMode.new.run
rescue RuntimeError => error
  refused = error.message.include?('Explicit RNDIS addresses require')
end
raise 'unsupported RNDIS function accepted explicit addresses' unless refused &&
  System.events.none? { |event| event[0] == :write && event[1] == root + '/UDC' }
puts 'PASS explicit addresses on an incompatible function refuse before bind'

Configuration.data['boot']['usb']['functions']['rndis'] = 'rndis.usb0'
Configuration.data['usb']['gadgetfs']['descriptors']['UDC'] = '11210000.usb'
System.events = []
refused = false
begin
  Tasks::SetupGadgetMode.new.run
rescue RuntimeError => error
  refused = error.message == 'Unsupported USB device descriptor: UDC'
end
raise 'descriptor map could write the bind attribute' unless refused &&
  System.events.none? { |event| event[0] == :write && event[1] == root + '/UDC' }
puts 'PASS descriptor map cannot write UDC'
