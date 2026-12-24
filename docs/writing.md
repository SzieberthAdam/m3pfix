# How writing works

Every change to the player program (`/usr/project/bin/player`) goes through one path in m3pfix: the code pages, the fifteen mods, the touch limits and the home order.
This page describes that path step by step, as implemented in [`src/player_patch.c`](../src/player_patch.c) (`pp_connect`, `pp_apply`) and [`src/mods.c`](../src/mods.c).
The other device changes (permanent ADB, the clock, the font, the firmware copy, the restart) have their own pages; see the [index](README.md).

## Summary

| | |
| --- | --- |
| Needs | A finished full backup on the PC ([Full backup](full-backup.md)); without one nothing is written |
| Triggered by | "Write to player" and its confirmation dialog ("Write and restart", the default, or "Write only"); "Factory reset (everything)" and "Apply my settings (load and write)" open the same dialog |
| File changed | `/usr/project/bin/player` on the root filesystem (UBIFS on NAND, mounted read-write) |
| What is written | Only the bytes that differ between the file on the device and the wanted file |
| Checks before | Firmware identity, the state of every patch region, every code page name on the device, upload MD5s, and that the file is unchanged since it was read |
| Checks after | MD5 of the whole file; on mismatch the old bytes are written back and checked |
| Player during the write | Stopped (`player_daemon` and `player` killed); "Write and restart" restarts the player after a verified write (job `JOB_APPLY_REBOOT`), "Write only" leaves it to "Restart player" |
| Backup | The file as first read is saved on the PC as `m3pfix-data\backups\player-<md5>.bin` |

## 1. Connection

m3pfix talks to the ADB daemon of the M3 Pro over USB.
Its own ADB client uses WinUSB (`src/device_winusb.c`: the ADB transport, the `shell:` service and the `sync:` protocol for pushing and pulling files); when another ADB server holds the interface, it falls back to `adb.exe` (`src/device_adbexe.c`).
The shell must be root (`id` must print `uid=0`); the M3 Pro's adbd runs as root once ADB is switched on with the 10-tap trick (Settings → About, tap the SD card row ten times).

## 2. Reading and identifying the player

`pp_connect` pulls the whole player file (8 140 506 bytes) into memory and checks it:

1. The size must be 8 140 506 bytes (`PLAYER_SIZE`).
2. A copy is made in which every region m3pfix may change is set to zero (`mask_patch_regions`): the 504-byte code page table, the 4-byte code page code patch, every byte range of every mod, the home tables and the title stub, and the touch-limit instructions (five words in four ranges, 20 bytes).
Its MD5 must equal `PLAYER_MD5_MASKED` (`d1c7d5a5db9d2eea6b1b6230cd5ee849` for the current set of mods).
So every byte outside the patch regions is exactly the FW1.1.1 build.
3. Every patch region must hold either its factory or its patched bytes (`state_from_image`):
   - the code page code patch is `48 00 c3 8f` (factory) or `29 00 00 10` (patched);
   - each mod is "on" if all its ranges hold the patched bytes, "off" if all hold the factory bytes (`mod_state`); a mix is refused;
   - a mod that an earlier m3pfix release wrote in another form (listed in `Mod.old` in `src/mods.c`) reads as "on, an older version": the switch stays on, and the next write undoes the older bytes and writes the current ones;
   - the home tables must decode to a valid order (`home_read`) and the touch words to values in range (`touch_read`).
4. The code page table is decoded (`cs_from_bytes`); a damaged table is reported and can be repaired by writing the factory table.

If any check fails, m3pfix says "not the known FW1.1.1 build" and writes nothing.
The header then shows "Unsupported firmware".
A read that fails before these checks (the player still starting after a restart, a broken USB transfer) shows "Not read yet" instead, and m3pfix reads again by itself, up to five times, 3 s apart; "Read player" also starts a read.
On the first read of a given file m3pfix saves it as `m3pfix-data\backups\player-<full md5>.bin` next to `m3pfix.exe`.

## 3. Building the wanted file

`pp_apply` starts from the file as read and applies the wanted state in this order:

1. The code page table (`cs_to_bytes`, 21 slots of 24 bytes at file offset 0x6ce538).
2. The code page code patch: patched when the table is not the factory table, factory otherwise (see [Code pages](code-pages.md)).
3. Every mod, on or off (`mod_write` copies the patched or the factory bytes of each range).
4. The home order (`home_write`, see [Home screen](home-screen.md)).
5. The touch limits (`touch_write`, see [Touch limits](touch-limits.md)).

Before that it validates the request: every code page name must be in the built-in list of the device's libiconv names, the home order must be valid and the touch limits in range.
Then it asks the device itself about every name:

