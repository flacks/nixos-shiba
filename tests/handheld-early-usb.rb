# SPDX-License-Identifier: GPL-2.0-only
# Run the task with the Mobile NixOS scheduler and simulated neighbours.
require "logger"
require "singleton"
$logger = Logger.new(nil)
require File.join(ARGV.fetch(0), "boot/init/lib/dependencies")
require File.join(ARGV.fetch(0), "boot/init/lib/task")

class Tasks::DropbearSSHD < SingletonTask
  def run; end
end

class Tasks::ShibaPhysicalRoot < SingletonTask
  def run; end
end

Configuration = { "shibaUsbReconnect" => { "enabled" => true } }
module System
  def self.run(*args)
    $command = args
    raise "no carrier" if $fail
  end
end

def log(message)
  $message = message
end

require_relative "../modules/stage-1/tasks/shiba-usb-reconnect-task"
early = Tasks::ShibaUsbReconnect.instance
root = Tasks::ShibaPhysicalRoot.instance
raise if early.dependencies_fulfilled? || root.dependencies_fulfilled?
Tasks::DropbearSSHD.instance._try_run_task
raise unless early.dependencies_fulfilled? && !root.dependencies_fulfilled?
$fail = true
raise unless early._try_run_task && root.dependencies_fulfilled?
raise unless $command == ["timeout", "4", "/bin/sh", "/etc/boot/shiba-handheld-usb.sh", "early"]
raise unless $message.include?("continuing boot")
$fail = false
early.run
raise unless $message.include?("armed")
puts "Stage 1 USB task ordering and local unlock fallback verified"
