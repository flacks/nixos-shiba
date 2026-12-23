#!/usr/bin/env perl
# SPDX-License-Identifier: GPL-2.0-only
# Sample only channel 1 on the regular Pixel 8 diagnostic kernel.
use strict;
use warnings;

sub contents {
    my ($path) = @_;
    open my $file, '<', $path or die "Cannot open $path\n";
    local $/;
    return scalar <$file>;
}

die "Unexpected arguments\n" if @ARGV;
my $dt = '/sys/firmware/devicetree/base';
die "Unexpected board\n" unless contents("$dt/compatible") eq "google,ZUMA SHIBA\0google,ZUMA\0";
my $port = "$dt/pcie\@13120000";
die "Unexpected PCIe port\n" unless contents("$port/compatible") eq "samsung,exynos-pcie-rc\0"
    && contents("$port/pmu-offset") eq pack('N', 0x3ec8);
die "PHY test present\n" if -e '/sys/kernel/debug/shiba-wlan-phy';

# range builds regmap's position cache without reading the registers.
my $pmu = '/sys/kernel/debug/regmap/15460000.system-controller-pmu_regs';
my @offsets = qw(810 1220 1244 1520 1544 2a84 3b44 3eb0 3ec0 3ec8);
my $expected = join '', map { "$_-$_\n" } @offsets;
die "Unexpected register layout\n" unless contents("$pmu/range") eq $expected;
my $width = length("3ec8: 00000000\n");
my $offset = $#offsets * $width;
open my $regs, '<', "$pmu/registers" or die "Cannot open register map\n";
die "Unexpected permissions\n" unless ((stat $regs)[2] & 0777) == 0400;
for (1..2) {
    (sysseek($regs, $offset, 0) // -1) == $offset or die "Register seek failed\n";
    (sysread($regs, my $line, $width) // -1) == $width or die "Short register read\n";
    die "Unexpected register result\n" unless $line =~ /\A3ec8: (?!ffffffff)[0-9a-f]{8}\n\z/;
    print $line;
    sleep 1 if $_ == 1;
}
