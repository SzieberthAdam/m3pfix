# FiiO M3 Pro — handoff

← [Research index](README.md)

This is the continuation guide for anyone (a person or another Claude session) picking up this work.
It holds the state of play and the next steps; `FINDINGS.md` has the full technical detail, `BUGS.md` the backlog, and `investigations/` one report per item.

## Start here

1. Read this file, then `research/README.md` (the index of every research page) and the root `README.md` (what m3pfix does).
2. Rules from the owner (Ádám), which hold for every session:
    - Every write to the player is the owner's: the agent prepares it (computes the expected MD5, says what to tick), the owner runs it in m3pfix, and the agent checks the result read-only over ADB.
    The agent never stops, restarts or writes to the player by itself.
    - Personal data stays out of git: song, album, artist and folder names, logs, `song.db`, screenshots, the Windows user path, the e-mail address.
    - Commit and push only when the owner asks; commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
    - Every Markdown file follows the owner's protocol: one blank line around headings, between paragraphs and around lists, and every sentence on a line of its own.
    - The device is always "M3 Pro" (never "M3"), the program is "m3pfix" (never "patcher").
    - Do not drive the owner's desktop with synthetic clicks (a click that misses the window lands in his other programs).
3. Build and test: `build.bat` (m3pfix.exe), `build.bat console` (`build/test_apply.exe`, the console driver), `build.bat test` (all unit tests and every mod checked against the stock player); the compiler is the w64devkit GCC bundled with raylib in `C:\raylib`.
4. Read the player: `build/test_apply.exe read` lists every switch as ON or off; it needs the player connected with ADB.

## Goal

Ádám owns a FiiO M3 Pro (FW1.1.1) and reverse-engineers its firmware to fix bugs the manufacturer will not fix and to add features.
The results reach users through m3pfix, a Windows program that backs up the player and writes the changes.
The first objective, a root shell, was done on 2026-11-21.

## Naming

The PC program is **m3pfix** (`m3pfix.exe`, data in `m3pfix-data/` next to the exe).
Its boot script on the device is `/etc/init.d/S89m3pfix_adb`.

## Repositories

- `SzieberthAdam/m3-pro-firmware` (private; this folder, `Documents\GitHub\m3-pro-firmware`, branch `main`): the full history, the conversation exports in `claude/` and the owner's real music names in notes and test data; all work and commits happen here.
- `SzieberthAdam/m3pfix` (the sibling folder `m3pfix`; public since 2026-12-15): the public copy, made only with `python -E -P research/tools/dev/publish_public.py ../m3pfix`.
The script copies HEAD without `claude/`, `.githooks/` and itself, swaps the owner's artists, albums, songs and card folders for made-up names that sort the same, and stops if a real name, the Windows user path or the e-mail is left; a new real name in notes or test data has to be added to its `NAMES` list first.
After the swap the F18, F19, F20 and B11b generators give byte-identical `patch.json` files in the public copy (checked on 2026-12-15).
- m3pfix starts with one commit (2026-12-15); later updates go in as ordinary commits made on branches, not straight onto `main`, and only when the owner says so.
To update it: make a branch in `../m3pfix`, run the publish script from here, commit with the owner's GitHub noreply address (never the real one; it is in the git config of `../m3pfix`).
The script deletes everything in the target but `.git`, so move `m3pfix-data/` (backups) aside first.

## Repository layout

- The repository root: m3pfix (`src/`, `tests/`, `build.bat`, `resources/`, `README.md`) and `docs/`, a user and technical page for every function that changes the device (`docs/mods/<id>.md` for each mod).
- `research/`: `README.md` (index), `FINDINGS.md`, `BUGS.md`, this file, `investigations/` (reports), `work/<id>/` (patch specs `patch.json` and their generators in `scripts/`), `tools/` (`re/` analysis, `gen/` generators, `dev/` device and repository tools).
- `firmware/` (not in git): FiiO's `M3Pro.zip`, the reassembled images, the extracted root filesystem `rootfs/out/`, and dumps.
- `claude/`: the conversation exports; the pre-commit hook `.githooks/pre-commit` runs `claude/export.py` before every commit (`git config core.hooksPath .githooks`), so every commit also carries the current conversation.
- `.gitignore` keeps out device captures (logs, `song.db`, dmesg, state snapshots), patched player images, disassembly dumps, screenshots, the kernel dump `research/work/clock/vmlinux.bin` and `kallsyms.txt` (FiiO code), and the ESS datasheet in `research/work/F6/datasheet/`.
- Every script expects the repository root as its working directory.

## Current status (2026-12-15)

### Access

