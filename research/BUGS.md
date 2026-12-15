# M3 Pro — user-reported bugs and requests (patch backlog)

← [Research index](README.md)

Source: the official FiiO forum thread "M3 Pro-Firmware download", https://forum.fiio.com/note/showNoteContent.do?id=202105171714332143107 (read 2026-12-08).

The thread has 23 replies (19 top-level posts and 4 nested replies), dated 2021-11-05 to 2022-10-07.
All are about FW1.1.1, the latest firmware, which matches this project.

On 2022-07-04 FiiO stated that FW1.1.1 is the last firmware for the M3 Pro unless a major bug appears.

## Investigation results

Each item has a full report in `research/investigations/<ID>.md`.
"In m3pfix" means a switch of m3pfix that is also on the owner's player; what was checked there is in [HANDOFF](HANDOFF.md), "The owner's player".

| # | Result | Fix approach | State |
| --- | --- | --- | --- |
| B11 | Non-UTF-8 tags are decoded with a 21-entry charset table that has only CJK code pages, and only when more than half of the bytes are non-ASCII. | Edit the table (data patch) plus a 4-byte code patch that always converts. | **Fixed** with m3pfix; confirmed on the owner's device (2026-12-08). |
| B1 | Gapless opens the next track late (5 s before the end) and lets the audio ring run dry; the last chunk of a track is lost. | Start the next track at once, keep the last chunk, wait for the ring before a format change; cue sheet ends included. | In m3pfix; gapless transitions seen in the player's log. |
| F1 | ReplayGain is never applied and has no menu row; the MP3/AAC encoder delay and padding are ignored. | Gain: new code, with a row in Play settings. Exact MP3/AAC trimming: separate work. | Gain in m3pfix, confirmed by the owner; trimming is the next item to build. |
| B2 | An SD "remove" uevent (likely around suspend/resume) clears the custom lock-screen and theme flags; "add" never restores them. | Nop two calls in `on_sd_action`. | In m3pfix; effect not confirmed yet. |
| B3 | A Custom EQ slot always lowers the sound by 12 dB, even with flat bands. | Lower it only by the largest boost. | In m3pfix; effect not checked yet. |
| B4 | No hang detection (`player_daemon` restarts only on exit, no watchdog); prime suspect is an unbounded `pthread_cond_wait` in `wait_scanner_done` on USB connect during a scan. | Bound the wait in `wait_scanner_done`. | In m3pfix; capture tool `research/tools/dev/capture_state.py`. |
| B5 | The player's own tap detection needs under 2 px of movement; the fling velocity is weak and noisy. | Adjustable touch limits; a small fling velocity allowed for file browser rows ([B5b](investigations/B5b.md)). | In m3pfix; larger tap limits (7/7/8 px) brought no measurable improvement on the player. |
| B6 | A crash looks like a reboot (`player_daemon` restarts it); likely `exit(1)` on window calls from the wrong thread, or a race on the command mailbox. | Capture first (core dump trigger), then patch per site. | Crash keeper in the m3pfix boot script and the capture tool; waiting for a caught crash. |
| B7 | No "damaged" message exists; the SD mount after insert or wake retries too little, and the `umount` before suspend can fail silently. | Longer delay and more retries (three constants). | In m3pfix. |
| B8 | The resume row is saved only at shutdown; a seek at boot waits for the demuxer without a timeout. | Read the saved row once and recreate the table; bound the seek wait to 10 s (B8b). | In m3pfix. |
| B9 | Every failure (EOF, read or decode error, missing file) is treated as "next song"; the skip limit is not applied in the play window. | Always apply the skip limit (5 files). | In m3pfix. |
| B10 | The progress maps the 4–5 % failure to the first kernel chunk; the recovery flag stays set after a failure. | Advice: a small FAT32 card, a verified zip, a charged battery; make a full backup first. | Advice only. |
| F3 | The home grid takes its icon, click handler and title from three parallel 9-entry pointer tables. | Permute the same entries in all three (data patch). | In m3pfix; the owner uses a changed order on the device. |
| F2 | Touches are dropped while the screen is off; in real suspend the touch IRQ is disabled by the driver. | Player patch for the screen-off case; the suspend case would need a kernel rebuild. | Screen-off case done and confirmed on the owner's device (optional in m3pfix); the suspend case is not planned. |
| B11b | UTF-8 tags (M4A, FLAC, ID3v2.4) were decoded a second time as CP1250, because `IsUtf8` was a heuristic for Chinese text. | Strict UTF-8 check in place of `IsUtf8`. | **Fixed**; confirmed on the device (2026-12-09). |
| F7 | The last list item sits on the bottom edge. | One empty, untappable row past the end (not in picker wheels). | **Done**; confirmed on the device (2026-12-09). |
| F8 | Dragging on the letter bar stepped one letter per 10 px instead of taking the letter under the finger. | New `handle_right_vertical_scroll` body. | **Done**; on the device (2026-12-09). |
| F9 | The "stuck box" at `#` was the strip's white accumulating over the title bar; there was no highlight of the visible items' letters and no position slider. | New `right_bar_draw` plus two caves: title-bar repaint, rounded highlight, proportional #83AE83 slider, kept at the list end. | **Done**; confirmed on the device. |
| F10 | Folders in the file browser always had the letter `#`. | Use their real sort code (2 words). | **Done**; on the device (2026-12-09). |

