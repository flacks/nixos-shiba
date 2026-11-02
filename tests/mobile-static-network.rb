# Execute the actual Mobile task; model only its filesystem/process boundary.
module Configuration
  class << self
    attr_accessor :data
    def [](key)
      data.fetch(key)
    end
  end
end
class SingletonTask
  def dependencies
    @dependencies ||= []
  end
  def add_dependency(*args)
    dependencies << args
  end
  def log(_message); end
end
module Dependencies
  class NetworkInterface
    attr_reader :name
    def initialize(name)
      @name = name
    end
  end
end
module Tasks; end
class Target
  def add_dependency(*_args); end
end
Targets = { Networking: Target.new }
module System
  class << self
    attr_accessor :commands, :spawns
    def run(*args)
      commands << args
    end
    def spawn(*args)
      spawns << args
    end
  end
end
class << File
  alias_method :actual_exist?, :exist?
  attr_accessor :network_interfaces, :network_writes
  def exist?(path)
    return network_interfaces.include?(path.sub('/sys/class/net/', '')) if path.start_with?('/sys/class/net/')
    actual_exist?(path)
  end
  def write(path, value)
    raise "unexpected task write: #{path}" unless path == '/etc/udhcpd.conf'
    network_writes << [path, value]
  end
end
load File.join(ARGV.fetch(0), 'modules/stage-1/tasks/dhcpd-task.rb')
Configuration.data = { 'boot' => { 'networking' => {
  'IP' => '172.16.88.2', 'hostIP' => '172.16.88.1',
  'interface' => 'usb0', 'netmask' => '255.255.255.252',
  'dhcp' => { 'enable' => false },
} } }
File.network_interfaces = ['rndis0', 'usb0', 'eth0']
File.network_writes = []
System.commands = []
System.spawns = []
task = Tasks::DHCPD.new
names = task.dependencies.flat_map { |item| item.drop(1).map(&:name) }
raise "explicit usb0 dependency was not honored: #{names.inspect}" unless names == ['usb0']
task.run
raise "wrong static link: #{System.commands.inspect}" unless System.commands == [
  ['ifconfig', 'usb0', '172.16.88.2', 'netmask', '255.255.255.252'],
]
raise 'static-only task wrote a DHCP config' unless File.network_writes.empty?
raise 'static-only task launched a DHCP daemon' unless System.spawns.empty?
puts 'PASS explicit usb0 /30 setup has no DHCP writer or daemon'

Configuration.data['boot']['networking'] = {
  'IP' => '172.16.42.1', 'hostIP' => '172.16.42.2',
}
File.network_writes = []
System.commands = []
System.spawns = []
task = Tasks::DHCPD.new
task.run
raise 'legacy interface selection or implicit mask changed' unless System.commands == [
  ['ifconfig', 'rndis0', '172.16.42.1'],
]
raise 'legacy DHCP server was lost' unless System.spawns == [['udhcpd']]
expected = [
  'start 172.16.42.2', 'end 172.16.42.2', 'auto_time 0', 'decline_time 0',
  'conflict_time 0', 'lease_file /var/udhcpd.leases', 'interface rndis0',
  'option subnet 255.255.255.0',
].join("\n")
raise 'legacy DHCP config changed' unless File.network_writes == [['/etc/udhcpd.conf', expected]]
puts 'PASS legacy interface order, implicit mask and exact DHCP config are preserved'

Configuration.data['boot']['networking'].merge!({
  'interface' => 'usb0', 'netmask' => '255.255.255.252',
  'IP' => '172.16.88.2', 'hostIP' => '172.16.88.1',
})
File.network_writes = []
System.commands = []
System.spawns = []
Tasks::DHCPD.new.run
raise 'explicit DHCP mask was ignored' unless File.network_writes.length == 1 &&
  File.network_writes[0][1].include?('option subnet 255.255.255.252') &&
  File.network_writes[0][1].include?('interface usb0') && System.spawns == [['udhcpd']]
puts 'PASS DHCP-enabled explicit interface uses the same /30 mask'

File.network_interfaces = ['rndis0', 'eth0']
File.network_writes = []
System.commands = []
System.spawns = []
refused = false
begin
  Tasks::DHCPD.new.run
rescue RuntimeError => error
  refused = error.message == 'Configured USB network interface is unavailable'
end
raise 'missing explicit interface fell back or performed work' unless refused &&
  File.network_writes.empty? && System.commands.empty? && System.spawns.empty?
puts 'PASS missing explicit usb0 refuses before configuring another interface'
