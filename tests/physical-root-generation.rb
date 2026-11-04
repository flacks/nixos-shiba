# Exercise the real generation resolver on private files. Device and mount
# identities are modeled because these checks do not mount a host filesystem.
NATIVE = ENV['SHIBA_NATIVE_FIXTURE'] != nil
unless NATIVE
  require 'fileutils'
  require 'tmpdir'
end

if NATIVE
  TASK = SWITCH_ROOT = nil
  MODE = ENV['SHIBA_NATIVE_CASE']
else
  TASK, SWITCH_ROOT, MODE = ARGV
end
$fixture = NATIVE ? ENV['SHIBA_NATIVE_FIXTURE'] : Dir.mktmpdir('shiba-root-generation-', '/dev/shm')
GENERATION = '/nix/store/' + 'a' * 32 + '-nixos-system-shiba-test'
MAPPER_DEVICE = 253 * 256
PARTITION_MINOR = MODE == 'valid-high-minor' ? 65537 : 37
PARTITION_DEVICE = MODE == 'valid-high-minor' ? 268501761 : 66341

def mapped(path)
  return path if path.start_with?($fixture + '/')
  return $fixture + path if path == '/mnt' || path.start_with?('/mnt/', '/sys/', '/dev/')
  path
end

begin
  unless NATIVE
    files = {
      '/sys/class/block/dm-0/dm/name' => "mobile-root\n",
      '/sys/class/block/dm-0/dm/uuid' => MODE == 'linear-mapper' ? "LINEAR\n" : "CRYPT-LUKS2-" + 'b' * 32 + "-mobile-root\n",
      '/sys/class/block/sda35/dev' => MODE == 'bad-partition-number' ? "259:37\nextra\n" : "259:#{PARTITION_MINOR}\n",
      '/dev/mapper/mobile-root' => '', '/dev/dm-0' => '', '/dev/sda35' => '',
      '/mnt' + GENERATION + '/init' => '#!/bin/sh',
      '/mnt' + GENERATION + '/shiba-watchdog-handoff.json' => '{}',
    }
    files.each do |path, data|
      FileUtils.mkdir_p(File.dirname(mapped(path)))
      File.write(mapped(path), data)
      File.chmod(0555, mapped(path))
    end
    FileUtils.mkdir_p(mapped('/sys/class/block/dm-0/slaves/sda35'))
    if MODE == 'wrong-slave'
      FileUtils.mv(mapped('/sys/class/block/dm-0/slaves/sda35'), mapped('/sys/class/block/dm-0/slaves/sda34'))
    elsif MODE == 'extra-slave'
      FileUtils.mkdir_p(mapped('/sys/class/block/dm-0/slaves/sda34'))
    end
    FileUtils.mkdir_p(mapped('/dev/disk/by-partlabel'))
    File.symlink(MODE == 'wrong-label' ? '../../dm-0' : '../../sda35', mapped('/dev/disk/by-partlabel/nixos-root'))
    FileUtils.mkdir_p(mapped('/mnt/nix/var/nix/profiles'))
    File.symlink('system-1-link', mapped('/mnt/nix/var/nix/profiles/system'))
    File.symlink(GENERATION, mapped('/mnt/nix/var/nix/profiles/system-1-link'))
    File.chmod(0555, mapped('/mnt' + GENERATION))
    File.chmod(0755, mapped('/mnt' + GENERATION + '/init')) if MODE == 'writable-init'
    File.chmod(0444, mapped('/mnt' + GENERATION + '/init')) if MODE == 'nonexecutable-init'
    File.chmod(0644, mapped('/mnt' + GENERATION + '/shiba-watchdog-handoff.json')) if MODE == 'writable-marker'
  end
  $mapper_identity = File.stat(mapped('/dev/mapper/mobile-root'))
  $dm_identity = File.stat(mapped('/dev/dm-0'))
  $part_identity = File.stat(mapped('/dev/sda35'))
  $mount_identity = File.stat(mapped('/mnt'))

  class << File
    alias_method :real_read, :read
    def read(path, *args)
      if path == '/proc/mounts'
        type = MODE == 'wrong-filesystem' ? 'tmpfs' : 'ext4'
        options = MODE == 'read-only-mount' ? 'ro' : 'rw,noatime'
        return "/dev/mapper/mobile-root /mnt #{type} #{options} 0 0\n"
      end
      real_read(mapped(path), *args)
    end
    [:exist?, :symlink?, :file?, :directory?, :stat, :lstat, :realpath, :readlink].each do |name|
      alias_method "real_#{name}", name
      define_method(name) { |path| send("real_#{name}", mapped(path)) }
    end
  end
  class File::Stat
    alias_method :real_dev, :dev
    alias_method :real_rdev, :rdev
    alias_method :real_blockdev?, :blockdev?
    alias_method :real_uid, :uid
    def identity?(other); real_dev == other.real_dev && ino == other.ino; end
    def mapped_block?; [$mapper_identity, $dm_identity, $part_identity].any? { |item| identity?(item) }; end
    def blockdev?; mapped_block? || real_blockdev?; end
    def rdev
      return MAPPER_DEVICE + 1 if MODE == 'wrong-mapper' && identity?($dm_identity)
      return PARTITION_DEVICE + 1 if MODE == 'wrong-partition-node' && identity?($part_identity)
      identity?($part_identity) ? PARTITION_DEVICE : (mapped_block? ? MAPPER_DEVICE : real_rdev)
    end
    def dev
      return MAPPER_DEVICE + 1 if MODE == 'wrong-mount-device' && identity?($mount_identity)
      real_dev == $mount_identity.real_dev ? MAPPER_DEVICE : real_dev
    end
    def uid; NATIVE ? real_uid : 0; end
  end
  class << Dir
    alias_method :real_glob, :glob
    def glob(path, *args)
      real_glob(mapped(path), *args).map { |item| item.delete_prefix($fixture) }
    end
  end
  class SingletonTask
    def add_dependency(*args); end
  end
  module Tasks
    class UDev; def self.instance; self; end; end
    class DropbearSSHD; def self.instance; self; end; end
    class ProgressSocket; def self.instance; self; end; end
  end
  module Configuration
    def self.[](_name); nil; end
  end
  module ShibaWatchdog
    def self.enabled?; true; end
  end
  load SWITCH_ROOT
  load TASK
  task = Tasks::ShibaPhysicalRoot.new
  task.instance_variable_set(:@verified, MODE != 'unverified')
  selected = Tasks::SwitchRoot::NixOSGeneration.new('/nix/var/nix/profiles/system')
  refused = false
  begin
    raise 'Valid mounted physical-root generation was refused' unless task.verify_generation(selected) == true
  rescue => error
    raise error if ['valid', 'valid-high-minor'].include?(MODE)
    expected = {
      'unverified' => 'layout was not verified', 'linear-mapper' => 'not a LUKS2 mapping',
      'wrong-mapper' => 'mapping device differs', 'wrong-slave' => 'wrong backing device',
      'extra-slave' => 'wrong backing device', 'wrong-mount-device' => 'expected writable ext4 mount',
      'read-only-mount' => 'expected writable ext4 mount', 'wrong-filesystem' => 'expected writable ext4 mount',
      'writable-init' => 'Invalid mounted physical-root artifact', 'nonexecutable-init' => 'Invalid mounted physical-root artifact',
      'writable-marker' => 'Invalid mounted physical-root artifact',
      'wrong-partition-node' => 'partition device differs', 'wrong-label' => 'source device differs',
      'bad-partition-number' => 'Invalid physical-root partition device number',
    }.fetch(MODE)
    raise error unless error.to_s.include?(expected)
    refused = true
  end
  raise 'An invalid physical root was accepted' unless refused == !['valid', 'valid-high-minor'].include?(MODE)
  puts 'PASS physical-root generation ' + MODE
ensure
  FileUtils.chmod_R(0700, $fixture) if !NATIVE && $fixture && File.directory?($fixture)
  FileUtils.remove_entry($fixture) if !NATIVE && $fixture && File.directory?($fixture)
end
