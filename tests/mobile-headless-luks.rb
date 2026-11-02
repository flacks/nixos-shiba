# Execute the actual pinned/patched LUKS class at its task-system boundary.
module Configuration
  class << self
    attr_accessor :data
    def [](key)
      data[key]
    end
  end
end

class Task
  def dependencies
    @dependencies ||= []
  end

  def add_dependency(*dependency)
    dependencies << dependency
  end
end

class SingletonBoundary
  def self.instance
    self
  end
end

module Tasks
  class UDev < SingletonBoundary; end
  class Splash < SingletonBoundary; end
  class ProgressSocket < SingletonBoundary; end
  class DropbearSSHD < SingletonBoundary; end
end

def expect(condition, message)
  raise message unless condition
end

source = ARGV.fetch(0)
load File.join(source, 'boot/init/tasks/luks.rb')

Configuration.data = { 'luksPasswordInput' => 'ssh' }
task = Tasks::Luks.new('/dev/test', 'mobile-root', { 'fallbackToPassword' => true })
expect(!task.dependencies.include?([:Task, Tasks::Splash]),
       'headless LUKS still depends on Splash')
expect(task.dependencies.include?([:Task, Tasks::DropbearSSHD]),
       'headless LUKS does not wait for authenticated SSH listener startup')
expect(task.dependencies.include?([:Task, Tasks::ProgressSocket]),
       'headless LUKS has no progress socket dependency')
puts 'PASS headless LUKS orders authenticated SSH without Splash'

rejected = false
begin
  Tasks::Luks.new('/dev/test', '../escape', {})
rescue ArgumentError
  rejected = true
end
expect(rejected, 'unsafe headless mapper was accepted before readiness publication')
puts 'PASS headless LUKS rejects unsafe mapping names before running'

# Namespace the filesystem boundary to this task; never touch host /run or DM.
class Task::File
  WRONLY = ::File::WRONLY
  CREAT = ::File::CREAT
  EXCL = ::File::EXCL

  class OpenMarker
    def initialize(path)
      @path = path
    end
    def write(value)
      Task::File.write(@path, value)
    end
  end
  class BlockStat
    def blockdev?
      Task::File.block_node
    end
  end
  class ExecutableStat
    def executable?
      true
    end
  end

  class << self
    attr_accessor :mapped, :markers, :events, :block_node
    def join(*parts)
      ::File.join(*parts)
    end
    def exist?(path)
      markers.key?(path) || (path == '/dev/mapper/root-ssh-runtime' && mapped)
    end
    def symlink?(_path)
      false
    end
    def stat(path)
      return ExecutableStat.new if path == '/model/provider'
      raise 'unexpected stat path' unless path == '/dev/mapper/root-ssh-runtime' && mapped
      BlockStat.new
    end
    def file?(path)
      path == '/model/provider'
    end
    def chmod(mode, path)
      events << [:chmod, mode, path]
    end
    def open(path, flags, mode)
      expect(flags == WRONLY | CREAT | EXCL, 'readiness creation was not exclusive')
      expect(mode == 0o600, 'readiness was not private')
      raise Errno::EEXIST if markers.key?(path)
      markers[path] = ''
      yield OpenMarker.new(path)
    end
    def write(path, value)
      markers[path] = value
      events << [:ready, path]
      value.bytesize
    end
    def delete(path)
      raise 'deleting an unowned marker' unless markers.key?(path)
      markers.delete(path)
      events << [:retired, path]
    end
  end
end

class Task::FileUtils
  def self.mkdir_p(path)
    Task::File.events << [:mkdir, path]
  end
end

module Progress
  def self.ask(_prompt)
    raise 'headless LUKS attempted GUI passphrase input'
  end
  def self.update(_values); end
  def self.exec_with_message(_label)
    yield
  end
end

module System
  class CommandError < StandardError; end
  class CommandNotFound < CommandError; end
  class << self
    attr_accessor :provider_fails, :failures
  end
  def self.run(*args)
    Task::File.events << [:provider, args]
    raise CommandError.new('model provider failed') if provider_fails
    Task::File.mapped = true
  end
  def self.failure(code, *_args, **_keywords)
    failures << code
  end
end

class Task
  def sleep(_seconds)
    expect(File.markers['/run/mobile-luks-unlock/root-ssh-runtime.ready'] == "ready\n",
           'headless wait did not publish readiness before waiting')
    File.events << [:wait]
    File.mapped = true
  end
end

