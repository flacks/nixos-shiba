#!/usr/bin/env perl
# SPDX-License-Identifier: GPL-2.0-only
# Read only the three Shiba side keys. Run under a logind power-key inhibitor.
use strict;
use warnings;

sub contents {
    my ($path) = @_;
    open my $file, '<', $path or die "Cannot open $path\n";
    local $/;
    return scalar <$file>;
}

sub capture {
    my ($events, $twice, $only) = @_;
    my $power_count = $twice ? 2 : 1;
    my %keys = (114 => 'Volume Down', 115 => 'Volume Up', 116 => 'Power');
    my (%pressed, %done);
    while ($only ? !$done{$only} : keys(%done) < 3 || $done{116} < $power_count || keys(%pressed)) {
        # arm64 struct input_event has two 64-bit time fields.
        my $size = sysread($events, my $event, 24);
        die "Short event\n" unless defined($size) && $size == 24;
        my ($type, $code, $value) = unpack('x16 S< S< l<', $event);
        die "Dropped events\n" if !$type && $code == 3;
        next unless $type == 1;
        die "Unexpected key\n" unless exists $keys{$code} && (!$only || $code == $only);
        next if $value == 2 && $pressed{$code};
        if ($value == 1 && !$pressed{$code}) {
            $pressed{$code} = 1;
            print "$keys{$code} pressed\n";
        } elsif ($value == 0 && delete $pressed{$code}) {
            ++$done{$code};
            print "$keys{$code} released\n";
        } else {
            die "Invalid key transition\n";
        }
    }
}

sub main {
    my $twice = @ARGV == 1 && $ARGV[0] eq '--power-twice';
    my %single = ('--power-only' => 116, '--volume-up-only' => 115);
    my $only = @ARGV == 1 ? $single{$ARGV[0]} : undef;
    die "Unexpected arguments\n" if @ARGV && !$twice && !$only;
    my $board = '/sys/firmware/devicetree/base';
    die "Unexpected board\n" unless contents("$board/compatible") eq "google,ZUMA SHIBA\0google,ZUMA\0";
    my $path = '/sys/devices/platform/gpio_keys';
    die "Missing gpio-keys driver\n" unless -d "/sys/bus/platform/drivers/gpio-keys/gpio_keys";
    my @events = glob("$path/input/input*/event*");
    die "Expected one side key device\n" unless @events == 1 && $events[0] =~ m{/(event[0-9]+)$};
    my $device = "/dev/input/$1";
    die "Missing input device\n" unless -c $device;
    my $locks = qx(busctl get-property org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager BlockInhibited);
    die "Inhibit power-key handling first\n" if $? || $locks !~ /[":]handle-power-key[":]/;
    open my $events, '<', $device or die "Cannot read side keys\n";
    $| = 1;
    my $label = !$only ? '' : $only == 116 ? 'Power' : 'Volume Up';
    print $only ? "$label capture ready\n" : "Ready for Volume Up, Volume Down and Power\n";
    print "Waiting for two separate Power presses and releases\n" if $twice;
    capture($events, $twice, $only);
    print $only ? "$label pressed and released\n" : "All three buttons pressed and released\n";
}

main() unless caller;
1;
