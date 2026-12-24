# B1c — Gapless playback for cue-sheet entries

← [Research index](../README.md)

## Status

Root cause found (static analysis, checked against the owner's card and `app.log` read-only); part of the B1 switch in m3pfix; the cue sheet transitions are not tested yet.

Fixability: binary patch, the cue sheet part of B1 ([B1](B1.md), `research/work/B1/patch.json`).
Its four edits need B1's code and change two of its words, so they belong to the B1 switch.

Verdict in one line each:

- One audio file with a cue sheet: already continuous between entries of the file (confirmed in the code); B1c makes the end of the file (the last entry) hand over to the next file like B1 does for plain files.
- A cue sheet that points to one file per track: FW1.1.1 does not play such a sheet as separate files at all (every entry points to the first FILE), so there is no "next file of the same cue sheet" transition to make gapless.
- A next entry that starts later than 5 s into its file cannot be started early safely; B1c then drops the pre-opened handle so the stock end path opens the file and seeks to INDEX 01 (a gap, but the right audio, which the stock swap path gets wrong).

## Findings

Helpers: `research/work/B1c/scripts/dwtype.py` (DWARF structs), `research/work/B1c/scripts/squash_logs.py` (folds the logging boilerplate in a `dis.py` listing).
Device data pulled read-only into `research/work/B1c/` (not in git): `song.db`, `app.log`, the list of `.cue` files and their FILE/TRACK/INDEX lines.

### Structures

- `ps` is `struct new_play_service`; `ps->0x750` is `playing_song`, a `struct song` (84 bytes): `path` +0, `is_cue` +4, `is_iso` +8, `cue_info` +0x18 (a `struct cue`), `iso_info` +0x38.
- `struct cue` (32 bytes): `title`, `album`, `performer`, `rem_genre`, `audio_file` +0x10, `track` +0x14, `start_time` +0x18, `duration_time` +0x1c (both ms).
So the entry start is `song+0x30` and its duration `song+0x34`; for ISO entries the same pair is `song+0x38`/`+0x3c`.
- `ps->player` (`TPLAYER`): `av_handle` +0, `av_handle_next` +4, `time` +0x18 (position in the FILE, ms), `info` +0x20 (`MEDIAFILEINFO` from `av_get_info`), so `ps+0x38` is `info.dwDuration`, the FILE length, and `ps+0x5a` the codec type.
- `ps->cur_time` (+0x748, 64-bit) is the displayed position: `time - start` for cue and ISO entries.
- `decoding` keeps a local `struct song` at `0x150($fp)` for the pre-opened next song (path `0x150`, is_cue `0x154`, is_iso `0x158`, start `0x180`), filled by `get_gapless_next` (0x44d848): for a cue node it copies `cue->start_time`, `cue->duration_time` and `cue->audio_file` as the path.

### How cue entries are built (one audio file per cue sheet)

- Every way to a cue sheet (library scan `parser_cue_file`, folder play `parse_dir_files`/`r_parse_dir_files`, the file browser `handle_file_cue`/`handle_fl_cue`) goes through `handle_cue` (0x53bdc0).
- `handle_cue` calls `cue_open` (0x514e68) once: it parses the sheet, takes the FILE of the first track (`list->audio_file`), resolves it with `get_audio_path_by_cue_path` and returns that one path.
- `get_cue_info_list` (0x5151a4) is then called once with that path and gives every entry `audio_file = strdup(path)` (0x515564), `start_time = INDEX 01` (0x515630, `get_time_from_date`), `duration = next INDEX 01 - this INDEX 01` (0x515734), and for the last entry `file length - start` (0x51574c, from `decode_song_info_by_path`).
- INDEX 00 is parsed but never used: a pregap inside a file belongs to the end of the previous entry.
- FILE lines after the first are ignored, and the durations are taken across FILE boundaries.
For a sheet with one FILE per track (`INDEX 01 00:00:00` everywhere) every entry would point to the first file with start 0, the first nine with duration 0 and the last with the first file's length.
- The owner's card has four sheets: three single-file albums (one of them names a `.wav` that does not exist and is rejected with "cue_count is 0") and one per-track sheet (`Gazel.cue`, ten FILE lines naming `.wav` files while the card holds `.flac`); the log shows its first FILE resolved alone and the sheet rejected, so those ten FLAC files are played as ordinary files (B1 applies to them unchanged).

### End of an entry inside `decoding` (0x4be5c4)

- Only in play modes 1 and 3 (repeat list, list once; the mode icons give 0 = single, 1 = repeat list, 2 = repeat one, 3 = list once, 4 = shuffle), only for cue or ISO entries and only while `time < file length`: when `time - start >= duration`, "time pass".
- "time pass" (0x4be728): `strdup(path)`, `get_list_next_song(playing_song)` (the song struct is advanced in place), then `strcmp(new path, old path)`.
- Same path, "is the same song" (0x4bf150 to 0x4bf40c): no reopen, no seek (no 0x207), no 0x205, no flush; `clean_play_info`, `copy_code_info`, `av_ioctl(handle0, 0x203)` (PLAY on a playing handle: `av_task_play` returns at once when `+0x3fc == 2`), `av_delay(30)` on the control thread, `time = new start`, `notify_client_start`.
The audio stream is untouched, so the claim holds: the one-long-file case is continuous.
- Different path, "reopen the file" (0x4be978): `release_decoder_handler(handle0)` at 0x4beb3c (handle1 is neither released nor used, and the pre-open flag `0x41($fp)` stays set), `drop_caches(3)`, `request_decoder_handler(path)`, 0x201, 0x202, `av_get_info`, then for a cue entry `av_ioctl 0x207` to `start` (0x4bee80), for an ISO entry the seek plus the DSD output setup; then the "is the same song" tail sends PLAY.
So an entry that starts at a non-zero position is seeked on the freshly opened handle before PLAY, with the ring of the closed stream still holding its tail.
- In stock FW1.1.1 this path runs only when the list successor lives in another file and the current entry ends before its file does: a list that is not in file order (a library view sorted by title, shuffle does not get here) or a file whose header length is longer than the length the cue parser read.
- Modes 0, 2 and 4 (0x4bf414): at the entry end, mode 2 seeks handle0 back to `start` (a stock seek with its flush), the others set state 7 and the normal end path (`wait_song`, then `loop` opens the next song and seeks to its start, 0x4b8320) runs.
- A last entry ends with its file: `time` reaches the file length before `time - start >= duration` (both come from the file header), so it ends through the STOP of the stream (0x4bbca4), like a plain file.

### Pre-open and swap for cue entries

- The pre-open (0x4bb474) tests `ps+0x38 - ps+0x18 < 5000`, the FILE length minus the FILE position, so for a cue entry it fires in the last 5 s of the audio file, which is the last entry (or the last two if the last entry is shorter than 5 s), with the list successor from `get_gapless_next`.
- B1 opens the next file there, as stock does, but sends no PLAY when the current song is a cue or ISO entry.
- The swap path (0x4bbe6c) never seeks: it makes handle1 the current handle, sets `time = 0`, PLAYs and advances the song.
A next cue entry that starts later in its file is therefore played from the start of the file under the next entry's name (stock, with Gapless on), for example a shuffle pick of track 5 of a single-file album, or the short last entry of a file being played again.
- After a "reopen the file" with a pre-opened handle1 (stock), handle1 stays open, the flag stays set, and at the next STOP the swap plays handle1, which is the song that was just reopened: that song would play twice (stock, rare, see above).

### Why a pre-opened handle cannot be seeked

- `aeater_init` (at `av_open`) starts `audio_play_task` and `pcm_play_task` at once, so a SEEK on the pre-opened handle is executed immediately.
- `av_player_task` passes SEEK (command 6) to the audio object; `audio_play_task` (0x8a4fac) calls `av_wo_reset`, which is `alsa_av_wo_reset` (0x8a17d8): command 6 to the one global `audio_alsa_iis`, without looking at which stream is the head.
- Command 6 drops the ALSA buffer and clears the shared ring, so a seek of the next handle during the last 5 s would cut about 1-1.7 s out of the current track.
- Playing the next file from 0 is what the stock swap path does anyway; with a start of up to a few seconds it is the right music (the pregap or the lead-in of the next disc) and only the clock is early, because `cur_time = time - start` is negative until INDEX 01 is reached; the entry end is computed from `start + duration` and stays right.
With a start of minutes it is the wrong music, so the early start is limited.

## Proposed fix

B1c (code and emulation in `research/work/B1c/scripts/gen_cue_gapless.py`, which `research/work/B1/scripts/gen_gapless.py` imports to build the whole switch into `research/work/B1/patch.json`; apply and list with `research/work/B1/scripts/apply_check.py`):

1. Let a cue entry start the next file early: B1's own test "current song is a cue or ISO entry" becomes "current song is an ISO entry".
The queued next stream only becomes the head when the current stream reaches the end of its file, and the pre-open only happens in the last 5 s of that file.
2. Decide per next song (cave `cue_play_next`):
   - an ISO entry: no early PLAY (stock);
   - not a cue entry: PLAY (exactly B1);
   - a cue entry starting at most 5000 ms into its file: PLAY from 0 (the pregap plays between the tracks);
   - a cue entry starting later: release the pre-opened handle and clear `ps->handle1`, so the end of the current file takes the stock end path that opens the file and seeks to INDEX 01 (a gap, the right audio).
3. "Reopen the file" (0x4beb3c): call B1's `release_cur_and_next` instead of `release_decoder_handler`, so a pre-started (or merely pre-opened) next handle is released first and cannot become the head; and clear the pre-open flag `0x41($fp)` in the delay slot so the reopened file is pre-opened again 5 s before its end.

DSD stays excluded by B1's codec tests (current and next codec 0x16-0x18), and ISO by the flag tests.
Non-cue playback is unchanged: with neither song a cue or ISO entry, `cue_play_next` sends the same `av_ioctl(next, 0x203, 0)` B1 sent, and the reopen path is only reached from cue and ISO entries.

## Patch

Four edits inside the Gapless switch; stock + the whole switch MD5 `04939a6fd3f38c08d1783ca380e8bcf0`.

| VA | Bytes on | Change |
| --- | --- | --- |
| 0x4bb74c | B1 word (edit A) | `or $v1,$v1,$a0` → `nop`: only `is_iso` of the current song blocks the early PLAY. |
| 0x4bb77c | B1 word (edit A) | `jal av_ioctl` (PLAY) → `jal cue_play_next`; the delay slot still sets `$a1 = 0x203`, `$a2 = $a3 = 0`. |
| 0x56e048-0x56e087 | stock (free cave) | `cue_play_next`, 16 words. |
| 0x4beb3c-0x4beb43 | stock | `jal release_decoder_handler; nop` → `jal release_cur_and_next; sb $zero,0x41($fp)`. |

The words 0x4bb74c and 0x4bb77c are inside B1's edit A (0x4bb6f8-0x4bb7eb, with B1's format check), so `research/work/B1/patch.json` and m3pfix have that edit with both changes merged; the other two edits sit on stock bytes.
Code cave: 0x56e048-0x56e087 (64 bytes) in the dead `get_ss_usb_charge`; 0x56e088-0x56e09f (24 bytes) and the whole 0x67ff54-0x67ffeb stay free.
The generator checks the cave is dead (no branch, `lui`/`addiu` address or stored pointer into 0x56dfb0-0x56e09f), that nothing branches into the reopen delay slot, every `orig` against stock + B1, and (in `gen_gapless.py`) that no range of the switch overlaps any other `research/work/*/patch.json` or `src/mods.c` array (B11 included).

