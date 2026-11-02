require 'shellwords'
require 'json'

def expect(value, message)
  raise message unless value
end

module Configuration
  def self.[](_key); { 'fail' => { 'delay' => 0 } }; end
end
class TestLogger
  def method_missing(*_args); end
end
$logger = TestLogger.new
module ShibaWatchdog
  class Stopped < StandardError; end
  class << self
    attr_accessor :ticks
    def enabled?; true; end
    def tick; self.ticks += 1; end
    def fail_stop; raise Stopped; end
  end
end
module Progress
  def self.send_state; end
  def self.kill; raise 'fatal path reached UI before stopping watchdog ownership'; end
end
ShibaWatchdog.ticks = 0
load File.join(ARGV.fetch(0), 'boot/init/lib/system.rb')
sleep_program = System.which('sleep')
shell_program = System.which('sh')
expect(sleep_program && shell_program, 'host fixture programs missing')

before = ShibaWatchdog.ticks
System.run(sleep_program, '0.25')
expect(ShibaWatchdog.ticks - before >= 2, 'synchronous command blocked watchdog owner')
puts 'PASS actual System.run yields to watchdog while its child runs'

before = ShibaWatchdog.ticks
System.run_with_input('public fixture', shell_program, '-c', 'read -r input; sleep 0.25; test "$input" = "public fixture"')
expect(ShibaWatchdog.ticks - before >= 2, 'stdin command blocked watchdog owner')
puts 'PASS actual stdin child wait yields without changing byte input'

before = ShibaWatchdog.ticks
System.run_long_running(sleep_program, '0.25')
expect(ShibaWatchdog.ticks - before >= 2, 'progress child blocked watchdog owner')
puts 'PASS actual progress child wait yields to watchdog'

stopped = false
begin
  System.failure('TEST', 'Test fixture', 'public fixture', delay: 0)
rescue ShibaWatchdog::Stopped
  stopped = true
end
expect(stopped, 'fatal stage1 path did not retain failed watchdog ownership')
puts 'PASS fatal stage1 path stops ownership before GUI or exec'

class TestLogger
  def method_missing(*_args); raise IOError.new('modeled broken output'); end
end
stopped=false
begin
  System.failure('TEST', 'Test output failure', 'public fixture', delay: 0)
rescue ShibaWatchdog::Stopped
  stopped=true
rescue IOError
end
expect(stopped,'fallible output bypassed watchdog stop/park')
puts 'PASS fatal output failure cannot bypass ownership stop'
