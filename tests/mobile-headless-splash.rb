module Configuration
  class << self
    attr_accessor :data
    def [](key)
      data[key]
    end
  end
end
class SingletonTask
  def dependencies
    @dependencies ||= []
  end
  def add_dependency(*args)
    dependencies << args
  end
end
module Tasks
  class ProgressSocket
    def self.instance
      self
    end
  end
end
module System
  def self.spawn(*_args)
    raise 'headless Splash attempted a graphical process'
  end
end
load File.join(ARGV.fetch(0), 'boot/init/tasks/splash.rb')
Configuration.data = { 'luksPasswordInput' => 'ssh' }
task = Tasks::Splash.new
raise 'headless Splash still requires Graphics' if task.dependencies.include?([:Target, :Graphics])
task.run
Configuration.data = {}
task = Tasks::Splash.new
raise 'default Splash lost Graphics' unless task.dependencies.include?([:Target, :Graphics])
puts 'PASS Splash skips graphical work only in explicit SSH password mode'
