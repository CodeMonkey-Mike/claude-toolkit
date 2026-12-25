#!/usr/bin/perl
# Drives set-claude-token.sh through a real terminal (a Cygwin/MSYS pty, the layer Git Bash's mintty uses), with a
# fake gh, the way a person would: paste, wait, press Enter. Written by the 2026-12-11 review that found a pasted
# line without its Enter could outlive the script and reach the shell; pipes can't show that.
#
#   perl ptydrive.pl <scenario> <set-claude-token.sh> <fake-gh-folder> <scratch-folder>     (MSYS paths)
#
# Line breaks and Enter are sent as \r, as mintty does. After the script ends, the same terminal's next reader runs
# `read -e` (readline, like the shell): whatever the script left in the terminal goes to it. Prints the terminal's
# output with every piece of the made-up token replaced by "<SECRET n chars>", then what the fake gh saved.
use strict;
use warnings;
use POSIX qw(setsid);
use Fcntl;
use IO::Select;
use Time::HiRes qw(sleep time);

my ($scenario, $script, $bindir, $scratch) = @ARGV;
my $T = "sk-ant-oat01-" . ("Ab3_-" x 19);
die "token length" unless length($T) == 108;
my ($l1, $l2) = (substr($T, 0, 79), "  " . substr($T, 79));   # wrapped at 80 columns, second line indented

# name => [repos, [[wait for, seconds to wait first, bytes to send], ...]]; wait for: 0 nothing, 1 the prompt,
# 2 the fake gh's first call (the script is running and has hidden input, but hasn't asked for the token yet),
# 3 the script's end (a fixed wait was too short on a busy PC, 2026-12-24: the script's own clean-up took the Enter)
my %steps = (
  normal        => ["me/one", [[1, 0.3, "$l1\r$l2"], [0, 0.8, "\r"], [3, 0.5, "\r"]]],
  label_first   => ["me/one", [[1, 0.3, "Your OAuth token (valid for 1 year):\r$l1\r$l2"], [0, 1.5, "\r"]]],
  label_noenter => ["me/one", [[1, 0.3, "Your OAuth token (valid for 1 year):\r$l1\r$l2"], [0, 3.0, ""]]],
  repaste       => ["me/one", [[1, 0.3, "$l1\r$l2"], [0, 1.0, "$l1\r$l2"], [0, 1.5, "\r"]]],
  early_fail    => ["me/one me/missing", [[2, 0.3, $T], [3, 0.5, "\r"]]],   # during 2 s checks; Enter after the end
  ctrlc_twice   => ["me/one", [[1, 0.3, "\x03"], [0, 0.15, "\x03"], [0, 1.5, "typed-after\r"]]],
);
my $s = $steps{$scenario} or die "unknown scenario $scenario";
my ($repos, $plan) = @$s;

sub ptys { opendir(my $d, "/dev") or die; my @p = grep { /^pty\d+$/ } readdir($d); closedir $d; @p }
my %before = map { $_ => 1 } ptys();
sysopen(my $m, "/dev/ptmx", O_RDWR) or die "ptmx: $!";
my @new = grep { !$before{$_} } ptys();
die "pty not found: @new" unless @new == 1;
my $slave = "/dev/$new[0]";

$ENV{PATH} = "$bindir:/usr/bin";
$ENV{FAKE_GH_LOG} = "$scratch/pty-gh.log";
$ENV{FAKE_GH_ARGS} = "$scratch/pty-gh-args.log";
$ENV{FAKE_GH_STARTED} = "$scratch/gh-started";
unlink "$scratch/pty-gh.log", "$scratch/gh-started";

my $pid = fork();
die "fork: $!" unless defined $pid;
if ($pid == 0) {
  setsid();
  close STDIN; close STDOUT; close STDERR;
  open(STDIN, "<", $slave) or die; open(STDOUT, ">", $slave) or die; open(STDERR, ">&", \*STDOUT) or die;
  exec "/usr/bin/bash", "-c",
    'bash "$0" $1; echo "[script exit $?]"; IFS= read -e -r x; printf "[NEXT READER GOT: %s]\n" "$x"',
    $script, $repos;
  die "exec: $!";
}

my $sel = IO::Select->new($m);
my $out = "";
sub pump { my ($secs) = @_; my $end = time + $secs;
  while ((my $left = $end - time) > 0) {
    if ($sel->can_read($left)) { my $n = sysread($m, my $buf, 4096); last unless $n; $out .= $buf; }
  } }
for my $step (@$plan) {
  my ($wait_for, $delay, $bytes) = @$step;
  my $end = time + 20;
  pump(0.1) while ($wait_for == 1 && $out !~ /Paste the token now/ && time < $end);
  pump(0.1) while ($wait_for == 2 && !-e "$scratch/gh-started" && time < $end);
  pump(0.1) while ($wait_for == 3 && $out !~ /\[script exit/ && time < $end);
  pump($delay);
  syswrite($m, $bytes) if length $bytes;
}
pump(4);
kill 'TERM', $pid; waitpid($pid, 0);

(my $shown = $out) =~ s/([A-Za-z0-9_-]*Ab3_[A-Za-z0-9_-]*)/"<SECRET " . length($1) . " chars>"/ge;
$shown =~ s/\r//g;
print "=== $scenario\n", join("\n", map { "  | $_" } split /\n/, $shown), "\n";
print "=== saved\n", (-e "$scratch/pty-gh.log" ? do { local $/; open(my $f, "<", "$scratch/pty-gh.log"); <$f> } : "");
