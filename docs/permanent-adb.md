# Permanent ADB (the m3pfix boot script)

| | |
| --- | --- |
| m3pfix switch | "Permanent ADB: ON / off" in the player panel (`pp_set_permanent_adb`, jobs `JOB_ADB_ON` / `JOB_ADB_OFF`) |
| Changes | Creates or deletes `/etc/init.d/S89m3pfix_adb` |
| Takes effect | At the next boot; nothing is started at once |
| Undo | "Permanent ADB: ON (click to turn off)" deletes the script; after the next boot ADB needs the 10-tap trick again |
| Device status | In use on the owner's player (MD5 `fbdaddf64b6381c3e2538f99479f2b47`, 2026-12-15); a numbered crash set has not been seen yet |
| Sources | [`src/player_patch.c`](../src/player_patch.c) (`ADB_BOOT_SCRIPT`, `pp_set_permanent_adb`), [`research/investigations/N2.md`](../research/investigations/N2.md), [`research/investigations/B6.md`](../research/investigations/B6.md), [`research/investigations/F13.md`](../research/investigations/F13.md) |

## Why

The M3 Pro switches ADB on only through a hidden gesture (Settings → About, tap the SD card row ten times), and forgets it at every boot.
The player also switches the USB gadget to other functions in normal use (the file-transfer screen, unplugging, the Bluetooth receiver window), which drops ADB.
Permanent ADB makes the device reachable for m3pfix and for debugging at any time, without touching a factory file.

## How the boot runs

`/etc/init.d/rcS` (factory) mounts the filesystems, mounts `/data`, and then runs every `/etc/init.d/S??*` in name order, each as its own process, waiting for each one (`$i start`).
The factory scripts are `S10mdev`, `S15boot.sysctl`, `S20urandom`, `S40network`, `S50flog`, `S60flogDaemon`, `S90adb`, `S90dlog`, `S90misc` and `S95logging`.
`S90adb` starts `/usr/project/bin/play.sh`, which starts `player_daemon`, which starts and restarts the `player`.
`S89m3pfix_adb` therefore runs before the player exists; its loops are put in the background, so the boot goes on at once.
A failure in the script cannot stop the boot: `rcS` ignores the exit status, and the script ends with `exit 0`.

## What the script does

### 1. ADB on

It writes the same sequence the player's own ADB switch writes to the Android USB gadget (`/sys/class/android_usb/android0`): `enable` 0, vendor id `18d1`, product id `d002`, `functions` `adb`, `enable` 1.
If the gadget directory does not exist, the script exits.

### 2. Font guard (F13)

Only active while `/etc/MiniGUI.cfg` points `fontfile0` at the custom font `/data/m3pfix_font.ttf` (see [Player font](font.md)).
It runs before the player starts, synchronously.

- If the MD5 of `/data/m3pfix_font.ttf` differs from the one stored in `/data/m3pfix_font.ttf.md5` (or either file is missing), it points `fontfile0` back at `/usr/share/minigui/res/font/msyh.ttf`.
- While the font is on trial (`/data/m3pfix_font.boots` exists), it counts the boot; at the fourth boot on trial it points back at the factory font.
- `font_factory` is a `sed -i` on `/etc/MiniGUI.cfg` that rewrites the `fontfile0=` line, then deletes the trial file and syncs.

### 3. ADB watcher (N2, "Proposed fix" 2)

A background loop reads `enable` every second.
When it has read `0` three times in a row, it runs the ADB sequence again.
The player's own switch sequences take milliseconds, so the watcher never interferes with them; it acts only when the player has left USB off (after the file-transfer screen, an unplug, the Bluetooth receiver).
With the N2 mod on, the file-transfer mode itself keeps ADB (`mass_storage,adb`), so the watcher has nothing to do there.

### 4. Crash keeper (B6) and the end of a font trial

A second background loop reads `pidof player` every five seconds.

- When the process id changes (the player was restarted by `player_daemon`, which happens after a crash), it saves the end of the logs into `/data/userfs/m3pfix_crash/<number>-<date>-<pid>/`: the last 400 lines of `/data/userfs/app.log.1` and `/data/userfs/app.log` together (with [B14](mods/B14.md) the player keeps its previous log megabyte as `app.log.1`, so the 400 lines reach across a rotation), the last 64 KiB of `/data/kernel.log` and `dmesg`.
The number is a six-digit sequence number kept in `/data/userfs/m3pfix_crash/.seq`, one higher for each set.
Only the five sets with the highest numbers are kept; sets named by date only count as older than every numbered set and go first.
The sets are ordered by number, not by date (B13), because the clock restarts from 2020-01-01 at every boot: a new set named by its date would sort before the older ones and be deleted at once.
- It counts the restarts in this boot; at the third restart, while a font is on trial, it puts the factory font back (the next start of the player uses it).
- When the same process id has been seen twelve times in a row (one minute), the trial ends: `/data/m3pfix_font.boots` is deleted, and the custom font counts as proven.

## The script

Exactly as m3pfix writes it (generated from `ADB_BOOT_SCRIPT`):

<!-- generated:script -->

