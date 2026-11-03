class SingletonTask
  def add_dependency(*_args); end
end
module Tasks
  class LoginEnvironment
    def self.instance; self; end
  end
end
class Target
  def add_dependency(*_args); end
end
Targets = { SwitchRoot: Target.new }
module ShibaWatchdog
  class << self
    attr_accessor :now
    def milliseconds
      self.now += 1000
    end
    def tick; end
  end
end
module Configuration
  def self.[](name)
    name == 'ssh' ? { 'retireWithCgroup' => System.scope_enabled } : nil
  end
end
module System
  class << self
    attr_accessor :live, :events, :pid_text, :pid_parts, :wrong_identity, :ignore_term, :pid_delay
    attr_accessor :scope_enabled, :session_live, :scope_changed, :scope_stubborn, :owner_in_scope
    def run(*args)
      raise 'unexpected command' unless args == ['/stage1-sshd']
      self.live = true
      events << [:start]
    end
    def which(name)
      raise 'unexpected program lookup' unless name == 'dropbear'
      '/bin/dropbear'
    end
  end
end
class FakeStat
  def file?; true; end
  def directory?; false; end
  def symlink?; false; end
  def uid; 0; end
  def nlink; 1; end
  def mode; 0100600; end
  def size; System.pid_text.bytesize; end
end
class FakeScopeStat < FakeStat
  def file?; false; end
  def directory?; true; end
  def mode; 0040700; end
  def dev; 31; end
  def ino; System.scope_changed ? 902 : 901; end
end
class << File
  alias_method :actual_exist?, :exist?
  def exist?(path)
    return actual_exist?(path) unless path == '/run/stage1-sshd/pid'
    if System.pid_delay > 0
      System.pid_delay -= 1
      return false
    end
    true
  end
  def lstat(path)
    raise Errno::ENOENT if path == '/run/stage1-sshd/pid' && System.pid_delay > 0
    return FakeScopeStat.new if path == '/sys/fs/cgroup/mobile-stage1-ssh'
    FakeStat.new
  end
  def stat(_path); FakeStat.new; end
  def read(path)
    if path == '/run/stage1-sshd/pid'
      return System.pid_parts.shift unless System.pid_parts.empty?
      return System.pid_text
    end
    return '42 (dropbear) S 1 42 42 ' + Array.new(15, '0').join(' ') + ' 9001 0' if path == '/proc/42/stat'
    return "0::/mobile-stage1-ssh\n" if path == '/proc/42/cgroup'
    return System.owner_in_scope ? "0::/mobile-stage1-ssh\n" : "0::/\n" if path == '/proc/self/cgroup'
    return "domain\n" if path == '/sys/fs/cgroup/mobile-stage1-ssh/cgroup.type'
    if path == '/sys/fs/cgroup/mobile-stage1-ssh/cgroup.events'
      return "populated #{System.live || System.session_live ? 1 : 0}\nfrozen 0\n"
    end
    raise "unexpected file read: #{path}"
  end
  def realpath(path)
    return '/bin/dropbear' if path == '/bin/dropbear'
    return System.wrong_identity ? '/bin/other' : '/bin/dropbear' if path == '/proc/42/exe'
    raise "unexpected path lookup: #{path}"
  end
  def write(path, text)
    raise "Unexpected cgroup write" unless path == '/sys/fs/cgroup/mobile-stage1-ssh/cgroup.kill' && text == "1\n"
    System.events << [:scope_kill]
    System.live = false
    System.session_live = false unless System.scope_stubborn
    text.bytesize
  end
end
class << Dir
  def rmdir(path)
    raise 'Unexpected scope removal' unless path == '/sys/fs/cgroup/mobile-stage1-ssh'
    raise 'Removed a populated scope' if System.live || System.session_live
    System.events << [:scope_removed]
    0
  end
end
class << Process
  def pid; 1; end
  def wait(pid, flags)
    raise 'not an adopted child' unless pid == 42 && flags == Process::WNOHANG
    System.events << [:wait, pid]
    return nil if System.live
    42
  end
  def kill(signal, pid)
    raise 'signalled a different process' unless pid == 42
    signal = { 15 => 'TERM', 9 => 'KILL' }.fetch(signal)
    System.events << [:signal, signal, pid]
    System.live = false unless signal == 'TERM' && System.ignore_term
    1
  end
