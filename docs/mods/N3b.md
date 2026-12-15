# N3b — Save every setting without a power-off

| | |
| --- | --- |
| m3pfix switch | "Save every setting without a power-off" (Bug fixes page), `MOD_AUTOSAVE` |
| Kind | Fix; in the "Bug fixes only" and "Recommended" presets |
| Changes | 2 edits in `/usr/project/bin/player`: `get_fast_save_pow` rewritten in place (0x425d2c–0x425d73; its only caller is the 5-second system timer) and 280 bytes of new code (`n3b_autosave`) in the dead tail of the `show_scroll_list_view_test` group (0x682ba0–0x682cb7, after F19); 12 bytes of `.bss` (0xb29a10–0xb29a1b) |
| Takes effect | After the restart that follows the write |
| Undo | Untick and "Write to player": the factory bytes are written back |
| Device status | On the owner's player (player MD5 `14d8c1e02080124973652ecdbf7f8949`, 2026-12-15), N3's bytes included; four changed settings reached `song.db` within 15 seconds (2026-12-13) |
| Sources | [`research/investigations/N3b.md`](../../research/investigations/N3b.md) (the full settings table), [`research/work/N3b/scripts/gen_autosave.py`](../../research/work/N3b/scripts/gen_autosave.py), [`research/work/N3b/patch.json`](../../research/work/N3b/patch.json) |

## What changes for the user

The player keeps its settings in memory and writes them to `/data/userfs/song.db` only through explicit save calls.
A restart that is not a normal power-off (a crash, a flat battery, m3pfix stopping the player for a write) therefore loses settings that were not saved yet:

- saved only when the menu is left: every choice in Play settings and System settings (Gapless, Balance, Play mode, Resume, Filter, Folder jump, Max volume, Backlight time, Power saving, Lock screen, Output, USB mode, 12/24-hour clock);
- saved only at a normal power-off: the volume, the Bluetooth volume, the play mode changed on the Now Playing screen or the toolbar, the status bar brightness, Bluetooth on/off, Auto update and the resume point;
- already saved at once: the language, the EQ and custom EQ, vehicle mode, the volume-key function, the theme and pictures, favourites, play lists, paired devices, date and time.

With N3b, all of the first two groups are saved 5 to 10 seconds after the last change, once per change.

## How it works

- The 5-second system timer calls `get_fast_save_pow`, which nothing else uses; with N3b that function posts one action to the UI thread (message 0x186a7, the player's own way to run a function there).
- The action hashes the whole system configuration, the whole play configuration, both volumes and the Bluetooth state.
When the hash differs from the last saved one and has stayed the same for one timer tick (so a volume being turned is saved once it settles), it calls the player's own `save_sys_config` and `save_play_config` (and `bluetooth_save_last_status` when that changed).
- It saves only while the player is in its normal running state, never during the power-off save or while the database is closed.

The switch also holds [N3](N3.md)'s three words (0x69fef0–0x69fefb), so Auto update is saved at the tap.
Patched alone (N3b with N3) onto the stock player the file has MD5 `c10e6b1f036288c6f6e96a6839cf1444` (`tests/test_mods.c`).

## Risks

- One database write per settled change on the data partition (NAND); a volume being turned causes one write after it settles, not one per step.
- The resume point (B8) is still written at power-off only; N3b does not change resume.

## Tests on the device

The tests are in [`research/investigations/N3b.md`](../../research/investigations/N3b.md): change a setting of each kind, wait 10 seconds, stop the player the way m3pfix does, and check that the setting survived.
