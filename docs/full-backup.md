# Full backup (read-only)

"Full backup (zip)" changes nothing on the device; it is listed here because it runs commands as root and reads every flash partition.

m3pfix changes nothing on the player until a full backup exists: `worker_start` refuses every job except reading the player and the backup while there is no `m3pfix-data\backups\m3pro-full-backup-*.zip` (`backup_exists`).
The zip gets that name only after every chunk was checked, so an interrupted backup does not count.
In the window, every control except "Read player" and "Full backup (zip)" is disabled while there is no backup (drawn faded and taking no input), and dropped files are ignored.
When a player is connected and no backup exists, m3pfix shows a panel over the whole window ("Your M3 Pro is connected") that says what it is about to do: copy the whole memory of the player into a zip on this PC, reading only, in about a minute and a half, and change nothing on the player until that backup exists.
The backup starts only when the user presses "Start the full backup"; "Not now" closes the panel until the next connection (the "Full backup (zip)" button on the Player page starts it too).
While it runs, a panel over the whole window shows "Full backup in progress", that nothing on the player changes and that the player must stay connected, with a progress bar over all partitions, the partition being read, the megabytes copied and the time elapsed (`backup_progress`, updated after every 4 MiB chunk); then "Full backup complete" with the file name, or "Full backup failed" with the last log line, until OK.
Tried with m3pfix in an empty folder and the owner's player connected: the zip (85 MB) was ready in about 75 seconds; with that zip moved aside, "Set clock from PC" was refused with the log line "make a full backup first".

| | |
| --- | --- |
| m3pfix switch | "Full backup (zip)" in the player panel (`backup_full`, job `JOB_BACKUP`) |
| Reads | Every NAND partition through the read-only MTD devices `/dev/mtd0ro` … `/dev/mtd4ro` |
| Writes on the device | Temporary files in `/tmp` (RAM): `m3pfix_chunk`, `m3pfix_dd.err`, `m3pfix_data.tgz`; deleted at the end |
| Writes on the PC | `m3pfix-data\backups\m3pro-full-backup-<date>.zip` |
| Sources | [`src/backup.c`](../src/backup.c), [`src/zipw.c`](../src/zipw.c) |

## What it reads

| Partition | Content |
| --- | --- |
| `uboot` | The x-loader / U-Boot bootloader |
| `kernel` | The kernel image (`xImage`) |
| `recovery` | The recovery system (kernel with initramfs and the updater) |
| `rootfs` | The system (UBI/UBIFS; mounted read-write while it is read) |
| `data` | The data partition (`/data`: settings, the library database, logs) |

The partition table comes from `/proc/mtd`.
Each partition is read in chunks of 32 erase blocks (4 MiB) with `dd if=/dev/mtdNro of=/tmp/m3pfix_chunk`; the chunk's MD5 is computed on the device, the chunk is pulled, and its MD5 on the PC must match.
Before it starts, m3pfix checks that the RAM disk `/tmp` has room for a chunk.
A read error is logged and the image is marked "(READ ERRORS)" in `MD5SUMS`.
The first three partitions (`uboot`, `kernel`, `recovery`), which are never written while the system runs, are also checked as whole images (`md5sum /dev/mtdNro` against the assembled image).
`rootfs` and `data` are mounted while they are read, so their images are consistent only as far as nothing writes during the backup.

Then `/data` is also copied as files: m3pfix first measures `tar czf - -C / data | wc -c` (streamed, nothing stored), and only if the archive fits in `/tmp` with 2 MB to spare it writes `/tmp/m3pfix_data.tgz`, pulls it and adds it as `data-files.tar.gz`; otherwise it skips this part (the raw `data` image is complete anyway).

Last, the player's fonts are copied as plain files into `font\`: the factory font `/usr/share/minigui/res/font/msyh.ttf` (about 29 MB) as `font/msyh.ttf`, a custom font `/data/m3pfix_font.ttf` if one is installed as `font/m3pfix_font.ttf`, and `/etc/MiniGUI.cfg` (its `fontfile0` line names the font in use) as `font/MiniGUI.cfg`. Each is pulled directly (no RAM disk copy) and checked against `md5sum` on the device; a file that is missing or does not transfer intact is left out with a warning, because the partition images hold it anyway.

## The zip

The zip holds `mtdN-<name>.bin` for every partition (main data area, no OOB bytes), `data-files.tar.gz` when it fit, `MD5SUMS`, `device-info.txt` (the partition table, `/proc/version`, the MTD ECC statistics and the firmware state) and a `README.txt` that explains the files.
It contains the owner's data partition (settings, library database, logs), so it is personal; it stays in `m3pfix-data`, which is not in git.

## Restoring

m3pfix has no restore function.
The images can be written back from the root shell with the MTD/UBI tools on the device; the official update (`M3Pro.zip`) restores the system partitions in any case.