Task::File.mapped = false
Task::File.markers = {}
Task::File.events = []
Task::File.block_node = true
task = Tasks::Luks.new('/dev/test', 'root-ssh-runtime', { 'fallbackToPassword' => true })
task.run
expect(Task::File.events.include?([:wait]), 'headless task did not wait for a mapping')
expect(Task::File.markers.empty?, 'readiness survived successful mapping detection')
expect(Task::File.events.include?([:chmod, 0o700, '/run/mobile-luks-unlock']),
       'headless readiness directory was not private')
puts 'PASS headless LUKS waits for a real mapping and retires readiness'

Tasks::Luks.registry.clear
Task::File.mapped = false
Task::File.markers = { '/run/mobile-luks-unlock/root-ssh-runtime.ready' => 'unowned' }
Task::File.events = []
task = Tasks::Luks.new('/dev/test', 'root-ssh-runtime', {})
refused = false
begin
  task.run
rescue System::CommandError, Errno::EEXIST
  refused = true
end
expect(refused && Task::File.markers['/run/mobile-luks-unlock/root-ssh-runtime.ready'] == 'unowned',
       'headless wait overwrote or retired an unowned readiness marker')
puts 'PASS headless LUKS preserves unowned readiness'

Tasks::Luks.registry.clear
Task::File.mapped = true
Task::File.markers = {}
Task::File.events = []
task = Tasks::Luks.new('/dev/test', 'root-ssh-runtime', {})
refused = false
begin
  task.run
rescue System::CommandError
  refused = true
end
expect(refused && Task::File.markers.empty? && !Task::File.events.any? { |e| e.first == :ready },
       'headless wait admitted a pre-existing mapping')
puts 'PASS headless LUKS refuses pre-existing mapping'

Tasks::Luks.registry.clear
Task::File.mapped = false
Task::File.block_node = false
Task::File.markers = {}
Task::File.events = []
task = Tasks::Luks.new('/dev/test', 'root-ssh-runtime', {})
refused = false
begin
  task.run
rescue System::CommandError
  refused = true
end
expect(refused && Task::File.markers.empty?,
       'headless wait accepted a non-block node or leaked readiness after refusal')
puts 'PASS headless LUKS requires a block mapping and cleans failed readiness'

Configuration.data = {}
Tasks::Luks.registry.clear
task = Tasks::Luks.new('/dev/test', 'gui-default', {})
expect(task.dependencies.include?([:Task, Tasks::Splash]) &&
       !task.dependencies.include?([:Task, Tasks::DropbearSSHD]),
       'default GUI dependencies changed')
puts 'PASS GUI remains the default dependency path'

def reset_provider_case(fails)
  Tasks::Luks.registry.clear
  Configuration.data = {
    'luksPasswordInput' => 'ssh',
    'luksUnlockProviders' => {
      'root-ssh-runtime' => { 'command' => ['/model/provider', '--fixed'], 'mounts' => ['/backing'] },
    },
  }
  Task::File.mapped = false
  Task::File.block_node = true
  Task::File.markers = {}
  Task::File.events = []
  System.provider_fails = fails
  System.failures = []
end

reset_provider_case(false)
task = Tasks::Luks.new('/dev/test', 'root-ssh-runtime', { 'fallbackToPassword' => true })
expect(task.dependencies.include?([:Mount, '/backing']), 'provider mount prerequisite was lost')
task.run
expect(Task::File.events.include?([:provider, ['/model/provider', '--fixed', '/dev/test', 'root-ssh-runtime']]) &&
       !Task::File.events.any? { |e| e.first == :ready },
       'successful automatic unlock entered SSH password waiting')
puts 'PASS automatic provider retains mounts and runs before SSH password waiting'

reset_provider_case(true)
task = Tasks::Luks.new('/dev/test', 'root-ssh-runtime', { 'fallbackToPassword' => false })
task.run
expect(System.failures == ['CRYPTSETUP_PROVIDER_FAILED'] && Task::File.markers.empty? &&
       !Task::File.events.any? { |e| e.first == :ready },
       'disabled password fallback entered SSH readiness')
puts 'PASS disabled password fallback never publishes SSH readiness'

reset_provider_case(true)
task = Tasks::Luks.new('/dev/test', 'root-ssh-runtime', { 'fallbackToPassword' => true })
task.run
expect(Task::File.events.any? { |e| e.first == :wait } && Task::File.markers.empty? && System.failures.empty?,
       'enabled password fallback did not reach SSH waiting/retirement')
puts 'PASS enabled provider fallback reaches SSH mapping wait'
