# m3pfix — fixes and features for the FiiO M3 Pro

## Why this project exists

The FiiO M3 Pro is a small music player whose last firmware, FW1.1.1, came out in May 2021.
In July 2022 FiiO said that FW1.1.1 would stay the last one unless a major bug appeared, so the bugs users reported on FiiO's own forum were never fixed: accented letters in old song tags, a lock-screen picture that disappears, freezes and restarts, an SD card reported as damaged, skipped songs, an insensitive touch screen.
The player is still good hardware, and its owner wanted to keep using it, so the firmware was reverse-engineered: from FiiO's update package to a root shell on the player, to the player program's machine code.

The goal is to fix those bugs and to add the features users asked for, on the player as it is: without a new firmware, without opening the device, and in a way that can always be checked and undone.
m3pfix is the result: a program that makes these changes for anyone with an M3 Pro, safely and verifiably.

![m3pfix connected to an M3 Pro: the Bug fixes page](docs/images/m3pfix.png)

## What m3pfix is

m3pfix is a small Windows program that fixes bugs and adds features to the FiiO M3 Pro music player (firmware FW1.1.1).
It works over a USB ADB root shell and changes only what it can verify: it refuses to touch anything unless the player program is byte-for-byte the known FW1.1.1 build.

It is the result of reverse-engineering the M3 Pro firmware; the research is in [`research/`](research/).

> m3pfix is not made, endorsed or supported by FiiO.
> It changes the system of your player; use it at your own risk.
> The official firmware update (`M3Pro.zip` on the SD card) restores the whole system.

## What it can do

Bug fixes and features of the player program, each with its own switch on the Bug fixes or Features page:

| Id | Switch | Kind |
| --- | --- | --- |
| [N2](docs/mods/N2.md) | Keep ADB in file transfer mode | Feature |
| [N3b](docs/mods/N3b.md) | Save every setting without a power-off | Fix |
| [B2](docs/mods/B2.md) | Keep the lock-screen picture | Fix |
| [B11b](docs/mods/B11b.md) | Recognise UTF-8 tags | Fix |
| [F7](docs/mods/F7.md) | Room below the last list item | Feature |
| [F8](docs/mods/F8.md) | Letter bar follows the finger | Feature |
| [F9](docs/mods/F9.md) | Letter bar: highlight and slider | Feature |
| [F10](docs/mods/F10.md) | Letters for folders | Feature |
| [B7](docs/mods/B7.md) | SD card: wait and retry longer | Fix |
| [B8](docs/mods/B8.md) | Resume: read the saved song once | Fix |
| [B8b](docs/mods/B8b.md) | Seek: stop waiting after 10 s | Fix |
| [B9](docs/mods/B9.md) | Stop after 5 unplayable files | Fix |
| [B4](docs/mods/B4.md) | USB during a scan: no endless wait | Fix |
| [B1](docs/mods/B1.md) | Gapless: no pause between tracks | Fix |
| [B3](docs/mods/B3.md) | Custom EQ: no fixed 12 dB cut | Fix |
| [F2](docs/mods/F2.md) | Touch turns the screen on | Feature |
| [F17](docs/mods/F17.md) | Tap to cancel a library update | Feature |
| [F18](docs/mods/F18.md) | Cue sheets: every EAC layout | Feature |
| [F19](docs/mods/F19.md) | Cue sheets as folders | Feature |
| [F20](docs/mods/F20.md) | Track numbers in cue sheets | Feature |
| [F21](docs/mods/F21.md) | No delete on the player | Feature |
| [B12](docs/mods/B12.md) | Taps at the bottom edge | Fix |
| [F22](docs/mods/F22.md) | No swipe up to Home | Feature |
| [B14](docs/mods/B14.md) | Player log: written at once, kept | Fix |
| [B15](docs/mods/B15.md) | Say when a cover is too large | Fix |
| [B16](docs/mods/B16.md) | Keep the clock at a restart | Fix |
| [F5](docs/mods/F5.md) | Bitrate in Track Info | Feature |
| [F1](docs/mods/F1.md) | ReplayGain | Feature |
| [B17](docs/mods/B17.md) | Cover pictures: cover, folder, front first | Fix |

