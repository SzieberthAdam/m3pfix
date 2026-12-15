#!/bin/sh
# Test of the B13 crash-keeper rotation in the device's busybox sh, on a throwaway folder in /tmp.
C=/tmp/b13test
rm -rf $C; mkdir -p $C/20261211-094951-1637 $C/20261211-095001-1759 $C/20261211-095011-1830
printf 'x' > $C/.seq   # a damaged counter must not stop the keeper
for p in 101 102 103 104 105 106 107; do
    mkdir -p $C
    q=$(cat $C/.seq 2>/dev/null)
    case "$q" in ''|*[!0-9]*) q=0 ;; esac
    q=$((q + 1))
    echo $q > $C/.seq
    d=$C/$(printf %06d $q)-$(date +%Y%m%d-%H%M%S)-$p
    mkdir -p $d
    n=0
    for x in $(ls -1dr $C/[0-9][0-9][0-9][0-9][0-9][0-9]-* 2>/dev/null) \
             $(ls -1dr $C/[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-[0-9]* 2>/dev/null); do
        n=$((n + 1))
        [ $n -gt 5 ] && rm -rf $x
    done
    echo "after $p: $(ls $C | tr '\n' ' ')"
done
rm -rf $C
