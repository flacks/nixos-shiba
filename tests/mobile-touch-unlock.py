"""Check cancellation, the shared opener, and actual process locking."""
import argparse
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
parser.add_argument("ruby", type=Path)
args = parser.parse_args()
source = args.source.resolve()

ruby = r'''
module ShibaWatchdog
  def self.tick; end
end
load File.join(ARGV[0], "boot/init/lib/progress.rb")
module Progress
  def self.send_state; end
  def self.sleep(seconds); end
  def self.each_replies
    raise "polled the GUI after SSH completed"
  end
end
raise "SSH completion did not cancel the prompt" unless
  Progress.ask("Passphrase", cancel: -> { true }).nil?
raise "canceled prompt remained active" if Progress.get(:command)

load File.join(ARGV[0], "boot/luks-unlock/command.rb")
files = Object.new
def files.join(*parts); File.join(*parts); end
def files.exist?(path); file?(path); end
def files.symlink?(path); false; end
def files.file?(path)
  ["/run/mobile-luks-unlock/mobile-root.ready", "/bin/cryptsetup"].include?(path)
end
def files.read(path); "ready\n"; end
def files.stat(path); Struct.new(:executable?).new(true); end
config = {
  "luksPasswordInput" => "gui-or-ssh",
  "ssh" => { "enabled" => true },
  "luksDevices" => { "mobile-root" => { "device" => "/dev/test" } },
}
expected = ["/bin/mobile-luks-open-locked", "mobile-root",
            "/bin/cryptsetup", "luksOpen", "/dev/test", "mobile-root"]
actual = HeadlessLuksUnlock.command(config, "mobile-root", path: "/bin", files: files)
raise "SSH used the wrong opener" unless actual == expected

Configuration = config
class Task
  def add_dependency(*parts); end
  module File
    WRONLY = ::File::WRONLY
    CREAT = ::File::CREAT
    EXCL = ::File::EXCL
    class << self
      attr_accessor :ready, :mapped
      def join(*parts); ::File.join(*parts); end
      def exist?(path); path.end_with?(".ready") ? ready : mapped; end
      def symlink?(path); false; end
      def stat(path); Struct.new(:blockdev?).new(mapped); end
      def chmod(mode, path); end
      def open(path, flags, mode)
        raise "readiness lacked exclusive creation" unless flags == WRONLY | CREAT | EXCL && mode == 0o600
        self.ready = true
        marker = Object.new
        def marker.write(value); value.bytesize; end
        yield marker
      end
      def delete(path); self.ready = false; end
    end
  end
  module FileUtils
    def self.mkdir_p(path); end
  end
end
module Tasks
  class Dependency
    def self.instance; self; end
  end
  UDev = DropbearSSHD = ProgressSocket = Splash = Dependency
end
module System
  class CommandError < StandardError; end
  def self.run_with_input(value, *args)
    raise "typed value was lost" unless value == "fixture"
    expected = ["/bin/mobile-luks-open-locked", "mobile-root",
                "cryptsetup", "luksOpen", "/dev/test", "mobile-root", "--key-file=-"]
    raise "GUI used the wrong opener" unless args == expected
    Task::File.mapped = true
  end
end
module Progress
  def self.ask(placeholder, cancel:)
    raise "GUI opened before readiness" unless Task::File.ready
    raise "GUI canceled before mapping open" if cancel.call
    "fixture"
  end
end
load File.join(ARGV[0], "boot/init/tasks/luks.rb")
Tasks::Luks.new("/dev/test", "mobile-root", {}).run
raise "GUI unlock did not retire readiness" unless Task::File.mapped && !Task::File.ready

# Exercise the standard Mobile NixOS provider contract without a device,
# enrollment, real key or real cryptsetup. Keep it disabled on the phone.
module System
  class CommandNotFound < CommandError; end
  class << self
    attr_accessor :result, :calls, :failure_code
    def run(*argv)
      raise "unexpected provider invocation" unless
        argv == ["/fixture/provider", "--test", "/dev/test", "mobile-root"]
      raise "provider raced the prompt" if Task::File.ready
      self.calls += 1
      raise CommandError if result == :failed
      Task::File.mapped = true if result == :ok
    end
    def failure(code, *args); self.failure_code = code; end
  end
end
class Task
  module File
    def self.file?(path); path == "/fixture/provider" && System.result != :absent; end
    def self.stat(path)
      Struct.new(:blockdev?, :executable?).new(mapped, file?(path))
    end
  end
end
module Progress
  def self.exec_with_message(message); yield; end
  def self.update(message); end
  def self.ask(placeholder, cancel:)
    raise "recovery not ready" unless Task::File.ready && !cancel.call
    $asked += 1
    "fixture"
  end
end
Configuration["luksUnlockProviders"] = {
  "mobile-root" => {"command" => ["/fixture/provider", "--test"], "mounts" => []}
}
[:ok, :failed, :no_mapping, :absent].product([true, false]).each do |result, fallback|
  Tasks::Luks.registry.clear
  Task::File.mapped = Task::File.ready = false
  System.result, System.calls, System.failure_code = result, 0, nil
  $asked = 0
  Tasks::Luks.new("/dev/test", "mobile-root", {"fallbackToPassword" => fallback}).run
  raise "provider count" unless System.calls == (result == :absent ? 0 : 1)
  raise "prompt count" unless $asked == (result != :ok && fallback ? 1 : 0)
  raise "readiness leak" if Task::File.ready
  raise "mapping result" unless Task::File.mapped == (result == :ok || fallback)
  expected = result != :ok && !fallback ? "CRYPTSETUP_PROVIDER_FAILED" : nil
  raise "incorrect failure" unless System.failure_code == expected
end
puts "Passed eight simulated provider and passphrase fallback cases"
'''
subprocess.run([str(args.ruby), "-e", ruby, str(source)], check=True)

with tempfile.TemporaryDirectory(prefix="shiba-luks-lock-") as temp:
    root = Path(temp)
    ready = root / "mobile-root.ready"
    ready.write_text("ready\n")
    wrapper = root / "open"
    wrapper.write_text(
        (source / "boot/luks-unlock/locked-open.sh").read_text()
        .replace("/run/mobile-luks-unlock/", str(root) + "/")
        .replace("/dev/mapper/", str(root / "mapper") + "/")
    )
    crypt = root / "cryptsetup"
    crypt.write_text("#!/bin/sh\necho acquired\nIFS= read -r value\ntest \"$value\" = fixture\n")
    crypt.chmod(0o700)
    command = ["/bin/sh", str(wrapper), "mobile-root", str(crypt)]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True) as owner:
        assert owner.stdout.readline().strip() == "acquired", owner.stderr.read()
        second = subprocess.run(command, input="fixture\n", capture_output=True,
                                text=True, timeout=3)
        assert second.returncode == 75 and not second.stdout
        stdout, stderr = owner.communicate("fixture\n", timeout=3)
        assert owner.returncode == 0 and "fixture" not in stdout + stderr
    after = subprocess.run(command, input="fixture\n", capture_output=True,
                           text=True, timeout=3)
    assert after.returncode == 0 and after.stdout.strip() == "acquired"
    ready.unlink()
    gone = subprocess.run(command, input="fixture\n", capture_output=True,
                          text=True, timeout=3)
    assert gone.returncode != 0 and not gone.stdout

print("Touch unlock cancellation, GUI and SSH argv, lock contention, and readiness passed")