Settings of the player program:

- [Code pages for old song tags](docs/code-pages.md): which encodings the player tries for non-Unicode tags (for example CP1250 for Central European ID3v1 tags), with presets by region.
- [Touch limits](docs/touch-limits.md): how far a finger may move and still tap.
- [Home screen](docs/home-screen.md): arrange, hide and show the home icons freely.

Other changes on the device:

- [Permanent ADB](docs/permanent-adb.md): ADB at every boot and during normal use, with a crash-log keeper; the Maintenance page shows the installed boot script's MD5 and says when it is not the one of this m3pfix.
- [Player font](docs/font.md): use your own TrueType/OpenType font, with an automatic fallback to the factory font.
- [Set clock from PC](docs/clock.md), with the player's own clock shown next to it.
- [Copy the FW1.1.1 update](docs/firmware-copy.md) to a player on other firmware.

Convenience: "Bug fixes only" and "Recommended" presets, a one-button factory reset, and saved settings applied in one click ([Presets and settings](docs/presets-and-settings.md)); a [full NAND backup](docs/full-backup.md) into a zip.

Every function that changes the device has a technical page in [`docs/`](docs/README.md): what is written where, why, how it is checked and undone.

## Using it

Download `m3pfix.exe` from the [releases](https://github.com/SzieberthAdam/m3pfix/releases) and put it into a folder of its own; there is nothing to install.

1. Switch ADB on on the player: Settings → About, tap the SD card row 10 times until "ADB MODE" appears.
2. Connect the player by USB and start `m3pfix.exe`; it reads the player by itself.
3. The first time, m3pfix explains that it will make a full backup and waits for you to press "Start the full backup"; it changes nothing on the player until that backup is done.
4. Switch on the changes you want (or choose one on the Presets page), then "Write to player"; "Write and restart" (the default) also restarts the player, "Write only" leaves that to "Restart player".

Use Pages to switch sections in a narrow window. Wider windows show the page list on the left. Player contains connection and full backup. Maintenance contains permanent ADB, the clock and restart. Presets, Bug fixes, Features, Language and Log each have their own page. Write and undo stay at the bottom while the page scrolls.

No driver and no `adb.exe` are needed: m3pfix has its own ADB client over WinUSB, and Windows binds its inbox WinUSB driver to the player's ADB interface by itself.
Close other ADB tools first (`adb kill-server`); if an adb server holds the interface, m3pfix falls back to `adb.exe` when one is next to it or on `PATH`.

Requirements: Windows 10 or later; a FiiO M3 Pro on FW1.1.1 (m3pfix can [copy the official update](docs/firmware-copy.md) to a player on another version).

## Safety

- Nothing is changed on the player until a full backup exists on the PC: until then every control except "Read player" and "Full backup (zip)" is disabled, and m3pfix explains the backup and waits for you to start it; a panel shows its progress until it is complete.
- Every write needs a confirmation.
- The player file must match FW1.1.1 outside the patch regions, and every patch region must hold its factory or its patched bytes.
- Code page names are checked against the device's own libiconv before writing.
- Uploads are MD5-checked on the device; only the changed bytes are written; the result is MD5-verified, and on a mismatch the old bytes are written back and verified.
- A copy of the player program is kept on the PC (`m3pfix-data\backups`) on every first read.
- The bootloader, kernel and recovery partitions are never written, and no factory script is edited.

Details: [How writing works](docs/writing.md).

## Building

Install raylib 6.0 with its w64devkit to `C:\raylib` (the raylib Windows installer does this), then:

```powershell
.\build.bat
```

m3pfix is a single `m3pfix.exe`: the default files in `resources/` are built into it (`src/m3pfix.rc`, read by `src/resources.c`).
A file of the same name next to `m3pfix.exe` is used instead of the built-in copy, so it can be changed without a rebuild.
Today these are `m3pfix-firmware-urls.txt`, the addresses m3pfix tries when it downloads the FW1.1.1 package, and `m3pfix-cover-too-large.png`, the placeholder cover of [B15](docs/mods/B15.md).

`build.bat debug` builds with a console window, and `build.bat console` builds the console driver `build/test_apply.exe`.
`build.bat test` runs the self-tests: the code page table logic always, and the mod, touch and home-order test (`tests/test_mods.c`) when the stock FW1.1.1 player is at `firmware/rootfs/out/usr/project/bin/player`.

The firmware is FiiO's and is not in this repository.
To run the mod test and the research scripts, put FiiO's `M3Pro.zip` (FW1.1.1) into `firmware/` and extract the root filesystem as described in [`research/FINDINGS.md`](research/FINDINGS.md) (`firmware/reassembled/system.ubi` → `firmware/rootfs/out`).

Console programs in `tests/` exercise the device paths:

- `test_push.c` round-trips random data of awkward sizes through `/tmp` (transport test);
- `test_read.c` and `test_backup.c` are read-only;
- `test_apply.c` drives the write paths: `table <preset>`, `mod <id> on|off`, `home <8 ids, comma-separated>` (0 = empty slot), `touch <tap> <button> <list> [<file browser rows>]` (factory: `touch 1 2 1 0`), `adb on|off`, `reboot`, `clock`, `fwcopy`, `fontinstall`, `fontfactory` and `read`; the local commands `fontcheck <file>`, `fwstore <zip>` and `fwget` (download the FW1.1.1 package) need no device.

`test_apply.exe` is built with `build.bat console`.

## Repository layout

| Path | Content |
| --- | --- |
| `src/` | m3pfix (C, raylib) |
| `tests/` | Self-tests and console drivers |
| `build.bat` | Build script |
| `resources/` | Default files built into `m3pfix.exe` (a file of the same name next to the exe wins) |
| `docs/` | Technical documentation of every device change |
| `research/` | The reverse-engineering: findings, bug and feature reports, investigations, patch generators, tools |
| `firmware/` | Your local copy of FiiO's firmware and what is extracted from it (not in git) |
| `m3pfix-data/`, `build/` | Created by m3pfix and the build (not in git) |

The sources:

- `src/main.c` — the window and responsive pages.
- `src/ui.c`, `src/ui.h` — desktop widgets, typography and theme.
- `src/worker.c` — background jobs and the connection poll.
- `src/player_patch.c` — firmware identification, writing the changed byte ranges, permanent ADB and its boot script, the clock, reboot.
- `src/mods.c` — the mods, the touch limits and the home order (byte tables generated by `research/work/combined/scripts/gen_mod_tables.py`; F17 by `research/work/F17/scripts/gen_f17.py`).
- `src/settings.c` — saving and loading the settings file.
- `src/firmware.c` — downloading, keeping and copying the official FW1.1.1 package.
- `src/resources.c`, `src/m3pfix.rc` — the files built into the exe, and the rule that a file next to the exe wins.
- `src/font.c` — the font check, its install and the factory font.
- `src/backup.c`, `src/zipw.c` — the full backup into a zip.
- `src/charsets.c`, `src/iconv_names.h` — the code page table format, presets and the device's encoding list.
- `src/device.c`, `src/device_winusb.c`, `src/device_adbexe.c`, `src/adb.c` — the device transport: the built-in ADB client over WinUSB, and the `adb.exe` fallback.

## Research

[`research/README.md`](research/README.md) is the index of every research page; each page links back to it.

- [`research/FINDINGS.md`](research/FINDINGS.md) — the firmware: partitions, file systems, the recovery and its signature check, the player.
- [`research/BUGS.md`](research/BUGS.md) — every bug and feature request with its state.
- [`research/HANDOFF.md`](research/HANDOFF.md) — the state of the work and of the owner's device, code caves in use, what remains.
- [`research/investigations/`](research/investigations/) — one report per bug or feature.
- [`research/work/`](research/work/) — patch specs (`patch.json`) and their generators with emulators.
- [`research/tools/`](research/tools/) — disassembly, symbol and cross-reference helpers, device capture tools.

## Licence

m3pfix, its documentation and the research in this repository are under the [MIT License](LICENSE).

The licence does not cover FiiO's firmware, which is not in this repository; short excerpts of it (factory bytes, disassembly, names) appear here only to describe and check the changes.
`m3pfix.exe` contains [raylib](https://www.raylib.com/), which is under the zlib/libpng licence.
