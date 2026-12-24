# F28 survey: from the saved resume record to the start of playback (FW1.1.1 player, static)

Scratch for [F28](../../investigations/F28.md).
Generator: `scripts/gen_f28.py` (uses `scripts/f28_asm.py`); its output is `gen_output.txt`.

## 1. Boot path

- `show_new_home_win` (call at 0x5afd78) → `init_memory_play` 0x4336c8: resume mode `p_config+0x10` (`PLAYCONFIG.RM`); 0 = off returns.
- `load_memory_play` 0x43365c: `SELECT * FROM MEMORY_PLAY`, callback `load_mp` 0x431ec0.
- `load_mp`: "song" (1) forces the position to 0, "position" (2) keeps it; one of `memory_play_through_db`, `memory_add_recent_song`, `memory_add_like_song`, `memory_add_play_list_song`, `memory_add_file`, `memory_play_m3u_file`.
- Each calls `setup_memory_start(pos)` 0x4c6a1c: `ps+0x7a5 = 1` (memory-start flag), `ps+0x7a8 = pos` (ms in the track), then queues the song (`add_file` / `play_through_db` ...), which wakes the play thread.
- `setup_memory_start` has these six callers only, all called from `load_mp` only (`xrefs.py`), so `ps+0x7a5 == 1` means "the power-on resume" and nothing else.
- B8 (0x4338f8, 0x433950, 0x4339b0) only changes what happens to the row after `load_memory_play`; it does not touch this path.

## 2. The play thread (`loop` 0x4b4574, `new_play.c`)

- Opens the song (`request_decoder_handler`), configures the output, then:
- 0x4b82e8: if `ps+0x7a5 == 1`: `av_ioctl(h, 0x207 seek, offset + ps+0x7a8)`; cue: `song+0x30` (0x4b8350), iso: `song+0x38` (0x4b83c0), plain file only if the position is not 0 (0x4b8418).
  Synchronous; B8b bounds the wait (10 s).
- 0x4b8a6c `av_ioctl(h, 0x202)`, 0x4b8aa8 `av_ioctl(h, 0x201, player_notify_proc)`.
- **0x4b8acc `av_ioctl(h, 0x203, 0, 0)`: the start.**
  `av_ioctl` → `av_task_play` 0x875358 → worker command 4 → its components get control 4 and state `+0x3fc = 2` (playing).
- 0x4b8ad8 `av_delay(100)`; 0x4b8b14 `ps+0x6c4 = 1`; `notify_status`.
- 0x4b8b28: if `ps+0x7a5 == 1`: `ps+0x748 = ps+0x7a8`, clears `ps+0x7a5` and `ps+0x7a8` (log `memory finish set up the cur time`).
- 0x4b8db0 `av_delay(50)`, 0x4b8db8 `player_win_handler` (shows Now Playing when `ps+0x780` asks for it), 0x4b8dc0 `decoding`.

## 3. Play status `ps+0x6c4` (byte; `get_play_status` 0x4c2750 returns it, -1 without `ps`)

- 1 playing, 2 paused (the pause command), 7 paused by another entry into the same code (local `0x44($fp)` 0), 3 and 0 stopped or idle (`wait_song`), 8 end of the list; 5 and 6 not traced.
- `player_play_pause_wrap` 0x4ceb54 (play key, `on_play_pause_key_handle` key 0xa4): 2 → `resume_play`, 8 → `play_jump_to_start`, 1 → `pause_play`.

## 4. The stock pause

- `pause_play` 0x4c30d4: only when status 1: `ps+0x6c8 = 2` (command), `ps+0x6d0 = 1` (command flag), `wait_cmd_done` (5 s timed wait for `signal_cmd_done`).
- `resume_play` 0x4c3c70: when status is 3, 2, 6 or 7: `pthread_cond_signal(ps+0x6d8)`; then `av_delay(60)`.
- `play_new_file` 0x4c1c2c: `ps+0x6c8 = 3`, `ps+0x6d0 = 0`, and signals `ps+0x6d8` when the status is 2, 3, 0, 5, 6 or 8.
- `wait_cmd_done` 0x4c7638 also signals `ps+0x6d8` when the play thread is waiting there (`ps+0x81c`).

## 5. `decoding` 0x4bab54

- One pass every 50 ms (`av_delay(50)` 0x4bb070): time update (`ps+0x18`, absolute ms, written by `player_notify_proc`), A-B repeat, gapless pre-open, end-of-song flag `ps+8`, then the command switch at 0x4bc880 (table 0xa03214).
- Command 2 (0x4bcdfc, log `cmd pause`): `ps+0x6c8 = 0`; `set_dac_mute`; status 2; `av_ioctl(h, 0x205)` (`av_task_pause`, worker command 3, state 3); `notify_status`; `signal_cmd_done`.
- Without headphones and without an output strategy (`get_headset_status() == 0`, `ar_manager_get_current_strategy() == 0`), or after an output change, it also releases the decoder(s), `request_close_pcm_device`, `close_dac_device`.
- `pause_play_thread` 0x4c24ac: `pthread_cond_wait(ps+0x6d8, ps+0x708)`.
- After the wake: `set_dac_unmute` (with headphones); without them the decoder is reopened, `av_get_info`, 0x202, 0x201, `av_ioctl(h, 0x207, ps+0x18)` (log `resume time:%ld`, 0x4bd800).
- Then (0x4bd9bc) the pending command: 0 → 0x4bdff4: status 1, `notify_status`, `av_ioctl(h, 0x203)`, `ps+0x6d0 = 0` (0x4be320); 8 jump, 0xa stop short, others → the switch (3 new file: leave `decoding`).

## 6. The patch

`loop` 0x4b8acc `jal .pic.av_ioctl` → `jal f28_start` (cave 0x476b68, the rest of `query_all_table`).

At the power-on resume (`ps+0x7a5 == 1`) and with no command pending (`ps+0x6c8 == 0`), `f28_start` does not start the decoder, sets `ps+0x18` to the seek target, and posts the pause command as `pause_play` would (`ps+0x6d0 = 1`, `ps+0x6c8 = 2`).
`decoding` then pauses through its own case 2 on its first pass, and every later event (play key, another song, output change, power-off save) runs the stock paused-state code.
Otherwise it jumps to `.pic.av_ioctl` with the same arguments: the stock start.

## 7. Alternatives not taken

- Waiting inside the hook (status 2, `pause_play_thread`, then start): a command arriving during the wait (another song, `stop_short`, output change) would come back to the start path and play a moment of the old song before `decoding` sees the command.
- Starting and pausing at once: up to 150 ms of audio (`av_delay(100)` + `av_delay(50)` before the first command check).