```sh
#!/bin/sh
# Installed by m3pfix: turn USB ADB on at every boot, and again whenever the player switches USB off.
# To undo, delete this file (or use m3pfix). The factory scripts are unchanged.
case "$1" in
  start)
    G=/sys/class/android_usb/android0
    [ -d $G ] || exit 0
    adb_on() {
        echo 0 > $G/enable
        echo 18d1 > $G/idVendor
        echo d002 > $G/idProduct
        echo adb > $G/functions
        echo 1 > $G/enable
    }
    adb_on
    # font guard (F13): a custom font from m3pfix is proven once the player has run on it for a minute
    # (the crash keeper then deletes $B). Until then: a missing or damaged font file, a fourth boot, or a
    # third player restart puts the factory font back. This part runs before S90adb starts the player.
    CF=/etc/MiniGUI.cfg
    FF=/usr/share/minigui/res/font/msyh.ttf
    U=/data/m3pfix_font.ttf
    B=/data/m3pfix_font.boots
    font_factory() {
        sed -i "s|^fontfile0=.*|fontfile0=$FF|" $CF
        rm -f $B
        sync
    }
    if grep -q "^fontfile0=$U" $CF; then
        if [ "$(md5sum $U 2>/dev/null | cut -d' ' -f1)" != "$(cat $U.md5 2>/dev/null)" ]; then
            font_factory
        elif [ -f $B ]; then
            b=$(($(cat $B) + 1))
            if [ $b -gt 3 ]; then font_factory; else echo $b > $B; sync; fi
        fi
    fi
    (
        n=0
        while sleep 1; do
            if [ "$(cat $G/enable)" = "0" ]; then
                n=$((n + 1))
                [ $n -ge 3 ] && { adb_on; n=0; }
            else
                n=0
            fi
        done
    ) </dev/null >/dev/null 2>&1 &
    # crash keeper (research/investigations/B6.md): when player_daemon restarts the player, keep the
    # end of the logs from that moment; the 5 newest sets stay in /data/userfs/m3pfix_crash
    (
        C=/data/userfs/m3pfix_crash
        last=
        same=0
        r=0
        while sleep 5; do
            p=$(pidof player)
            if [ -n "$p" ] && [ "$p" = "$last" ]; then
                same=$((same + 1))
                [ $same -eq 12 ] && [ -f $B ] && { rm -f $B; sync; }
            fi
            if [ -n "$last" ] && [ -n "$p" ] && [ "$p" != "$last" ]; then
                same=0
                r=$((r + 1))
                [ $r -ge 3 ] && [ -f $B ] && font_factory
                # B13: the clock restarts from 2020 at every boot, so the sets are ordered by a
                # sequence number, not by date; sets named by date only (before B13) count as oldest
                mkdir -p $C
                q=$(cat $C/.seq 2>/dev/null)
                case "$q" in ''|*[!0-9]*) q=0 ;; esac
                q=$((q + 1))
                echo $q > $C/.seq
                d=$C/$(printf %06d $q)-$(date +%Y%m%d-%H%M%S)-$p
                mkdir -p $d
                cat /data/userfs/app.log.1 /data/userfs/app.log 2>/dev/null | tail -n 400 > $d/app.log
                tail -c 65536 /data/kernel.log > $d/kernel.log
                dmesg > $d/dmesg.txt
                n=0
                for x in $(ls -1dr $C/[0-9][0-9][0-9][0-9][0-9][0-9]-* 2>/dev/null) \
                         $(ls -1dr $C/[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-[0-9]* 2>/dev/null); do
                    n=$((n + 1))
                    [ $n -gt 5 ] && rm -rf $x
                done
                sync
            fi
            [ -n "$p" ] && last=$p
        done
    ) </dev/null >/dev/null 2>&1 &
    ;;
esac
exit 0
```

<!-- /generated:script -->

## How m3pfix installs and removes it

Turning it on (`pp_set_permanent_adb(true)`):

1. The script is pushed to `/tmp/m3pfix_adb`.
2. On the device: its MD5 must match the one computed on the PC; it is copied to `/etc/init.d/.m3pfix_adb.new` (a hidden name that `S??*` does not match, so a half-written file is never run), made executable (755) and synced.
3. The copy's MD5 is checked, then it is renamed to `/etc/init.d/S89m3pfix_adb`, synced, and checked again.
4. The temporary files are deleted; m3pfix reports success only if the device printed `DONE`.

Turning it off deletes the script, syncs and checks that it is gone.

Reading the state: "Read player" looks for `/etc/init.d/S89m3pfix_adb`.
It also compares the MD5 of the installed script with the script this m3pfix writes; when they differ, the log and the switch row say "On, with a different boot script", and switching it off and on writes the one of this m3pfix.
The switch row on the Maintenance page shows the installed script's MD5, marked "(current)" or "(different)".
A different script stays until permanent ADB is switched on again or a font is installed (both rewrite it).

## Risks

- The script runs as root at every boot; it only writes to the USB gadget, to `/etc/MiniGUI.cfg` (font guard, only with a custom font) and to `/data/userfs/m3pfix_crash`, and only reads the logs.
- ADB stays reachable over USB whenever the player is connected to a computer; anybody with the cable gets a root shell.
That is also true of the stock 10-tap trick, but there it must be enabled by hand after every boot.
- The crash keeper uses a few KiB of `/data` per crash set (five sets at most).
