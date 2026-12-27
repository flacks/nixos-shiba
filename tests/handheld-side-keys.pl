#!/usr/bin/env perl
# SPDX-License-Identifier: GPL-2.0-only
# Exercise arm64 evdev frames without an input device or logind.
use strict;
use warnings;
use File::Temp qw(tempfile);

require './tools/shiba-side-keys.pl';

sub check {
    my ($error, @frames) = @_;
    my ($f, $path) = tempfile(UNLINK => 1);
    print $f map { pack('x16 S< S< l<', @$_) } @frames;
    seek($f, 0, 0) or die;
    my $result = '';
    open my $output, '>', \$result or die;
    {
        local *STDOUT = $output;
        eval { capture($f) };
        die "Unexpected event result $@" unless $@ eq $error;
    }
    return $result;
}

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
print "Side key press, release, repeat and incomplete sequence checks passed\n";
