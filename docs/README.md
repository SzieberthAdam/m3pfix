# m3pfix technical documentation

One page for every m3pfix function that changes something on the FiiO M3 Pro.
Each page says exactly what is written where, why, how m3pfix checks it, how to undo it, and how to verify it on the device.

Start with [How writing works](writing.md): every change to the player program goes through that one path.

## Changes to the player program

All of these are byte changes in `/usr/project/bin/player` (FW1.1.1), written with "Write to player" and active after "Restart player".

| Page | Switch in m3pfix | Kind | Bytes |
| --- | --- | --- | --- |
| [Code pages](code-pages.md) | "Language" page | Setting | 504-byte table + a 4-byte code patch |
| [Touch limits](touch-limits.md) | "Touch limits" on the Features page | Setting | 4 instructions |
| [Home screen](home-screen.md) | "Home screen" grid | Setting | 3 jump tables + a 20-byte title stub |
| [N2](mods/N2.md) | Keep ADB in file transfer mode | Feature | |
| [N3b](mods/N3b.md) | Save every setting without a power-off | Fix | |
| [B2](mods/B2.md) | Keep the lock-screen picture | Fix | |
| [B11b](mods/B11b.md) | Recognise UTF-8 tags | Fix | |
| [F7](mods/F7.md) | Room below the last list item | Feature | |
| [F8](mods/F8.md) | Letter bar follows the finger | Feature | |
| [F9](mods/F9.md) | "Letter bar and slider" block | Feature | |
| [F10](mods/F10.md) | Letters for folders | Feature | |
| [B7](mods/B7.md) | SD card: wait and retry longer | Fix | |
| [B8](mods/B8.md) | Resume: read the saved song once | Fix | |
| [B8b](mods/B8b.md) | Seek: stop waiting after 10 s | Fix | |
| [B9](mods/B9.md) | Stop after 5 unplayable files | Fix | |
| [B4](mods/B4.md) | USB during a scan: no endless wait | Fix | |
| [B1](mods/B1.md) | Gapless: no pause between tracks | Fix | |
| [B3](mods/B3.md) | Custom EQ: no fixed 12 dB cut | Fix | |
| [F2](mods/F2.md) | Touch turns the screen on | Feature, optional | |
| [F17](mods/F17.md) | Tap to cancel a library update | Feature | |
| [F18](mods/F18.md) | Cue sheets: every EAC layout | Feature | |
| [F19](mods/F19.md) | Cue sheets as folders | Feature | |
| [F20](mods/F20.md) | Track numbers in cue sheets | Feature | |
| [F21](mods/F21.md) | No delete on the player | Feature, optional | |
| [B12](mods/B12.md) | Taps at the bottom edge | Fix | |
| [F22](mods/F22.md) | No swipe up to Home | Feature, optional | |
| [B14](mods/B14.md) | Player log: written at once, kept | Fix | |
| [B15](mods/B15.md) | Say when a cover is too large | Fix | |
| [B16](mods/B16.md) | Keep the clock at a restart | Fix | |
| [F5](mods/F5.md) | Bitrate in Track Info | Feature | |
| [F1](mods/F1.md) | ReplayGain | Feature | |
| [B17](mods/B17.md) | Cover pictures: cover, folder, front first | Fix | |
| [B18](mods/B18.md) | Shuffle: no skipped songs | Fix | |
| [B19](mods/B19.md) | Seek: the right place in MP3 and FLAC | Fix | |
| [B21](mods/B21.md) | Seek: no click in MP3 | Fix | |
| [B22](mods/B22.md) | Covers: fast, never the old one | Fix | |
| [F24](mods/F24.md) | Scrolling text | Feature, four parts | |
| [F25](mods/F25.md) | Date and time formats | Feature | |
| [F26](mods/F26.md) | Instant lock screen | Feature | |
| [F27](mods/F27.md) | Lock screen: song and buttons | Feature | |
| [F28](mods/F28.md) | Resume paused | Feature | |
| [F29](mods/F29.md) | Wake to Now Playing | Feature | |
| [F30](mods/F30.md) | Screen-off time on the charger and on battery | Feature | |

The byte counts of the mods are on their pages, in the generated "Bytes written" section.

## Other changes on the device

| Page | Switch in m3pfix | What it changes |
| --- | --- | --- |
| [Permanent ADB](permanent-adb.md) | "Permanent ADB" switch in Maintenance | Creates or deletes the boot script `/etc/init.d/S89m3pfix_adb` (ADB at boot, ADB watcher, crash keeper, font guard) |
| [Player font](font.md) | Drop a font; "Factory reset" in Player font | `/etc/MiniGUI.cfg` and a font file on `/data` |
| [Equalizer](eq.md) | "Write to player" with changes on the Equalizer page | The presets' curves in `/usr/project/bin/player`, their names in the language folders, `/eq_custom_1.txt` … `_3.txt` |
| [Menu language](menu-language.md) | "Set on the player" on the Language page | The one row of the `LANGUAGE` table in `/data/userfs/song.db`, and the language folders of the player's list |
| [Clock](clock.md) | "Set clock from PC" | System clock and hardware clock |
| [Firmware copy](firmware-copy.md) | "Copy FW1.1.1 update to SD card" | `M3Pro.zip` in the root of the SD card |
| [Restart](writing.md#restart-player) | "Restart player" | Reboots the device |

## Buttons that only prepare a write

| Page | Buttons |
| --- | --- |
| [Switch all on and settings](presets-and-settings.md) | "Switch all on", "Factory reset (everything)", "Save as...", "Load..." |

## Read-only

| Page | Button |
| --- | --- |
| [Full backup](full-backup.md) | "Full backup (zip)" |
| [How writing works](writing.md#2-reading-and-identifying-the-player) | "Read player" |

## Background

| Page | What it explains |
| --- | --- |
| [DAC filter](dac-filter.md) | The player's "Lowpass filter mode": the eight filters of the ES9218P and why there is no "off" (no m3pfix switch) |
| [Factory test menu](factory-test-menu.md) | FiiO's hidden test menu, opened with an empty file on the card, and which of its rows are safe (no m3pfix switch) |

## Conventions

- VA is the virtual address in the player; the file offset is VA − 0x400000 (one LOAD segment at 0x400000, offset 0).
- The player is MIPS32 little-endian, non-PIC, built at -O0 with a frame pointer, and keeps its symbol table, so functions are named as in the binary.
- "Factory" means the bytes of the stock FW1.1.1 player (MD5 `f52f17c351ec086b91154b490472d198`).
- The "Bytes written" sections of the mod pages and the script listing on the permanent ADB page are generated from the m3pfix sources by [`research/tools/gen/gen_device_docs.py`](../research/tools/gen/gen_device_docs.py); run it after a mod changes.
- The research behind every page (disassembly, failed versions, on-device tests) is in [`research/investigations`](../research/investigations).