## Bugs

| # | Bug | Reported by (floor) | Status / notes |
| --- | --- | --- | --- |
| B1 | Gapless playback is unreliable: it often inserts a gap between tracks, even with gapless FLAC files. | Phaz0nLord (1#) | See the table above and [B1](investigations/B1.md). |
| B2 | Custom lock-screen wallpaper disappears after an hour or more and only returns after a restart. | Anza (4#), confirmed by andrija777 (4#, reply), after the FW1.1.1 upgrade | See the table above and [B2](investigations/B2.md). |
| B3 | Custom EQ makes the output much weaker and lowers clarity ("amp power goes to 1%"). | Anza (4#, and reply) | See the table above and [B3](investigations/B3.md). |
| B4 | Periodic system hangs/freezes; reflashing and different SD cards do not help. | malmixa (5#, 8#, 9#, 13#) | See the table above and [B4](investigations/B4.md). |
| B5 | Touchscreen is insensitive / not smooth, responds incorrectly. | malmixa (5#, 8#, 13#) | See the table above and [B5](investigations/B5.md). |
| B6 | Reboots while playing or when skipping/seeking to the next file. | malmixa (13#) | See the table above and [B6](investigations/B6.md). |
| B7 | The SD card is often reported as damaged although it is fine. | Paul Ross (12#) | See the table above and [B7](investigations/B7.md). |
| B8 | On power-on, resuming playback freezes on one specific song every time. | Paul Ross (12#) | See the table above and [B8](investigations/B8.md). |
| B9 | Playback stops for no reason, or songs are skipped. | Paul Ross (12#) | See the table above and [B9](investigations/B9.md). |
| B10 | Upgrading FW1.1.0 → FW1.1.1 fails at 4–5% ("Update Failed"), and no version installs afterwards. FiiO suggested trying another SD card. | xenax9 (3#) | See the table above and [B10](investigations/B10.md). |
| B11 | Accented European letters (á, é, ó, æ, ę, š, ö …) are not displayed correctly. | kris-of-lodz (10#) | Fixed (B11 and B11b, see the table above). |
| B12 | The buttons of the mark-mode bar at the bottom of the screen take many taps (the heart about one in twenty, the others about one in two; on 2026-12-14 the owner tapped all three many times, with little success). | The owner (2026-12-13) | Cause found on the player (2026-12-14, gdb on `root_view_on_touch_event`): every side-back window has a swipe-up-from-the-bottom gesture (back to Home), and `create_side_back_window` stores its zone at root view priv +0x60 = 750 (0x68a8e0), in root view coordinates (the root view starts at screen y 33). A touch-down below it (0x68ad54) puts the window in gesture state 0, so the touch never reaches a child view; a release without movement is logged as an aborted swipe (`start_new_scroll dst:0`). The mark-mode bar fills root y 699–767, so its lower 17 pixels (screen y 783–800) are dead; the measured taps on the bar landed at root y 750–765, and all seven ended as `dst:0` without reaching a button. Only the Home window (id 1, zone 801) and the playing window (id 0x14) change the zone; the edge-back zone on the left (x < 30) is not involved. Not F21: the stock bar behaves the same. Fixed: the touch goes to the button under it and a swipe up still goes to Home; every tap on the bar works (the owner). Removing the swipe altogether is the optional feature F22. See `research/investigations/B12.md`. |
| B13 | The crash keeper deletes a new crash set at once while the clock reads 2020 (it keeps the five newest sets by name, and the names start with the date). | Found 2026-12-13 | The clock restarts from 2020-01-01 at every boot (the RTC does not keep the time across a power-off), so this hits after every restart; sorting by modification time would fail the same way. Fixed in m3pfix and on the player since 2026-12-14 (boot script MD5 `6548cbb9...`, active from the next boot; no numbered set seen yet): the sets are named with a sequence number kept in `.seq` (`000001-<date>-<pid>`), the five highest numbers are kept, and the older date-only sets are removed first (tested on the player's shell, `research/work/B13/keeper_test.sh`). |
| B14 | The player's log (`/data/userfs/app.log`) reaches the file only in 4 KB chunks (minutes after a restart), and at 1 MB the player deletes it, together with the lines still in memory. | Found 2026-12-14 | Fixed in m3pfix and on the player since 2026-12-14 (log lines in the file within seconds; rotation not seen yet): a flush at every 5-second timer tick, and a rename to `app.log.1` instead of the delete; the crash keeper reads both files. See `research/investigations/B14.md`. |
| B15 | A cover embedded in an M4A file larger than 1.5 MB is skipped without a word: the Now Playing screen shows the default cover as if the song had none (the owner's album A: 3 MB, 2800 × 2800). | The owner (2026-12-15) | Fixed in m3pfix: a placeholder cover (a struck-through cover, "> 1.5 MB") when the embedded cover was skipped and no folder picture can be shown (also when the folder picture fails to load, as the owner's 3 MB progressive `album.jpg` does); on the player since 2026-12-15. The cover itself stays hidden (a progressive JPEG that large needs more memory than the player has); `front.*` is never used as a folder picture. See `research/investigations/B15.md`. |
| B16 | The clock is sometimes reset to 2020-01-01 at a restart or power-off. | Found 2026-12-15 | Cause: FiiO's `S90adb` starts the player again during every shutdown, and when `/data` is already gone that player sets its default time (2020-01-01) and writes it into the hardware clock. Fixed in m3pfix (on the player since 2026-12-15 08:40): an unreadable `def_time.cfg` no longer sets the default time. See `research/investigations/B16.md`. |
| B17 | A song without an embedded cover shows an arbitrary picture of its folder: the lookups of `folder.*` and `cover.*` never match (lower-case keys in a case-sensitive map), and `front.*` was never looked up. | Found 2026-12-15 | Fixed in m3pfix (on the player since 2026-12-15 08:40): the three lookups use the upper-case keys. See `research/investigations/B17.md`. |

## Feature requests

| # | Request | Requested by (floor) | Notes |
| --- | --- | --- | --- |
| F1 | ReplayGain and gapless playback for MP3 and AAC. | Phaz0nLord (1#) | ReplayGain done (a row in Play settings); exact MP3/AAC trimming is the next item to build; see `research/investigations/F1.md`. |
| F2 | Wake the screen by touching it (said to have been removed by FiiO). | alitriple2 (2#) | Done for the dark screen, optional (see the table above). |
| F3 | Rearrange the home-screen icons (for example move the file manager). | alitriple2 (2#) | Done, with empty slots anywhere (F12). |
| F4 | A bass-heavy / V-shaped EQ preset; widened by the owner (2026-12-15) to an EQ editor in m3pfix: edit the player's factory EQ slots visually, reorder them, save, load and reset them. | Anza (4#); the owner (2026-12-15) | To do. The seven presets are tables in the player (`eq_rate` and `eq_point`, file offsets 0x6cba50 and 0x6cbc08: five bands each, any frequency and gain, Q fixed at 1.5), so editing them is a data patch; Custom 1–3 are the files `/eq_custom_1.txt` … `_3.txt` (62 / 250 / 1k / 4k / 16k Hz, ±12 dB); renaming or reordering also needs the menu names in `res/language/*/eq`. Notes in `research/investigations/B3.md`. |
| F5 | Show the bitrate in the file information. | malmixa (5#) | Built in m3pfix (2026-12-15, on the player since 2026-12-15 08:40): the average bitrate next to the file size in Track Info; see `research/investigations/F5.md`. |
| F6 | Explain or disable the DAC low-pass filter. | DonMajo (15#) | Answered (2026-12-15): the setting picks one of the ES9218P's eight interpolation filters (register 7 bits [7:5], checked against the datasheet); it cannot be switched off. User page `docs/dac-filter.md`, report `research/investigations/F6.md`. |
| F7 | Room below the last list item, so it is easy to tap. | The owner (2026-12-09) | Done; see `research/investigations/F7.md`. |
| F8 | The letter bar at the right edge of the lists: no moving slider, and dragging does not give the letter under the finger. | The owner (2026-12-09) | Done; see `research/investigations/F8.md`. |
| F9 | The letter bar: a stuck box at `#`, no highlight of the visible items' letters, no position slider. | The owner (2026-12-09) | Done; see `research/investigations/F9.md`. |
| F10 | The big letter of the letter bar always shows `#` in the file browser. | The owner (2026-12-09) | Done; see `research/investigations/F10.md`. |
| F11 | Set the device's date and time from the PC clock. | The owner (2026-12-10) | Done in m3pfix ("Set clock from PC": `date -s` + `hwclock -w`), used on the device; see `research/investigations/F11.md`. |
| F12 | Home screen: put icons after empty slots too, so the grid can be arranged freely. | The owner (2026-12-10) | Done in m3pfix (empty slots anywhere); not yet written with a gap; see `research/investigations/F12.md`. |
| F13 | Install a custom font. | The owner (2026-12-10) | Done in m3pfix (drop a .ttf/.otf; font on `/data`, guard in the boot script); not yet installed; see `research/investigations/F13.md`. |
| F14 | Patch only FW1.1.1, but if the connected device is not on it, copy the FW1.1.1 update to the right place on it. | The owner (2026-12-10) | Done in m3pfix (copies the MD5-checked official `M3Pro.zip` to the SD card root); see `research/investigations/F14.md`. |
| F15 | Save the m3pfix settings and apply them with one click. | The owner (2026-12-10) | Done in m3pfix (`m3pfix-data\settings\my-settings.txt`); see `research/investigations/F15-F16.md`. |
| F16 | Reset everything to factory with one button. | The owner (2026-12-10) | Done in m3pfix ("Factory reset (everything)"; permanent ADB and the font stay); see `research/investigations/F15-F16.md`. |
| F17 | Cancel a running media library update. | The owner (2026-12-10) | In m3pfix (a tap on the "Updating" box calls the stock `cancel_scanning`); not checked on the device yet; see `research/investigations/F17.md`. |
| F18 | Cue sheets with one file per track (every EAC layout), and files found under another audio extension. | The owner (2026-12-11) | In m3pfix; checked in `song.db` after a library update; see `research/investigations/F18.md`. |
| F19 | Enter a cue sheet like a folder in the file browser. | The owner (2026-12-11) | In m3pfix; confirmed by the owner; see `research/investigations/F19.md`. |
| F20 | Track numbers before the tracks of a cue sheet. | The owner (2026-12-11) | In m3pfix; see `research/investigations/F20.md`. |
| F21 | No way to delete files on the player. | The owner (2026-12-11) | In m3pfix, optional; see `research/investigations/F21.md`. |
| F22 | No swipe up to Home from the bottom edge. | The owner (2026-12-14) | In m3pfix, optional; see `research/investigations/B12.md`. |
| — | Menu languages the player does not have, Hungarian first. | The owner | To do; see [`docs/menu-language.md`](../docs/menu-language.md). |

## Already solved in this project

- Slow automatic media library scan after unplugging from the PC: turn off `Settings → Update media library → Auto update` (`SYSCONFIG.UML=0`); confirmed on-device, see `FINDINGS.md`, "Media library scanning".
This was not raised in the thread; it is Ádám's own issue.
- ADB during normal use: the m3pfix boot script turns ADB-only USB back on after the player switches USB off (`research/investigations/N2.md`, "Watcher installed").