`cue_play_next` is called from B1's edit A with `$a0` = the next handle and `$fp` = the frame of `decoding`, and returns to B1's `b 0x4bbc94`:

```
56e048: lw $v0, 0x158($fp)        next is_iso
56e04c: bnez $v0, 0x56e080        -> return, no PLAY
56e050: lw $v0, 0x154($fp)        next is_cue
56e054: beqz $v0, 0x56e078        -> PLAY
56e058: lw $v1, 0x180($fp)        next start (ms)
56e05c: sltiu $v1, $v1, 0x1389    start <= 5000
56e060: bnez $v1, 0x56e078        -> PLAY
56e064: nop
56e068: lui $v0, 0xaf
56e06c: lw $v0, 0x1424($v0)       ps
56e070: j 0x4ab7f0                release_decoder_handler(next)
56e074: sw $zero, 4($v0)          ps->handle1 = 0
56e078: j 0x418d20                av_ioctl(next, 0x203, 0)
56e07c: nop
56e080: jr $ra
56e084: nop
```

Emulation in the generator (small MIPS interpreter over B1's edit A as patched plus the cave, and over the reopen site plus B1's `release_cur_and_next`):

- Plain files, current and next: 0x202, 0x201, PLAY, exactly as B1.
- Current cue entry, next a plain file, a cue entry at 0, at 2000 ms and at 5000 ms: PLAY.
- Next cue entry at 5001 ms or 180 s (current cue or plain): the next handle is released with `ps->handle1` already 0, no PLAY.
- Current or next ISO, both files DSD (0x16, 0x17, 0x18), no media object: no PLAY, as B1.
- A next file of another sample rate, channel count or PCM/DSD kind (also after a cue entry, and for a next cue entry): B1's format check releases it before any `av_ioctl`, and the normal path opens it (and seeks to INDEX 01 for a cue entry).
- Reopen: with a next handle, it is released and cleared first, then handle0; without, only handle0; `0x41($fp)` is 0 afterwards; `$sp` and `$fp` restored.

