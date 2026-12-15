# Copy the FW1.1.1 update to the SD card (F14)

| | |
| --- | --- |
| m3pfix switch | Downloaded automatically when needed (`fw_download`), or drop FiiO's `M3Pro.zip` onto the window (`fw_store_zip`); "Copy FW1.1.1 update to SD card" in the player panel, shown only when the player is not on FW1.1.1 (`fw_copy_to_player`, job `JOB_COPY_FW`) |
| Changes | Creates `/mnt/sd_0/M3Pro.zip` on the SD card (through a temporary `/mnt/sd_0/.M3Pro.zip.m3pfix`) |
| Takes effect | When the owner starts the update on the player (Settings → System updates) |
| Undo | Delete `M3Pro.zip` from the card (recovery deletes its unpacked copy itself after an update) |
| Device status | Tested against the owner's device, which already has the file ("already on the SD card") |
| Sources | [`src/firmware.c`](../src/firmware.c), [`research/investigations/F14.md`](../research/investigations/F14.md), [`research/FINDINGS.md`](../research/FINDINGS.md) ("Recovery partition"), [`research/investigations/B10.md`](../research/investigations/B10.md) |

## Why

m3pfix patches only the FW1.1.1 player.
A player on another firmware needs the official update first; F14 puts it where the player and its recovery look for it.

## How the official update works

- The package is FiiO's `M3Pro.zip`; for FW1.1.1 it is 59 480 433 bytes, MD5 `f23e26c64c076cd9744bd2c93a1245a3`.
- The player's "System updates" menu checks for the file in the root of the SD card and reboots into recovery.
- Recovery (`/sbin/recovery` in the recovery partition) finds `M3Pro.zip` on the card, unzips it to `recovery-update/` on the card, verifies every chunk against FiiO's RSA-2048 key (Android whole-file signature) and writes the partitions.
- An unsigned or modified package is rejected before any flash write, so m3pfix only ever copies the official file and never builds one.

## Keeping the package

Dropping a `.zip` onto the window runs `fw_store_zip`: the file must have exactly the size and MD5 above.
A matching file is copied to `m3pfix-data\firmware\M3Pro.zip`; any other zip is refused with its MD5 in the log.

## Downloading it

When no good package is kept, "Copy FW1.1.1 update to SD card" downloads it first (`fw_download`):

1. The addresses come from `m3pfix-firmware-urls.txt`: the file next to `m3pfix.exe` if there is one, else the copy built into the exe (`resources/m3pfix-firmware-urls.txt`), else the same list in the code.
2. They are tried from top to bottom; each download goes to `m3pfix-data\firmware\M3Pro.zip.part`, and counts only with exactly the size and MD5 above.
3. The first good one becomes `m3pfix-data\firmware\M3Pro.zip`; a wrong or broken file is deleted and the next address is tried.

The default addresses (read on 2026-12-10 from FiiO's forum thread "M3 Pro firmware download" and its archived copy): FiiO's firmware server over https and http, FiiO's Alibaba Cloud storage behind it, the thread's Google Drive backup as a direct download, and the Internet Archive's copy of the server's file.
On 2026-12-10 the first four answered with the same 59 480 433-byte file; the archive answered "429 Too Many Requests" at that moment.
Two test downloads were made with `test_apply fwget`: an extra list next to the exe (a wrong address first, then the Alibaba Cloud one) was used instead of the built-in one, and the built-in list then downloaded from FiiO's server; both checked out by MD5.

## Copying it

`fw_copy_to_player`:

1. Checks on the device that the card is mounted (`/mnt/sd_0` in `/proc/mounts`); when the card is shared with the PC as a drive, it stops and asks to leave the USB screen.
2. If `/mnt/sd_0/M3Pro.zip` already has the right MD5, it stops: nothing to do.
3. Reads the kept package on the PC and checks size and MD5 again; without one it downloads it first (see above), and asks for the drop only if every address fails.
4. Pushes it to `/mnt/sd_0/.M3Pro.zip.m3pfix` (57 MB; a hidden temporary name, so a half-copied file is never taken for an update).
5. On the device: checks its MD5, renames it to `/mnt/sd_0/M3Pro.zip` (replacing an older package), syncs, and prints `DONE`; the temporary file is deleted in every case.
6. Logs the next step: Settings → System updates, with the battery charged.

`test_apply fwstore <zip>` and `test_apply fwcopy` run the same functions from the console.

## Risks

- Updating the firmware replaces the whole system, including the player and every m3pfix change; after an update to FW1.1.1, m3pfix can be used again.
- A firmware update on a nearly empty battery can fail; the player warns, and m3pfix says to keep it charged.
- A failed update from FW1.1.0 was seen once (bug B10, "Update Failed" at 4–5 %); see its report.