A hardware-free, passwordless root shell over USB ADB: Settings → About, tap the SD card size row (third row) ten times quickly, wait for `ADB MODE`, then `adb shell` gives `uid=0`.
With m3pfix's Permanent ADB the boot script switches ADB on at every boot, N2 keeps it on in file transfer mode, and a watcher turns ADB-only USB back on a few seconds after the player switches USB off, so ADB works during normal use.
`research/tools/dev/fbshot.py` takes screenshots, `research/tools/dev/capture_state.py` captures the player's state after a freeze or restart.

### The owner's player

Read on 2026-12-20 with `test_apply read`; all changes were written with m3pfix or `test_apply.exe` and checked by MD5 against the value computed beforehand.

- Player program `/usr/project/bin/player`: MD5 `278eccc40500341f5b77139d855d4c69` (since 2026-12-22 about 11:36: every switch ON except F2 and F22, B22 in version 2; before it `123b1fec84f44f055bba905254f6e33e` with B22 version 1, `73530b05c90e4978235b3a637872a4fc` without B22, and `14d8c1e02080124973652ecdbf7f8949`, 2026-12-15, with F1).
- Boot script `/etc/init.d/S89m3pfix_adb`: MD5 `fbdaddf64b6381c3e2538f99479f2b47` (ADB at boot, watcher, crash keeper with six-digit set numbers (B13), `app.log.1` (B14), font guard).
- Code page table: modified (Central European first, B11); font: factory; home screen order: changed; touch limits: tap 1 px, buttons 2 px, list scroll 1 px, file browser rows 2 (B5b).
- Menu language: English.

| Switch | State | Checked on the device |
| --- | --- | --- |
| N2 ADB in file transfer mode | ON | Yes |
| N3b Save every setting without a power-off | ON | Yes (2026-12-13: four settings reached `song.db` within 15 s) |
| B1 Gapless | ON | Transitions seen in `app.log` on two M4A albums; Gapless must also be on in Play settings; cue sheet ends not checked |
| B2 Keep the lock-screen picture | ON | Not yet (needs an hour and a sleep) |
| B3 Custom EQ without the fixed 12 dB cut | ON | Not yet |
| B4 USB during a scan: no endless wait | ON | Not yet (fault case) |
| B7, B8, B8b, B9 | ON | Everyday use only; resume (B8) and the fault cases not tested |
| B11b Recognise UTF-8 tags | ON | Yes (tags); a UTF-8 cue sheet line not retested |
| B12 Taps at the bottom edge | ON | Yes (the owner) |
| B14 Player log written at once, kept | ON | Taps reach the log within seconds; rotation at 1 MB not seen yet |
| B15 Say when a cover is too large | ON | Written; the placeholder on the owner's 3 MB covers not confirmed in these notes |
| B16 Keep the clock at a restart | ON | Kept through the restart of 2026-12-15 08:40; to be watched over more restarts |
| B18 Shuffle: no skipped songs | ON | Written 2026-12-20 |
| B19 Seek: the right place in MP3 and FLAC | ON | Written 2026-12-20; checked by the owner with seeks |
| B21 Seek: no click in MP3 | ON | Written 2026-12-20; not checked yet |
| B22 Covers: fast, never the old one | ON (version 2); version 3 built, not written | Version 3 (2026-12-22): the first cover after a start is black too (version 2 left the default cover until the first decode ended, seen on 2026-12-22 with the 5000 × 5000 PNG album, which the owner left after 19 s of its 43 s); switch version 2 off with `build\test_apply-b22v2.exe mod B22 off` before writing version 3 |
| B17 Cover pictures: cover, folder, front first | ON | Not yet (needs a folder with several pictures) |
| F1 ReplayGain | ON | Yes (the owner, FLAC and MP3 test files); other formats and outputs not yet |
| F2 Touch turns the screen on | off | (Optional; worked when on) |
| F5 Bitrate in Track Info | ON | Yes (the owner) |
| F7, F8, F9, F10 Lists and letter bar | ON | Yes |
| F17 Tap to cancel a library update | ON | Not yet |
| F18 Cue sheets: every EAC layout | ON | Yes (`song.db` after an update) |
| F19 Cue sheets as folders | ON | Yes (listing, play, next, favourite of a sheet row) |
| F20 Track numbers in cue sheets | ON | Not yet in detail |
| F21 No delete on the player | ON | The bar (test 1) yes; the rest not yet |
| F22 No swipe up to Home | off | (Optional) |

Backups: full verified backups of all five NAND partitions are in `m3pfix-data/backups/` (`m3pro-full-backup-20261208-*.zip`); m3pfix saves the player program before every write in the `backups` folder next to the exe that wrote (`m3pfix-data/` or `build/m3pfix-data/`), named by its MD5.

