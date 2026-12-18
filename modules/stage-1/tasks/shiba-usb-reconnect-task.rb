# SPDX-License-Identifier: GPL-2.0-only
# Never require a working USB link to reach local passphrase entry.
class Tasks::ShibaUsbReconnect < SingletonTask
  def initialize()
    add_dependency(:Task, Tasks::DropbearSSHD.instance)
    Tasks::ShibaPhysicalRoot.instance.add_dependency(:Task, self)
  end

  def run()
    return unless Configuration["shibaUsbReconnect"]["enabled"] == true
    System.run("timeout", "4", "/bin/sh", "/etc/boot/shiba-handheld-usb.sh", "early")
    log("Shiba USB reconnect armed")
  rescue => error
    log("Shiba USB reconnect unavailable (#{error.class}), continuing boot")
  end
end
