# SPDX-License-Identifier: GPL-2.0-only
# No password fallback until the test loop has a verified RAM backing.
class Tasks::ShibaKeymintPrepare < SingletonTask
  SCRIPT = "/etc/boot/shiba-keymint-stage.sh"

  def initialize()
    add_dependency(:Task, Tasks::ShibaUsbReconnect.instance)
    add_dependency(:Task, Tasks::UDev.instance)
    add_dependency(:Devices, "/dev/loop0")
    add_dependency(:Devices, "/dev/sda")
    add_dependency(:Mount, "/run")
    add_dependency(:Task, Tasks::ProgressSocket.instance)
  end

  def run()
    raise "KeyMint trial requires PID 1" unless Process.pid == 1
    Progress.update({label: "Preparing the disposable KeyMint volume."})
    System.run("/bin/sh", SCRIPT, "prepare")
    log("Shiba KeyMint RAM volume ready")
  end
end

class Tasks::ShibaKeymintStage < SingletonTask
  def initialize()
    name = "shiba-km-ram"
    trial = Tasks::Luks.registry[name]
    providers = Configuration["luksUnlockProviders"]
    unless Configuration["shibaKeymintStage"]["enabled"] == true &&
        trial && trial.source == "/dev/loop0" && providers.keys == [name] &&
        providers[name]["command"] == ["/bin/sh", Tasks::ShibaKeymintPrepare::SCRIPT, "open"] &&
        Configuration["luksDevices"][name]["fallbackToPassword"] == true
      raise "Invalid disposable KeyMint volume policy"
    end
    trial.add_dependency(:Task, Tasks::ShibaKeymintPrepare.instance)
    add_dependency(:Task, trial)
    Tasks::ShibaPhysicalRoot.instance.add_dependency(:Task, self)
  end

  def run()
    raise "KeyMint trial requires PID 1" unless Process.pid == 1
    Progress.update({label: "Checking the disposable KeyMint volume."})
    System.run("/bin/sh", Tasks::ShibaKeymintPrepare::SCRIPT, "finish")
    log("Shiba KeyMint RAM volume removed")
    Progress.update({label: nil})
  end
end
