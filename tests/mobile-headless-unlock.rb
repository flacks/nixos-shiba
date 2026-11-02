# Real command policy; model only the private readiness/device/executable FS.
def expect(condition, message)
  raise message unless condition
end

source = ARGV.fetch(0)
command_file = File.join(source, 'boot/luks-unlock/command.rb')
expect(File.file?(command_file), 'headless SSH unlock command is missing')
load command_file

class UnlockFiles
  class << self
    attr_accessor :ready_available, :mapper_occupied
  end
  def self.join(*parts)
    File.join(*parts)
  end
  class Executable
    def executable?
      true
    end
  end
  def self.file?(path)
    path == '/qualified/bin/cryptsetup' ||
      (path == '/run/mobile-luks-unlock/mobile-root.ready' && ready_available)
  end
  def self.exist?(path)
    file?(path) || (path == '/dev/mapper/mobile-root' && mapper_occupied)
  end
  def self.symlink?(_path)
    false
  end
  def self.read(path)
    raise 'unexpected read' unless path == '/run/mobile-luks-unlock/mobile-root.ready'
    "ready\n"
  end
  def self.stat(path)
    raise 'unexpected executable stat' unless path == '/qualified/bin/cryptsetup'
    Executable.new
  end
end
UnlockFiles.ready_available = true
UnlockFiles.mapper_occupied = false

config = {
  'luksPasswordInput' => 'ssh', 'ssh' => { 'enabled' => true },
  'luksDevices' => {
    'mobile-root' => { 'device' => '/run/initramfs/root/encrypted-root.luks',
                       'allowDiscards' => true, 'bypassWorkqueues' => true },
  },
}
command = HeadlessLuksUnlock.command(config, 'mobile-root', path: '/qualified/bin', files: UnlockFiles)
expect(command == ['/qualified/bin/cryptsetup', 'luksOpen',
                   '/run/initramfs/root/encrypted-root.luks', 'mobile-root',
                   '--allow-discards', '--perf-no_read_workqueue', '--perf-no_write_workqueue'],
       'SSH unlock did not delegate the configured source and flags as fixed argv')
puts 'PASS SSH unlock delegates configured mapping and flags with no password argument'

def refuse(message)
  begin
    yield
  rescue ArgumentError
    return
  end
  raise message
end

config['luksUnlockProviders'] = { 'mobile-root' => { 'command' => ['/automatic/provider'] } }
refuse('SSH command bypassed disabled password recovery') do
  HeadlessLuksUnlock.command(config, 'mobile-root', path: '/qualified/bin', files: UnlockFiles)
end
config.delete('luksUnlockProviders')
puts 'PASS SSH unlock respects automatic-provider password recovery policy'

bad = config.merge('luksPasswordInput' => 'gui')
refuse('SSH unlock command ran outside configured SSH password mode') do
  HeadlessLuksUnlock.command(bad, 'mobile-root', path: '/qualified/bin', files: UnlockFiles)
end
puts 'PASS SSH unlock requires configured SSH password input'

UnlockFiles.ready_available = false
refuse('SSH unlock ran before task prerequisites and readiness') do
  HeadlessLuksUnlock.command(config, 'mobile-root', path: '/qualified/bin', files: UnlockFiles)
end
UnlockFiles.ready_available = true
puts 'PASS SSH unlock requires task readiness'

class NoAccessFiles
  def self.method_missing(*_args)
    raise 'rejected target reached filesystem access'
  end
end
refuse('SSH unlock accepted an unsafe mapping name') do
  HeadlessLuksUnlock.command(config, '../escape', path: '/qualified/bin', files: NoAccessFiles)
end
puts 'PASS SSH unlock rejects unsafe targets before filesystem access'

UnlockFiles.mapper_occupied = true
refuse('SSH unlock admitted an occupied mapping') do
  HeadlessLuksUnlock.command(config, 'mobile-root', path: '/qualified/bin', files: UnlockFiles)
end
UnlockFiles.mapper_occupied = false
puts 'PASS SSH unlock refuses an occupied mapping'

class SpacedExecutableFiles
  def self.file?(path)
    path == '/path with spaces/cryptsetup' || UnlockFiles.file?(path)
  end
  def self.stat(path)
    path == '/path with spaces/cryptsetup' ? UnlockFiles::Executable.new : UnlockFiles.stat(path)
  end
  def self.method_missing(name, *args)
    UnlockFiles.public_send(name, *args)
  end
end
refuse('SSH unlock admitted a compiler-runtime shell-fallback executable path') do
  HeadlessLuksUnlock.command(config, 'mobile-root', path: '/path with spaces', files: SpacedExecutableFiles)
end
puts 'PASS SSH unlock excludes executable paths with shell-fallback whitespace'