Run: `python -E -P research/work/B1/scripts/gen_gapless.py firmware/rootfs/out/usr/project/bin/player research/work/B1/patch.json` (it runs this emulation too).

### What becomes gapless and what does not

- One file + cue sheet, entry to entry inside the file: continuous already (stock), Gapless setting not needed; in modes 1 and 3 only.
- Last entry of a cue file to the next item (the next album's file, a plain file, or track 1 of the same file in repeat-list mode): gapless with B1c when the next item starts within 5 s of its file and both have the same sample rate and channel count, like B1.
- A pregap inside a file is played at the end of the previous entry (stock); a pregap of up to 5 s at the start of the next file is played before the next entry, with the clock up to 5 s early during it.
- A next entry that starts later in its file (a shuffle pick, a short last entry of the same file): a gap, but now the right audio from INDEX 01 instead of the start of the file.
- An entry whose list successor is in another file while the entry ends inside its file (a list not in file order): still the stock reopen (a gap); handle0 would have to stop at the exact entry end, which the AV layer cannot do.
- A cue sheet with one FILE per track: not supported by FW1.1.1 (all entries point at the first file); the files themselves play as ordinary files with B1.
- Shuffle and single mode end every cue entry through the normal end path (a gap, stock); repeat-one seeks back (stock).

### Risks and side effects

- The clock during an early-played pregap of up to 5 s is negative (`time - start`); how the player window prints a negative time was not traced; the entry end and the next switch are not affected.
- `drop` costs the gap that Gapless off has; it only happens when the next entry starts after 5 s, where the stock swap would have played the wrong audio.
- The re-armed pre-open after a reopen gives the reopened file the normal Gapless treatment at its end (stock skipped it).
- Everything else as B1 (two decoders for the last seconds, a seek or pause in the last 5 s, format changes).

## Proposed on-device tests

Write B1 with m3pfix; stock + the switch can be compared without installing: make `player_b1.bin` with `research/work/B1/scripts/apply_check.py`, `adb push player_b1.bin /tmp/` and `adb shell md5sum /tmp/player_b1.bin` must print `04939a6fd3f38c08d1783ca380e8bcf0` (the installed player carries more mods, so its own MD5 differs).
Gapless on (Settings, Playback, `GAP=2`), play mode "list once" or "repeat list".

1. An album as one FLAC + cue (for example `Elva - Quiet Fires and Distant Bells_flac.cue` or the Moon Harbor sheet, which has an INDEX 00 pregap at 31:19:05): every track change inside the file must be seamless, also with Gapless off; the title and clock must change at the track boundaries.
2. The last track of that album followed by another album in the same folder list (another FLAC + cue, or plain FLAC files of the same sample rate): no gap at the change of file; `app.log` shows `gapless_next->` about 5 s before `end of the song`, and no `reopen the file`.
3. Repeat list on a single FLAC + cue album: the change from the last track back to track 1 must be seamless.
4. A cue sheet with one FILE per track (`Gazel.cue` after renaming its `.wav` names to `.flac` on a PC, or any such sheet): the player lists only the first file's entries or rejects the sheet; check which, and that the plain FLAC files of the album play gaplessly with B1 (no change expected from B1c).
5. Pregaps: a single-file cue whose track 1 has `INDEX 01` after 00:00:00 (for example 00:02:00) played after another album: the transition is seamless and the clock shows a short negative or odd time for those seconds; note what the player window prints.
6. Shuffle with a single-file cue album and Gapless on: the next random track must start at its own beginning (with a gap), not at the start of the file; the stock player with Gapless on would start the file from 0.
7. DSD (DSF, DFF, an ISO) and a plain FLAC album: behaviour exactly as described in B1.
8. Press Next, Previous or Stop during the last 5 s of the last track of a cue album: the chosen track must start without a burst of the following album.
9. Logs (read-only): `adb pull /data/userfs/app.log`; look for `time pass`, `is the same song`, `reopen the file`, `gapless_next->` and `av open next failed`.

## Open questions

- How the playing window shows a negative position during an early-played pregap (test 5).
- Whether the header length read by the cue parser (`decode_song_info_by_path`) and by `av_get_info` can differ enough to make "time pass" fire before the end of the last entry (then the reopen path runs; with B1c it is safe, but the transition has a gap).
- Supporting cue sheets with one FILE per track would need the cue parser to keep each track's FILE (`cue_open` and `get_cue_info_list`), a larger change than this patch.
