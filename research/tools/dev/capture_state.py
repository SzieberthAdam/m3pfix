"""Capture the M3 Pro's state over ADB after a freeze or a restart (research/investigations/B4.md, B6.md).

Usage: python -E -P capture_state.py <out dir> [--gdb]

Read-only, except that --gdb attaches the device's own gdb to the player for a moment (the player is
paused while gdb prints the backtraces, then continues). Writes into <out dir>/<time>/:
- state.txt: uptime, load, memory, processes, the player's threads with their names, states and the
  kernel function each one waits in (wchan: futex_wait points to a lock or condition wait, mmc or
  exfat to SD I/O, poll to a healthy idle thread);
- app.log.tail, kernel.log.tail, dmesg.txt, APP EXIT lines (player restarts and their exit codes);
- crash/: the sets the m3pfix crash keeper saved in /data/userfs/m3pfix_crash;
- gdb.txt with --gdb: `thread apply all bt` (function names come from player.symbol in firmware/rootfs/out).
Needs adb on PATH; in Git Bash run with MSYS_NO_PATHCONV=1.
"""
import datetime, os, subprocess, sys

CR, LF = chr(13), chr(10)

SH = r'''
echo "== uptime"; cat /proc/uptime; cat /proc/loadavg
echo "== meminfo"; head -n 8 /proc/meminfo
echo "== ps"; ps
P=$(pidof player)
echo "== player pid: $P"
if [ -n "$P" ]; then
  grep -E "State|Threads|VmRSS|VmPeak" /proc/$P/status
  for t in /proc/$P/task/*; do
    echo "$(basename $t) $(cat $t/comm 2>/dev/null) state=$(cut -d' ' -f3 $t/stat) wchan=$(cat $t/wchan 2>/dev/null)"
  done
fi
echo "== APP EXIT"; grep -n "APP EXIT" /data/userfs/app.log | tail -n 20
'''


def adb(*args, **kw):
    r = subprocess.run(['adb', *args], capture_output=True, **kw)   # bytes: adb sends CR CR LF
    r.stdout = r.stdout.decode('utf-8', 'replace').replace(CR, '')
    return r


def save(path, text):
    with open(path, 'w', encoding='utf-8', newline=LF) as f:
        f.write(text)


def main():
    out = os.path.join(sys.argv[1], datetime.datetime.now().strftime('%Y%m%d-%H%M%S'))
    os.makedirs(os.path.join(out, 'crash'), exist_ok=True)
    save(os.path.join(out, 'state.txt'), adb('shell', SH).stdout)
    for name, cmd in (('app.log.tail', 'tail -n 600 /data/userfs/app.log'),
                      ('kernel.log.tail', 'tail -c 131072 /data/kernel.log'),
                      ('dmesg.txt', 'dmesg')):
        save(os.path.join(out, name), adb('shell', cmd).stdout)
    sets = adb('shell', 'ls -1 /data/userfs/m3pfix_crash 2>/dev/null').stdout.split()
    for s in sets:
        adb('pull', f'/data/userfs/m3pfix_crash/{s}', os.path.join(out, 'crash', s))
    if '--gdb' in sys.argv:
        g = adb('shell', '/usr/project/bin/gdb -p $(pidof player) -batch -ex "thread apply all bt" 2>&1', timeout=120)
        save(os.path.join(out, 'gdb.txt'), g.stdout)
    print('wrote', out, f'({len(sets)} crash sets)')


if __name__ == '__main__':
    main()
