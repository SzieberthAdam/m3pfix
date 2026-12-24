# F29 survey: screen wake, unlock and the Now Playing window (FW1.1.1 player, static)

Scratch for [F29](../../investigations/F29.md).
Generator: `scripts/gen_f29.py` (uses `scripts/f29_asm.py`); its output is `gen_output.txt`.

## 1. The Now Playing window

- Its window id is 1, not 0x14 (0x14 is the lock window `ID_WIN_LOCK_SCREEN`, F26).
  B12's "window 1 (801)" is Now Playing; the lock window's `on_remove` 0x667d9c tests the window below for id 1 too.
- The home item "Now playing" (`main_item_click` 0x5adac4, case 2 at 0x5adb10): if `get_play_status()` is 3 or 8, `show_song_win_list`; otherwise `show_new_playing_win` 0x5893b0.
- `show_new_playing_win` only posts `send_msg(0x186a7, show_playing_win_action, 0)`; the UI thread runs the action.
- `show_playing_win_action` 0x58a4fc (`new_playing_win.c`): if `find_win_by_id(1)` exists it only logs "window play have been showed" and returns, without bringing it to the front; otherwise it builds the window (`create_side_back_window`, title, controls, cover/lyrics, A-B view, id 1 at +0x40, callbacks `on_playing_create`, `on_playing_remove`, `playing_win_msg_handle`, `on_playing_resume`, `on_playing_pause`, side-back scroll callbacks) and `show_window`s it on top.
- The player thread's `player_win_handler` 0x4cb634 (when `ps+0x780` asks) also goes through `show_new_playing_win`: the stock never stacks a second window 1, and never raises a buried one.
- Windows opened from Now Playing (calls in 0x586000–0x5a3000): EQ, file browser, favourites, song lists, play lists, recent, song info, add to play list, volume settings, and dialogs (`show_def_msg_dlg`, `show_select_dialog`, ...).
  So window 1 can be buried under these.

## 2. The window stack (`window_stack.c`)

- `app_data` (0xaf10a0) +4 points to a TAILQ head {first, last}; a window links at +0x10 (next) and +0x14 (prev); the id is at +0x40; the first is the bottom (Home), the last the top.
- `get_cur_window` 0x471e10: the last (top) window; `find_win_by_id` 0x47226c: a walk from the first.
  Both log and print a stack trace when called outside the UI thread, but still return.
- `dismiss_window_wrap(win, arg)` 0x470b70 → `dismiss_window` 0x46fc4c (via `send_sync_msg` off the UI thread): pause callback (+0x20) if resumed, `remove_window`, `destroy_window`, then `on_resume` (+0x1c) of the new top window unless a dialog covers it, and `refresh_screen`.
- `back_to_home` 0x53dac0 (the swipe up): under `lock_app_mtx`, repeatedly takes the top window; Home (id 2) is unlinked, any other is `dismiss_window_wrap(win, 0)`; at the end Home is put back at the bottom.
  This is the stock way to close the windows above another one; F29 uses the same call, top first, and stops at window 1.
- `dismiss_unreachable_win` (USB) dismisses windows 1, 0x2a, 0x12, 0xa, 6 by id wherever they are.
- `get_cur_dialog` 0x42c668: `*(*(d_manager+0x20)+4)` word 0, the top dialog (dialogs are a separate stack).
- `refresh_screen` 0x424760 posts message 0xb1; `dist_message` drops 0xb1 while the screen is off (F2), so nothing is drawn until the screen is on.

## 3. Screen-on paths

| Path | Where | Lock screen | F29 |
| --- | --- | --- | --- |
| Power key, screen off (also F2's touch wake, `screen_on_msg_handle`, `bt_sink_power_key_handle`, all via `power_key_screen_action`) | `power_key_screen_action` 0x4a0540: screen status not 1 → 0x4a0dfc; screen off → 0x4a0fc0: `set_backlight_normal` (0x4a0fd4), `set_screen_status(1)`, `send_msg(0x186b2)`; runs on the UI thread | the lock window built at the screen off is already on top | hooked at 0x4a0fd4 |
| Power key single click with `sys_config_get_dc_funtion() == 0` and app status 1 | `power_key_callback_action` 0x4a26b4 | — | not hooked: app status 1 is the factory standby (`fn_EnterStanbdyStatus`) |
| App status 2 (charging window), screen on | 0x4a0b7c | — | not hooked |
| Headphones plugged in with the screen off | `main_msg_handler` 0x422c38–0x422c84 | — | not hooked (not a user wake) |
| Charger plug/unplug, poweroff dialog, shutdown, splash, charge window, factory | `on_ac_event`, `off_ac_event`, ... | — | not hooked |
| Wake from suspend (`app_sleep`) | 0x468784 | — | not hooked: suspend needs app status 0 and nothing playing |

Screen off: the power key (`lcd_screen_off`, after `show_lock_screen` when "Lockscreen clock" is on and the lock is not up) and the timeout (`timer_cb`: `show_lock_screen_wrap` then `screen_off_action`).
In both, with "Lockscreen clock" on, the lock window is built before the screen goes off, so it is on top at the wake.

## 4. The unlock

- `content_view_destroy` 0x6681b4 of the lock window (stored pointer at 0x6676ec in `show_lock_screen`), during `destroy_window` (the window is already unlinked): frees its resources, `set_lock_screen_status(0)` at 0x668854 (a0 = 0 set at 0x668850), then `show_m5_home_win` if none of windows 2, 0x1e, 0x13 exists.
- `set_lock_screen_status` has two callers: here and `lock_screen_on_create` (status 1).
- Inside a window's destruction F29 does not touch the stack; it posts its action, which runs after `dismiss_window` has finished (stock Home included).

## 5. The play status

`get_play_status` 0x4c2750: `ps+0x6c4` (byte), -1 without `ps`; 1 playing, 2 and 7 paused, 3 and 0 stopped, 8 end of the list ([F28 survey](../F28/survey.md)).
F29 acts on 1 only.

## 6. Other guards (from `show_lock_screen` and the power key)

- `get_app_status` 0x424ed4 (`app_data+0x44`): 0 normal; 1 factory standby, 2 charging window, 3 sleep, 4 USB modes; F29 needs 0.
- `get_lock_screen_status` 0x425c4c (`app_data+0x80`, -1 without `app_data`).
- `check_scanning` 0x4e7b34 (`is_scanning` 0xaf1495).
- A dialog up (`get_cur_dialog`): left alone.

## 7. Cave and data

- `query_all_table` 0x476afc–0x476ee7 (dead, re-checked by the generator); F27 0x476afc–0x476b63, F28 0x476b68–0x476bcb, F29 0x476bcc–0x476d63 (408 bytes); free after it 0x476d64–0x476ee7 (388 bytes).
- `.bss` page tail word 0xb29f00 (beyond the last segment end 0xb29a10, below the page end 0xb2a000): the pending flag.
  F25 claims 0xb29c00–0xb29dff, F19 0xb29e00–0xb29e17, F2 0xb29ffc.

## 8. Alternatives not taken

- Calling the action synchronously in the wake hook (before the backlight): the result is the same, since nothing is drawn while the screen is off (0xb1 dropped) and the posted action runs before the posted 0x186b2; posting is also safe from a non-UI caller.
- Doing it at the screen off: the play state can change while the screen is off (end of the list, pause by the play key), and with the lock window up a window cannot be put below it.
- Dismissing only window 1 and opening a new one on top: the windows that were above it would stay below the new Now Playing.
- Acting at every unlock: an F26 lock (tapped with the screen on, no wake) would then also switch to Now Playing; the pending flag limits it to an unlock after a wake.
