# Actual owned/exited child, with only the watchdog clock modeled late.
class SingletonTask
  def add_dependency(*args); end
end
module Tasks
  class DropbearSSHD
    def self.instance; self; end
  end
  class ProgressSocket
    def self.instance; self; end
  end
end
module Configuration
  def self.[](name); nil; end
end
module ShibaWatchdog
  def self.milliseconds; 2000; end
end
load ARGV.fetch(0)
task = Tasks::RamRootDelivery.new
pid = Kernel.spawn('/run/current-system/sw/bin/true')
begin
  deadline = Process.clock_gettime(Process::CLOCK_MONOTONIC) + 2
  loop do
    stat = File.read("/proc/#{pid}/stat")
    break if stat[stat.rindex(') ') + 2..-1].split.first == 'Z'
    raise 'Fixture child did not exit' if Process.clock_gettime(Process::CLOCK_MONOTONIC) >= deadline
    sleep(0.001)
  end
  task.instance_variable_set(:@worker, pid)
  result = task.wait_worker(1000)
  raise 'Late successful helper was accepted' unless result == false && task.instance_variable_get(:@worker).nil?
  puts 'PASS late successful helper is refused after its exact child is reaped'
ensure
  begin
    Process.wait(pid)
  rescue Errno::ECHILD
  end
end
