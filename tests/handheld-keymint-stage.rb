# SPDX-License-Identifier: GPL-2.0-only
# Use Mobile's real registry, scheduler and provider dispatch with fake hardware.
require "logger"
require "singleton"
require "fileutils"
$logger = Logger.new(nil)
init = File.join(ARGV.fetch(0), "boot/init")
require File.join(init, "lib/dependencies")
require File.join(init, "lib/task")
require File.join(init, "tasks/luks")
require_relative "../modules/stage-1/tasks/shiba-keymint-stage-task"

class Dependencies::Mount < Dependencies::Files; end
class Neighbour < SingletonTask
  def run; end
end
class Tasks::ShibaPhysicalRoot < Neighbour; end
class Tasks::ShibaUsbReconnect < Neighbour; end
class Tasks::DropbearSSHD < Neighbour; end
class Tasks::ProgressSocket < Neighbour; end
class Tasks::UDev < Neighbour; end
class Tasks::Splash < Neighbour; end

def log(_message); end
def Process.pid; 1; end
def FileUtils.mkdir_p(path)
  raise unless path == "/run/cryptsetup"
end
module Progress
  def self.update(_value); end
  def self.exec_with_message(_label)
    yield
  end
end
module System
  class CommandError < StandardError; end
  def self.run(*args)
    raise unless args.shift(2) == ["/bin/sh", Tasks::ShibaKeymintPrepare::SCRIPT]
    $events << args
    raise CommandError if args.first == $fail
  end
end

name = "shiba-km-ram"
device = { "device" => "/dev/loop0", "fallbackToPassword" => true }
provider = { "command" => ["/bin/sh", Tasks::ShibaKeymintPrepare::SCRIPT, "open"], "mounts" => [] }
Configuration = {
  "shibaKeymintStage" => { "enabled" => true },
  "luksDevices" => { name => device },
  "luksUnlockProviders" => { name => provider },
  "luksPasswordInput" => "gui-or-ssh",
}
trial = Tasks::Luks.new(device["device"], name, device)
def trial.wait_for_ssh_unlock
  $events << ["recovery"]
end
finish = Tasks::ShibaKeymintStage.instance
setup = Tasks::ShibaKeymintPrepare.instance
root = Tasks::ShibaPhysicalRoot.instance
# Satisfy the ordinary device, mount and target checks in this model.
[trial, setup].each do |task|
  task.dependencies.select! { |d| d.is_a?(Dependencies::Task) }
end
[Tasks::UDev, Tasks::Splash, Tasks::DropbearSSHD, Tasks::ProgressSocket].each do |task|
  task.instance._try_run_task
end
$events = []
raise if setup._try_run_task || trial._try_run_task || finish._try_run_task || root._try_run_task
Tasks::ShibaUsbReconnect.instance._try_run_task
raise if trial._try_run_task
raise unless setup._try_run_task
raise if finish._try_run_task || root._try_run_task
$fail = "open"
raise unless trial._try_run_task
raise unless $events == [["prepare"], ["open", "/dev/loop0", name], ["recovery"]]
raise if root._try_run_task
$fail = "finish"
begin
  finish._try_run_task
  raise "Unexpected success"
rescue System::CommandError
  raise if root._try_run_task
end
$fail = nil
raise unless finish._try_run_task && root._try_run_task
puts "Mobile provider invocation, recovery and physical-root ordering passed"