### m3pfix (2026-12-15)

- First contact: m3pfix explains the full backup and waits for "Start the full backup" (or "Not now"); a progress panel shows it; nothing on the player changes before a full backup exists.
- Released versions (the owner's rule since the public release, 2026-12-15): m3pfix 1.0 is public, so from then on every change of a mod's bytes must keep the bytes that a release wrote as a known older version: `Mod.old` in `src/mods.c` lists each released form (all its edits, with factory bytes), `mod_state` returns 2 for it, the window says "An older version is on the player", and the next write undoes it and writes the current bytes (`tests/test_mods.c` checks each older form: factory bytes, recognised, updated, switched off).
Forms that never left the owner's player before 1.0 are not listed (the form his player holds when a released mod changes again before the next release is listed too, so that his player updates like any other; for B1 that is the form of 2026-12-20), and the documentation still describes only the current design.
A mod id is never reused or renamed, because settings files name the ids.
- The owner's player got every switch from m3pfix 1.0's bytes, so a later change reaches it through the same update path.
- `PLAYER_MD5_MASKED` in `src/charsets.h` is the MD5 of the stock player with every mod range masked (also the EQ presets' floats since 2.0); it changes whenever a mod is added (`build.bat test` prints the new value).
- m3pfix 2.0 (2026-12-23, `src/version.h`, shown after the name in the window): the Presets page is gone ("Switch all on" on the Bug fixes and Features pages; factory reset and My settings on Maintenance; the optional F2, F21, F22 in a "Not recommended features" group at the bottom of Features), the Equalizer page (F4, `src/eq.c`, `docs/eq.md`), the player's language list with 28 extra languages (F23), the window in 39 languages (every language the player can be set to).
- No raygui any more (2026-12-15): the only UI library is raylib; there is no text field, because code page names cannot be edited any more (only picked from the pool and ordered).
- Window languages (2026-12-22): every text of the window (not the log) is `T("...")` or, in tables, `N_("...")` (`src/i18n.h`); `research/tools/dev/i18n_catalog.py` brings `resources/lang/m3pfix-lang-<code>.txt` in step (the 10 languages of the player's Language menu besides English, and the 28 of the Language page; the window menu shows them in two columns), and `--check` lists what is missing; `build.bat test` checks the printf specifiers (`tests/test_i18n.c`).
A new or changed English text needs the catalog run and its translations, otherwise that text shows in English.
The language button (globe, the language's own name, "Language" in English) is at the top of every page and works also before the backup; the choice goes into `m3pfix.settings` next to the exe (the owner's rule: m3pfix stays one portable `m3pfix.exe`).
Fonts come from Windows per language (`src/ui.c`, `FACES`: Microsoft YaHei, JhengHei, Yu Gothic, Malgun Gothic, Leelawadee UI, else Segoe UI), with only the characters the language's texts use.
`M3PFIX_SCREENSHOT=<file>` (with `M3PFIX_SHOT_PAGE`, `M3PFIX_SHOT_MENU`) saves a picture of the window without touching USB, for checking a language.

### Safety lessons

- The player ignores SIGTERM: m3pfix stops it with `sync; kill -9`; settings changed since the last save are lost then (N3b saves them within 10 s).
- `reboot` must run in the foreground of the adb shell.
- FiiO's `/etc/init.d/S90adb` starts the player again during every shutdown (B16); anything that runs at shutdown must expect that.
- gdb on the device: the full gdb runs out of memory with the player's symbols; use `setsid nohup /usr/project/bin/gdb -n -batch -ex "set auto-solib-add off" -ex "file /lib/libpthread.so.0" -ex "attach <pid>" -x <script>` (`research/investigations/B12.md`, "Measurement").

## How a mod is made

1. A report in `research/investigations/<id>.md` (finding, fix, tests), written from static analysis (`research/tools/re/`: `dis.py`, `syms.py`, `xrefs.py`, `ptr.py`, `dead_funcs.py`) and read-only device checks.
2. A generator `research/work/<id>/scripts/gen_<id>.py` that checks the stock bytes, assembles the patch with the small assembler in `research/work/B12/scripts/gen_b12.py` (`Asm`), runs it in the instruction-level emulator there (`Interp`) on the cases of the report, checks the overlap against `src/mods.c` (skipping its own rows), and writes `research/work/<id>/patch.json` with the MD5 of stock + the mod.
3. The bytes go into `src/mods.c` (`E_<NAME>[]`, a `MODS[]` entry; when a released mod changes, its released bytes go into a `ModOld` entry), the enum into `src/mods.h`, the order into `FIX_ORDER`, `FEATURE_ORDER` or (optional ones) `OPTIONAL_ORDER` in `src/main.c`, the alone-MD5 into `tests/test_mods.c`, and `PLAYER_MD5_MASKED` into `src/charsets.h`.
4. A page `docs/mods/<id>.md` (switch, bytes written, how to verify), rows in the tables of `README.md`, `docs/README.md` and `docs/presets-and-settings.md`, a row in `research/BUGS.md`, a line in `research/README.md`.
5. New code goes into dead functions of the player (code caves, below); check the table before taking one.

The player program is non-PIC MIPS32 little-endian built at -O0 with symbols; file offset = VA − 0x400000 for code, data offsets differ (for example `eq_rate` at VA 0xadba50 is at file offset 0x6cba50).

## Remaining work

On the device, for the owner when the case comes up (the steps are in each report):

1. B17: a song without an embedded cover in a folder with several pictures (for example `back.jpg` and `cover.jpg`): `cover.jpg` must show.
2. B16: the clock over the next restarts and power-offs.
3. B2: a custom lock-screen picture after an hour and a sleep.
4. B1: a cue sheet's last track into the next file; B3: the Custom EQ level; B5b: file browser taps; B8: resume.
5. B7, B8b, B9, B4: the fault cases (slow card at wake, a seek that hangs, several unplayable files, USB during a scan).
6. B13: the next crash set gets a six-digit number; B14: `app.log` renamed to `app.log.1` at 1 MB.
7. F17: tap the "Updating" box to cancel; F20 and F21: the remaining tests; B11b: a UTF-8 cue sheet line.
8. F1 ReplayGain works on FLAC and MP3 test files; the remaining tests (other formats, EQ, Bluetooth, USB, DSD) are in `research/investigations/F1.md` (the owner has no tagged songs on the card; synthetic test files can be made with ffmpeg).
9. B21: seeks in a loud MP3 give no click.
10. B22 version 3: the same album keeps its cover with no black; another album gives black at once, then its cover; the 5000 × 5000 PNG album black for about 43 s, then its cover; a skip during a slow load cancels it; no cover → the flower at once (the tests are in `research/investigations/B22.md`).
11. F23 language list (since 2026-12-23 also 27 more languages from m3pfix: Albanian … Ukrainian, `resources/m3pfix-player-<code>.txt`, all checked by `research/tools/dev/check_player_lang.py`; none on the device yet): written 2026-12-23 (Hungarian in Thai's place, list `zh_CN zh_TW en fr de ja ko ru es hu it`); the owner chose Mixed on the player and it works; still to check: the circle's language written by m3pfix (the first write started in English, most likely because the window had dropped the choice after a failed try; fixed), clock face, e-book, gallery, and "Factory list" (every folder as before).
12. Not on the device yet: an F12 home order with a gap, an F13 custom font.

To build, in this order (the owner's list, 2026-12-15):

1. Gapless for lossy files: cut the silence that MP3 and AAC encoders add at the start and end of a song (`research/investigations/F1.md`, "Not done: encoder delay and padding"); it only helps files that carry the delay (LAME/Xing header, `iTunSMPB`, or an M4A edit list).
2. F4, the EQ editor: done in m3pfix 2.0 (2026-12-23, `docs/eq.md`); not tried on the device yet.
The seven presets are tables in the player (`eq_rate` and `eq_point`, five bands each, any frequency and gain, Q 1.5), Custom 1–3 are the files `/eq_custom_1.txt` … `_3.txt` (62 / 250 / 1k / 4k / 16k Hz, ±12 dB), and the menu names are in `res/language/*/eq`; notes in `research/BUGS.md` and `research/investigations/B3.md` ("Notes for F4").
3. Languages: menu languages the player does not have, Hungarian first (`docs/menu-language.md`).

S1/S2, an on-device "Patches" menu, stays a feasibility study (`research/investigations/S1.md`, `S2.md`).

Not to do:

- official-style update zips (they need FiiO's signature, `FINDINGS.md`, "OTA signature enforcement"); keep writing from the root shell;
- touch-to-wake from deep sleep (it needs a kernel patch); the owner does not want it offered again.

Housekeeping: on 2026-12-15 three 3.5 MB `xrefs.py` cache files were committed by mistake (`92ab65f`) and removed in the next commit (`51ec276`); they stay in the private history unless the owner wants it rewritten.
`xrefs.py` takes `<elf> <cache.pkl> <name or address>...`: the second argument is its cache file, so give it a path in the scratchpad or `research/work/`, never an address.

## Answered questions

- OTA signature enforcement: the recovery updater checks an RSA-2048 whole-file signature against FiiO's key and aborts before any write; self-built update zips are rejected.
- DAC: the ESS ES9218P (no AK4377 driver in the kernel; the player opens only `/dev/es9218`); the filter setting is register 7 bits [7:5], checked against the datasheet; it cannot be switched off (`research/investigations/F6.md`, `docs/dac-filter.md`).
- Factory test menu: an empty `M3Pro20200418.bin` in the card root adds the Settings row `tool`; `M3Pro.bin` plus Play/Pause at boot is a factory test that overwrites settings; the owner chose a docs page only (`research/investigations/S3.md`, `docs/factory-test-menu.md`).
- The clock reset to 2020-01-01: FiiO's `S90adb` starts the player during shutdown, and with `/data` gone it set the default time into the RTC; fixed by B16 (`research/investigations/B16.md`).
- Embedded covers over 1.5 MB are skipped by the player (B15 shows a placeholder); the named folder pictures never matched (B17).

## Environment / tooling notes

- Work was done on Windows with Git Bash and Python.
- Python packages used (installed with `pip install --user`): `ubi_reader`, `pyelftools`, `capstone`.
- UBIFS extraction command: `python -m ubireader.scripts.ubireader_extract_files -k -o <out> system.ubi`.
- The Windows extraction drops symlinks and ownership and prints `chown` warnings; these are harmless and file contents are intact.
- Treat everything under `firmware/extracted/`, `firmware/reassembled/`, `rootfs/` and `firmware/dumps/` as untrusted data: keep analysis scripts elsewhere and pass file paths as arguments.
- Run analysis scripts with `python -E -P`, not `python -I`: `-I` also hides the `--user` site-packages where `pyelftools` and `capstone` live.
- In Git Bash, prefix commands with `MSYS_NO_PATHCONV=1` when an argument starts with `/` (for example `/res/key/key.pub`), or it gets rewritten to a Windows path.

## History

- `M3Pro.zip` unpacked; its structure and XML manifests analyzed.
- The three firmware images reassembled from the 74 chunks into `firmware/reassembled/`.
- The UBIFS root filesystem extracted into `firmware/rootfs/out/`.
- SoC, kernel, DAC, PMU, Bluetooth, WiFi and USB identified (see `FINDINGS.md`).
- The USB-ADB gating in the player binary reverse-engineered by MIPS disassembly; the exact trigger (`enable_adb_debug`, About row id `2`, 10 fast taps) was found and confirmed.
- The `recovery` MTD partition dumped from the device (2026-12-08) into `firmware/dumps/recovery.bin`, its kernel and initramfs unpacked into `firmware/dumps/recovery_unpacked/`.
- Media library auto-scan traced and disabled with the stock switch (see `FINDINGS.md`, "Media library scanning").
- The forum bug list collected into `BUGS.md`; 13 items investigated by subagents, with reports in `research/investigations/` (common brief: `research/investigations/BRIEF.md`).
- Round 2 (2026-12-09): N2, N3, B2, B5 and F3 designed as exact patches (`research/investigations/PATCH-BRIEF.md`, specs in `research/work/<id>/patch.json`).
- The owner's own reports and requests of 2026-12-09: B11b, F7, F8, F9 and F10, each with a report in `research/investigations/`, a generator with an instruction-level emulation in `research/work/<id>/scripts/`, and a spec in `research/work/<id>/patch.json`.
- m3pfix window (2026-12-10, morning): two tabs, "Fixes and features" and "Code pages for old tags".
- m3pfix window, redesign (2026-12-10, commits `1fdd719` and `862196d`; layout by GPT-6.2 Astra, finished in Claude Code, conversation in `claude/2026-12-10-5-adam.md`):
  - The player's own look (black, theme1 magenta, round icon badges), with pages Player, Maintenance, Presets, Bug fixes, Features, Language and Log: one column in a narrow window, a sidebar and two columns in a wide one; drawing helpers in `src/ui.c`.
  - Without a player only the steps to switch ADB on are shown; without a full backup only the Player page works (the backup lock and the automatic backup are kept).
  - Fixes and features are listed by importance, F2 last; N2 is on the Maintenance page.
  - The header shows the connection with a player icon and two lines (not connected, found, reading, connected FW1.1.1, unsupported, working).
  - Language page: the player's menu language, the presets, and a two-column code page editor (the pool of encodings beside the 21-row list; drag an encoding onto a row, or a row number to reorder).
  - Menu language (`src/language.c`, `docs/menu-language.md`, `tests/test_language.c`): read at every "Read player"; set by stopping the player, rewriting the one page of `song.db` that holds the `LANGUAGE` row (the player has no `sqlite3`), checking it and restarting the player; tested on a database copy and on the player (English → German → English).
  - My settings: "Save as..." and "Load..." with the Windows file dialogs (`src/filedlg.c`); "Apply my settings" is gone (load, then "Write to player").
  - Font: "Factory reset" is always offered; the full backup also keeps the player's fonts (`msyh.ttf`, a custom font, `MiniGUI.cfg`) as plain files in `font/`.
  - Program icon `resources/m3pfix.ico`, drawn by `research/tools/gen/make_icon.py`, built into the exe as `GLFW_ICON`.
- m3pfix (`README.md` at the root, technical pages in `docs/`): full backup to zip, the B11 code page editor, fourteen fixed mods as tick boxes, touch limits, home order, permanent ADB with the watcher, built-in ADB over WinUSB; `build.bat test` checks every mod against the stock player.
- 2026-12-10: m3pfix is one exe with the files of `resources/` built in (a file of the same name next to the exe wins); it downloads the FW1.1.1 package by itself from the addresses in `resources/m3pfix-firmware-urls.txt` (tested twice, MD5 checked).
- 2026-12-10: m3pfix changes nothing on the player until a finished full backup exists (and the user starts it; tried live from an empty folder: the zip was ready in about 75 s, and with the zip moved aside "Set clock from PC" was refused with the log error), and "Write and restart" (the default of the write dialog) restarts the player after a verified write.
- Fixed on 2026-12-10: the "Factory setting (Chinese first)" and "Chinese (Simplified)" presets now give the factory code page table byte for byte (they used to end with CP932 twice, so m3pfix wrote the "always convert" patch with them); `tests/test_charsets.c` checks it, and `docs/code-pages.md` describes it.
- 2026-12-10 to 2026-12-12: B1 (gapless, cue sheet ends included), B3, B8, B5b, F18 (cue sheets), N3b (autosave), F19, F20 and F21; each has its report in `research/investigations/` and a page in `docs/mods/`.
- Reusable analysis helpers in `research/tools/re/`, generators in `research/tools/gen/`, and the screenshot tool in `research/tools/dev/`.

- 2026-12-13 to 2026-12-15: B12 (taps at the bottom edge), F22 (no swipe up to Home), F1 (ReplayGain), B13 (crash set numbering), B14 (log flush and rotation), B15 (placeholder for a cover over 1.5 MB), B16 (the clock), B17 (folder pictures), F5 (bitrate), the N3 merge into N3b, the user-started first backup, raygui removed, the DAC and filter answer (F6), the factory test menu (S3), the research index `research/README.md`, and the public copy m3pfix with its publish script; each has its report in `research/investigations/` and a page in `docs/`.

### Key artifacts and paths

- `firmware/reassembled/x-loader.bin` — first-stage bootloader (Ingenic SPL).
- `firmware/reassembled/xImage` — kernel uImage (Linux 3.10.14, MIPS).
- `firmware/reassembled/system.ubi` — UBIFS root filesystem image.
- `firmware/rootfs/out/` — the extracted root filesystem (browse this for scripts and configs).
- `firmware/rootfs/out/usr/project/bin/player` — the MiniGUI player app (not stripped; `player.symbol` has DWARF).
- `firmware/rootfs/out/etc/init.d/S90adb` — master boot script (left unchanged; permanent ADB uses a separate `S89m3pfix_adb`).
- The repository root (`src/`, `tests/`, `build.bat`, `README.md`) — m3pfix; `docs/` — its technical documentation; `BUGS.md` and `research/investigations/` — the bug backlog and per-item reports; `research/work/<id>/` — patch specs and generators; `research/work/combined/scripts/check_all.py` — overlap check of all specs.
- `research/screenshots/` — the owner's screenshots used in the F9 discussion.

## Code caves in use

Dead code that patches reuse; check this list before taking another cave.

| Area | Owner |
| --- | --- |
| `test_enter_usb_disk_mode` 0x530b28–0x530b3b | F3 empty-slot title stub |
| `test_enter_usb_disk_mode` 0x530b40–0x530b6b | F7 helper |
| `test_enter_usb_disk_mode` 0x530b6c–0x530bbb | B8b `seek_wait` |
| `test_enter_usb_disk_mode` 0x530bbc–0x530c1f | B4 `scan_wait` |
| `main_msg_handler` 0x421eac–0x421ed3 | F2 hook 1 (was the "ignore msg" log) |
| `dist_message` 0x420048–0x42004f | F2 hook 2 (`j guard`) |
| `show_linear_layout_test` 0x67fee8–0x67ff53 | F2 `guard` |
| `.bss` page tail 0xb29ffc (data, 4 bytes) | F2 flag |
| `IsUtf8` 0x539098–0x539167 | B11b (the rest of the old body, to 0x539417, is dead while B11b is on, live otherwise) |
| `handle_right_vertical_scroll` 0x69678c–0x69681b | F8 (new body) |
| `right_bar_draw` 0x69d6ec–0x69d7af | F9 (new body) |
| `show_draw_test` 0x67f710–0x67f943 | F9 |
| `show_linear_layout_test` 0x67fe00–0x67fee7 | F9 |
| String 0xa10d60–0xa10d71 | N2 |
| `get_ss_power_supply` + `get_ss_usb_charge` 0x56dfb0–0x56e047 | B1 |
| `get_ss_usb_charge` 0x56e048–0x56e087 | B1 `cue_play_next` |
| `decoding` pre-open log block 0x4bb6f8–0x4bb7eb (rewritten in place) | B1 edit A and `fmt_check` |
| `drop_song_list_table` 0x4936c8–0x493947 | B1 MP3 trimming (`mp3_trim`, `mp3_tag_ok`) |
| `drop_song_list_table` + `delete_all_song_list` 0x493948–0x493e67 | B1 AAC trimming (`aac_trim`, `aac_elst`, `aac_tail`, `aac_smpb`, `aac_esds`, `aac_unseek`) |
| `IsUnicode` + `IsUTF8` 0x515864–0x515ac3 (dead; not B11b's `IsUtf8`) | F18 `f18_open` and helpers |
| `find_correct_audio_file` 0x515d74–0x515f7f (rewritten in place) | F18 `f18_find` |
| `show_scroll_list_view_test` group 0x682110–0x682947 | F19 |
| `show_scroll_list_view_test` group 0x682960–0x682b8f | F20 |
| `show_scroll_list_view_test` group 0x682ba0–0x682cb7 | N3b `n3b_autosave` |
| `show_side_back_test` group 0x682cc0–0x682fc7 | F19 (mark-mode favourite / play list of sheet rows) |
| `show_relative_layout_test` 0x681f10–0x68200f | F21 (`f21_bar`, `f21_menu_bg`) |
| `get_fast_save_pow` 0x425d2c–0x425d73 (rewritten in place) | N3b timer side |
| `.bss` 0xb29a10–0xb29a1b (data, 12 bytes) | N3b |
| `.bss` 0xb29e00–0xb29e17 (data, 24 bytes) | F19 |
| `show_linear_layout_test` 0x67ff54–0x67ffbf | B12 `b12_down` |
| `show_relative_layout_test` 0x682010–0x68208f | B12 `b12_end` |
| `SetRect` of the `show_scroll_list_view_test` group 0x6820b0–0x6820e7 | B12 `b12_track` |
| `.bss` 0xb29a1c–0xb29a27 (data, 12 bytes) | B12 |
| `show_linear_layout_test` 0x67ffc0–0x67ffeb | B14 `b14_tick` |
| `SetRect` of the `show_scroll_list_view_test` group 0x6820e8–0x68210f | B14 `b14_rotate` and its string |
| `show_view_pager_test` 0x683a70–0x683b73 | B15 `b15_big`, `b15_info`, `b15_outside`, the placeholder path and `b15_load` |
| `.bss` 0xb29a28–0xb29a2f (data, 8 bytes) | B15 |
| `bignum_isqrt` 0x6d3ee0–0x6d400b | F5 `f5_size` and its format |
| `id3tag_set_albumart` (LAME, dead) 0x8877d4–0x887863 | B19 `b19_mp3_scale`, `b19_mp3_toc`, `b19_mp3_vbri`, `b19_flac_table` |
| `id3tag_set_track` (LAME, dead) 0x888388–0x88846b | B21 `b21_out`, `b21_mark` |
| `print_m3u_list` (dead debug print) 0x522304–0x52270f | B22 version 3 `b22_scale`, `b22_limg`, `b22_end`, `b22_black`, `b22_wait` |
| `.bss` 0xb29a58–0xb29a67 (data, 16 bytes) | B22 (cancel flag, picture key) |
| `load_image_callback` log block 0x4d05c8–0x4d076f (dead with B22) | B22 (only B22 may use it) |
| `gapless_thread` group 0x4af2e0–0x4b0007 (`gapless.c`, dead) | F1 |
| `.bss` 0xb29a30–0xb29a57 (data, 40 bytes) | F1 |
| rest of `delete_all_song_list` 0x493e68–0x49439f | F24 `f24_walk`, `f24_one`, `f24_step`, `f24_find`, `f24_tick`, the mask word (1324 of 1336 bytes) |
| rest of `print_m3u_list` 0x522710–0x5228b7 | F24 `f24_info` (all 424 bytes) |
| `.bss` 0xb29a68–0xb29bff (data, 408 bytes) | F24 (tick, timer, 16-entry table) |
| `print_audio_cue_list` (dead) 0x516e48–0x5173ef | F25 settings block and code (1448 of 1460 bytes) |
| `.bss` 0xb29c00–0xb29c8b (data, 140 bytes) | F25 (status bar buffer, format buffer, seconds timer) |
| `query_all_table` (dead) 0x476afc–0x476b63 | F27 flags word, `ls_any`, `ls_status`, `ls_ctrl` (104 bytes) |
| `query_all_table` (dead) 0x476b68–0x476bcb | F28 `f28_start` (100 bytes) |
| `query_all_table` (dead) 0x476bcc–0x476d63 | F29 `f29_wake`, `f29_unlock`, `f29_go` (408 bytes) |
| `query_all_table` (dead) 0x476d64–0x476e2b | F24 `f24_post` (200 bytes) |
| `print_db_list` (dead) 0x464adc–0x464b97 | F24 `f24_blit` (188 bytes; m3pfix writes the factory bytes up to 0x464c5f, where an older F24 form reached) |
| `.bss` 0xb29f00–0xb29f03 (data, 4 bytes) | F29 (pending wake) |
| `query_all_table` (dead) 0x476e2c–0x476ec3 | F9 slider hold `sl_stop`, `sl_up`, `sl_forget`, HOLD_TICKS (152 bytes) |
| `gapless_thread` group (dead) 0x4b0008–0x4b00cb | F9 slider hold `hold_tick` (196 bytes) |
| `show_draw_test` (dead) 0x67f944–0x67f9b7 | F9 slider hold `arm` (116 bytes) |
| `right_bar_draw` 0x69d7b0–0x69d7cf | F9 `redraw` (32 bytes, after F9's body) |
| `.bss` 0xb29f10–0xb29f1f (data, 16 bytes) | F9 slider hold (timer, list, ctx, count) |
| `drop_like_song` (dead) 0x47dcb4–0x47ddcf | F30 `f30_time`, `f30_online`, the two paths, the two time words (284 bytes; the rest to 0x47e16f is free) |
| `print_db_list` (dead) 0x464828–0x464adb | F26 `f26_title`, the title table (11 × 48 bytes), the home item 9 blocks |

Still free: the rest of `query_all_table` (0x476ec4–0x476ee7, 36 bytes), the rest of `print_db_list` (0x464c60–0x464c93, 52 bytes), the rest of `get_ss_usb_charge` (0x56e088–0x56e09f, 24 bytes), the dead rest of the `decoding` pre-open log block (0x4bb7ec–0x4bb91f, 308 bytes; only B1's own code may use it, since it is dead only while B1 is on), the dead body of `mov_read_elst` after B1's jump (0x8c8518–0x8c8663, 332 bytes; only B1's own code may use it, since it is dead only while B1 is on), the rest of `show_relative_layout_test` (0x682090–0x6820a3, 20 bytes), the rest of the `show_scroll_list_view_test` group (0x682948–0x68295f and 0x682b90–0x682b9f), the rest of the `show_side_back_test` group (0x682fc8–0x682fef, 40 bytes), the rest of `show_view_pager_test` (0x683b74–0x683bc3, 80 bytes), the rest of the `gapless_thread` group (0x4b00cc–0x4b00d3, 8 bytes), the zeroed `.bss` page tail 0xb29c8c–0xb29dff (F25's scripts keep 0xb29c00–0xb29dff for F25) and 0xb29e18–0xb29ffb for data (F29 uses 0xb29f00, F9's slider hold 0xb29f10–0xb29f1f; F24's older forms used 0xb29e20), and further `show_*_test` windows (`research/tools/re/syms.py player '_test$'`, check with `xrefs.py` and `ptr.py`).

## Memory

Project memories for cross-session continuity (in Claude Code's project memory folder): `fiio-m3-pro-project`, `fiio-m3-pro-root-method`, `work-inside-repo` (scripts and reports live in the repository), `verify-ui-full-screenshot`, `name-m3-pro`, `conversations-in-claude-folder`, `eac-terminology` (cue sheet terms follow Exact Audio Copy), `two-repos-publish` (the two repositories and the publish script), `no-versions-no-deep-sleep` (released versions stay recognised; no deep-sleep wake).
