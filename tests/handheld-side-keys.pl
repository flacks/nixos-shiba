#!/usr/bin/env perl
# SPDX-License-Identifier: GPL-2.0-only
# Exercise arm64 evdev frames without an input device or logind.
use strict;
use warnings;
use File::Temp qw(tempfile);

require './tools/shiba-side-keys.pl';

sub check_capture {
    my ($mode, $error, @frames) = @_;
    my ($f, $path) = tempfile(UNLINK => 1);
    print $f map { pack('x16 S< S< l<', @$_) } @frames;
    seek($f, 0, 0) or die;
    my $result = '';
    open my $output, '>', \$result or die;
    {
        local *STDOUT = $output;
        eval { capture($f, $mode == 1, $mode > 1 ? $mode : undef) };
        die "Unexpected event result $@" unless $@ eq $error;
    }
    return $result;
}

sub check { return check_capture(0, @_); }

my @valid = ([1,115,1], [0,0,0], [1,115,2], [1,115,0], [1,114,1],
             [1,114,0], [1,116,1], [1,116,0]);
die unless check('', @valid) eq "Volume Up pressed\nVolume Up released\n" .
    "Volume Down pressed\nVolume Down released\nPower pressed\nPower released\n";
check("Short event\n", @valid[0..6]);
check("Short event\n", @valid[0..5], @valid[0..5]);
check("Dropped events\n", [0,3,0], @valid);
check("Unexpected key\n", [1,1,1], @valid);
check("Invalid key transition\n", [1,116,0], @valid);
check("Invalid key transition\n", [1,116,2], @valid);
check("Invalid key transition\n", [1,115,1], @valid);
# A held Power button reports repeats, never a second press and release.
check_capture(1, "Short event\n", @valid);
check_capture(1, "Short event\n", @valid[0..6], [1,116,2], [1,116,0]);
check_capture(1, "Short event\n", @valid, [1,116,1]);
check_capture(1, "Dropped events\n", @valid, [0,3,0]);
die unless check_capture(1, '', @valid, [1,116,1], [1,116,0]) eq
    check('', @valid) . "Power pressed\nPower released\n";
die unless check_capture(116, '', [1,116,1], [1,116,2], [1,116,0]) eq
    "Power pressed\nPower released\n";
check_capture(116, "Short event\n", [1,116,1]);
check_capture(116, "Unexpected key\n", @valid);
check_capture(116, "Dropped events\n", [1,116,1], [0,3,0]);
check_capture(116, "Invalid key transition\n", [1,116,0]);
die unless check_capture(115, '', @valid[0..3]) eq "Volume Up pressed\nVolume Up released\n";
check_capture(115, "Short event\n", [1,115,1]);
check_capture(115, "Unexpected key\n", [1,116,1]);
print "Side key press, release, repeat, single and double Power and incomplete sequence checks passed\n";