```sh
for n in 'CP1250' 'ISO-8859-2' ...; do
  LD_PRELOAD=/usr/lib/preloadable_libiconv.so iconv -f "$n" -t UTF-8 </dev/null >/dev/null 2>&1 || echo "BAD:$n"
done
```

Any `BAD:` stops the write (an unknown name would make the player crash when it decodes a tag).

## 4. The changed ranges

The wanted file is compared with the file on the device byte by byte (`diff_regions`).
Differing bytes closer than 16 bytes to the previous range are merged into it; at most 64 ranges are allowed in one write.
If nothing differs, the log says so and nothing happens.

Two blobs are built: the new bytes of every range back to back, and the old bytes of every range back to back.
Their MD5s, the MD5 of the file as read and the MD5 of the wanted file are computed on the PC.

## 5. Upload

Three files are pushed to `/tmp` (a RAM disk) on the device:

- `/tmp/m3pfix_new.bin` — the new bytes;
- `/tmp/m3pfix_old.bin` — the old bytes;
- `/tmp/m3pfix_apply.sh` — the write script.

If any push fails, nothing has been changed.

## 6. The write script

The script is run as `sh /tmp/m3pfix_apply.sh <md5 new blob> <md5 old blob> <md5 current file> <md5 wanted file>`.
Its fixed head:

```sh
#!/bin/sh
# m3pfix: write changed byte ranges into the player program.
F=/usr/project/bin/player
N=/tmp/m3pfix_new.bin
O=/tmp/m3pfix_old.bin
[ "$(md5sum $N | cut -d' ' -f1)" = "$1" ] || { echo 'ERR upload damaged (new bytes)'; exit 1; }
[ "$(md5sum $O | cut -d' ' -f1)" = "$2" ] || { echo 'ERR upload damaged (old bytes)'; exit 1; }
[ "$(md5sum $F | cut -d' ' -f1)" = "$3" ] || { echo 'ERR player changed since it was read; read the device again'; exit 1; }
killall player_daemon 2>/dev/null
killall player 2>/dev/null
i=0
while pidof player >/dev/null && [ $i -lt 5 ]; do sleep 1; i=$((i+1)); done
# the player catches SIGTERM and keeps running: flush the disks, then stop it hard
if pidof player >/dev/null; then sync; killall -9 player 2>/dev/null; fi
i=0
while pidof player >/dev/null && [ $i -lt 10 ]; do sleep 1; i=$((i+1)); done
pidof player >/dev/null && { echo 'ERR player did not stop; nothing written'; exit 1; }
```

`player_daemon` is stopped first, because it restarts the player whenever the player exits.
The player ignores `SIGTERM`, so after five seconds the disks are flushed and it is killed with `SIGKILL`; settings changed since the last normal power-off are lost at this point (the player saves them only when switched off normally), which the confirmation dialog says.

Then one `dd` per range writes the new bytes in place, followed by the check:

```sh
dd if=$N of=$F bs=1 skip=<pos in blob> seek=<file offset> count=<length> conv=notrunc 2>/dev/null
...
sync
if [ "$(md5sum $F | cut -d' ' -f1)" = "$4" ]; then rm -f $N $O /tmp/m3pfix_apply.sh; echo OK; exit 0; fi
echo 'ERR verify failed, restoring the previous bytes'
dd if=$O of=$F bs=1 skip=<pos in blob> seek=<file offset> count=<length> conv=notrunc 2>/dev/null
...
sync
if [ "$(md5sum $F | cut -d' ' -f1)" = "$3" ]; then echo 'RESTORED: player is unchanged'; else echo 'ERR restore failed'; fi
exit 1
```

`conv=notrunc` keeps the file's length; `bs=1` makes `skip` and `seek` byte offsets.
The file is changed in place (same inode), so no rename and no free space on the root filesystem are needed.

## 7. After the write

- `OK`: m3pfix takes the wanted file as the new device state and says "Written and verified. Reboot the player to start it again."
The player stays stopped until "Restart player" (`sync; reboot`).
- `RESTORED`: the verification failed, the old bytes were written back and verified; the player is as before.
- `ERR restore failed`: the file matches neither the old nor the new state.
m3pfix asks not to reboot but to read the player again and write once more; the official update (`M3Pro.zip` on the SD card) restores the whole system in any case.
- The connection broke during the write: m3pfix asks not to unplug, to reconnect and read the player again.

## Restart player

"Restart player" runs `sync; reboot` in the root shell after a confirmation.
The connection drops at once, so its result is not checked.
Without [permanent ADB](permanent-adb.md), ADB is off after the restart and has to be switched on again with the 10-tap trick.

## What is never written

m3pfix never writes the bootloader, the kernel or the recovery partition, and it never edits a factory boot script.
The NAND partitions are only read, through the read-only `/dev/mtdNro` devices, for the [full backup](full-backup.md).