end
def reset()
  System.events = []
  System.live = false
  System.pid_text = "42\n"
  System.pid_parts = []
  System.scope_enabled = false
  System.session_live = false
  System.scope_changed = false
  System.scope_stubborn = false
  System.owner_in_scope = false
  System.wrong_identity = false
  System.ignore_term = false
  System.pid_delay = 0
  ShibaWatchdog.now = 1000
end
load ARGV.fetch(0)
reset
task = Tasks::DropbearSSHD.new
task.run
begin
  task.teardown
rescue NoMethodError
  raise 'stage1 SSH listener has no owned retirement before switch-root'
end
raise 'listener survived or teardown did not wait' if System.live ||
  !System.events.include?([:signal, 'TERM', 42]) || System.events.last != [:wait, 42]
before = System.events.dup
task.teardown
raise 'retired PID was signalled or waited again' unless System.events == before
puts 'PASS owned listener retires with a specific-child wait and idempotent teardown'

reset
task = Tasks::DropbearSSHD.new
task.run
System.live = false
task.teardown
raise 'already-exited PID was signalled' if System.events.any? { |event| event[0] == :signal }
puts 'PASS already-exited child is reaped without signalling a reusable PID'

reset
System.pid_text = "77\n"
refused = false
begin
  Tasks::DropbearSSHD.new.run
rescue RuntimeError
  refused = true
end
raise 'non-child identity accepted or signalled' unless refused &&
  System.events.none? { |event| event[0] == :signal }
puts 'PASS an unowned PID fails before any signal'

reset
System.wrong_identity = true
refused = false
begin
  Tasks::DropbearSSHD.new.run
rescue RuntimeError
  refused = true
end
raise 'wrong executable identity accepted' unless refused &&
  System.events.none? { |event| event[0] == :signal }
puts 'PASS adopted child with wrong executable identity is refused'

reset
System.ignore_term = true
task = Tasks::DropbearSSHD.new
task.run
task.teardown
raise 'stubborn child not retired with bounded escalation' if System.live ||
  System.events.select { |event| event[0] == :signal } != [[:signal, 'TERM', 42], [:signal, 'KILL', 42]]
puts 'PASS bounded TERM then KILL still waits for the exact child'

reset
System.pid_delay = 2
task = Tasks::DropbearSSHD.new
task.run
task.teardown
raise 'delayed pidfile left listener running' if System.live
puts 'PASS bounded pidfile publication wait tolerates daemonization race without relaunch'

reset
System.pid_parts = [ '', '4', '42' ]
task = Tasks::DropbearSSHD.new
task.run
task.teardown
raise 'partial publication did not finish or relaunched listener' unless System.pid_parts.empty? &&
  System.events.count { |event| event[0] == :start } == 1 && !System.live
puts 'PASS pidfile open/write publication race waits for a complete newline-terminated record'

reset
System.scope_enabled = true
System.session_live = true
task = Tasks::DropbearSSHD.new
task.run
task.teardown
raise 'SSH session descendants survived switch-root retirement' if System.session_live || System.live
before = System.events.dup
task.teardown
raise 'Scope retirement was not idempotent' unless System.events == before
raise 'Empty SSH ownership scope was not removed' unless System.events.last == [:scope_removed]
puts 'PASS dedicated scope retires listener and session descendants before removal'

reset
System.scope_enabled = true
System.session_live = true
task = Tasks::DropbearSSHD.new
task.run
System.live = false
task.teardown
raise 'Exited listener bypassed live session retirement' if System.session_live
puts 'PASS listener early exit does not bypass retirement of the owned session scope'

reset
System.scope_enabled = true
task = Tasks::DropbearSSHD.new
task.run
System.scope_changed = true
refused = false
begin
  task.teardown
rescue RuntimeError
  refused = true
end
raise 'Replaced SSH scope was killed' unless refused && System.events.none? { |event| event[0] == :scope_kill }
puts 'PASS changed scope identity refuses any cgroup kill'

reset
System.scope_enabled = true
System.scope_stubborn = true
System.session_live = true
task = Tasks::DropbearSSHD.new
task.run
refused = false
begin
  task.teardown
rescue RuntimeError
  refused = true
end
raise 'A still-populated scope was accepted or removed' unless refused &&
  System.events.none? { |event| event[0] == :scope_removed }
puts 'PASS bounded retirement refuses a still-populated scope'

reset
System.scope_enabled = true
System.owner_in_scope = true
refused = false
begin
  Tasks::DropbearSSHD.new.run
rescue RuntimeError
  refused = true
end
raise 'PID1 inside the kill scope was accepted or launched' unless refused && System.events.empty?
puts 'PASS PID1 must remain outside the SSH kill scope before any launch'
