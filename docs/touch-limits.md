# Touch limits (B5)

| | |
| --- | --- |
| m3pfix control | "Touch limits": four values with "-" and "+" buttons, `TOUCH_TAP`, `TOUCH_BUTTON`, `TOUCH_LIST`, `TOUCH_FLING` (B5b) |
| Kind | Setting (three numbers in pixels and one speed limit); not touched by the "Recommended" and "Bug fixes only" presets; "Factory reset (everything)" and the "Factory values" button set the factory values |
| Changes | Up to 5 instruction words (20 bytes) in `/usr/project/bin/player`, in four places: 0x6101fc, 0x610210, 0x618f14 and 0x694b88–0x694b8f; for the fourth value, an 18-word block in each of `item_touch_event` (0x69f954) and `scroll_text_touch_event` (0x6980a4) |
| Factory values | Tap 1 px, buttons 2 px, list scroll 1 px, file browser rows 0 |
| Ranges | Tap 0 to 20, buttons 0 to 20, list scroll 1 to 20, file browser rows 0 to 10 |
| Takes effect | After "Restart player": the write stops the player, which starts again only with the reboot |
| Undo | "Factory values" (or set each value back to its factory value) and "Write to player": the factory bytes are written back |
| Device status | The B5 design 7/7/8 was written to the owner's device on 2026-12-09; a tap test showed no measurable improvement, and the factory values were written back the same way; the device is at the factory values. The effect of the limits on the real feel is not proven |
| Sources | [`research/investigations/B5.md`](../research/investigations/B5.md), [`research/investigations/B5b.md`](../research/investigations/B5b.md), [`research/work/B5b/patch.json`](../research/work/B5b/patch.json), [`research/work/B5/patch.json`](../research/work/B5/patch.json), [`research/work/B5/scripts/apply_check.py`](../research/work/B5/scripts/apply_check.py), [`src/mods.c`](../src/mods.c) (`touch_read`, `touch_write`) |

## What changes for the user

The player decides after every touch whether it was a tap (a click) or a movement (a scroll or a drag).
It does this by adding up how far the finger moved during the touch.
In the factory player the limits are very tight: a tap whose finger moves by 2 px in total in either direction is no longer a tap, and a list starts scrolling after 1 px of vertical movement.
A fingertip on a capacitive panel easily jitters that much, so such a tap can be lost; this was the suspected cause of "the touchscreen is insensitive" (B5).

m3pfix lets the owner set the three limits separately:

- "Tap: most views": list rows, home icons, text, sliders, the view pager.
A touch counts as a tap if the summed sideways movement and the summed up/down movement are each at most this many pixels.
- "Tap: settings, buttons": settings rows and text buttons.
A touch counts as a tap if the summed movement in both directions together is at most this many pixels.
- "List scroll start": scrolling lists (song, file and settings lists).
A list starts to scroll vertically when the summed up/down movement exceeds the summed sideways movement by at least this many pixels.
- "Tap: file browser rows" (B5b): file browser rows and scrolling text (the play-screen title, the picture viewer, the e-book view).
These take a tap only if the finger's speed at release is at most this value, sideways and up/down; the factory player demands exactly 0.
The speed is `trunc(6 * dx / ms)` from only two samples (the last smoothed one and the raw release point, `loop_touch`), so a 1–2 px residual at release already gives 1, and the tap is lost: this is the likely real cause of "taps not taken" in the file browser.
0 writes the factory code; 1 or more writes the rewritten test with that limit (the design value is 2).

Larger values make taps more forgiving; in lists they also add a dead zone before the list follows the finger.

## How the stock player works

### Input chain

- The touch IC is a Hynitron `cst3xx` on I2C `1-001a` (`/dev/input/event0`), single-touch only.
The kernel driver has no sensitivity or threshold setting.
- MiniGUI reads no touch itself (`ial_engine=dummy`).
The player's own thread `loop_touch` (0x643558) reads the panel through tslib (`/etc/ts.conf`: `pthres pmin=1`, `dejitter delta=240`, `linear`).
- `loop_touch` sends 0x186aa for a down or a move (only when x or y changed), 0x186ab for the release and 0x186ac for the fling, which carries the release velocity.
- The views decide tap or movement in their touch handlers.
There are three independent decisions, and these are the three limits.

### The three decisions

`def_deal_my_touch_event` (0x60fde4), the generic view-group handler:

- It is the touch handler of text views, item views, linear layouts, the home-screen items, seek bars, the view pager, the main list content view, the picture view and others (19 references, per the investigation).
- On every move it adds |dx| to `obj+0xc8` and |dy| to `obj+0xcc` (path length, not displacement).
- At the end of the touch the click callback fires only if both sums are below 2: `slti $v0, $v0, 2` at 0x6101fc (sum |dx|) and at 0x610210 (sum |dy|), each followed by `beqz $v0, 0x61025c` (no click).
- So the factory limit is "at most 1 px per axis".

`click_able_touch_event` (0x618c60), the settings rows (about 40 row builders) and `create_text_button`:

- The click needs the path length `sum(|dx| + |dy|)` at `ctx+4` below 3: `slti $v0, $v0, 3` at 0x618f14, followed by `beqz $v0, 0x618f8c`.
- So the factory limit is "at most 2 px in total".

`on_list_view_touch_event` (0x694884), the scroll list view:

- On every move it adds |dx| to `ctx+0x50` and |dy| to `ctx+0x54`.
- While the gesture is undecided (mode `ctx+0x4c` = 0), it switches to horizontal mode 2 (back-swipe) if `sum|dx| > sum|dy| + 10` (0x694b3c), and to vertical-scroll mode 1 as soon as `sum|dx| < sum|dy|` (0x694b80–0x694b94).
- In mode 1 the release starts a fling scroll and the row under the finger gets no event at all.
Only in mode 0 does the list send the row a synthesized down and release at the release point, then the fling message.
- So inside lists the row's own tap limit never matters (the row sees no movement); this list decision is the real tap killer for list rows, and in the factory player 1 px of net vertical jitter is enough to turn a tap into a scroll.

The stock list test, as compiled (`-O0`, with a redundant reload of the context pointer):

```text
694b80: lw    $v0, 0x1c($fp)     ; ctx
694b84: lw    $v1, 0x54($v0)     ; v1 = sum|dy|
694b88: lw    $v0, 0x1c($fp)     ; ctx again (redundant)
694b8c: lw    $v0, 0x50($v0)     ; v0 = sum|dx|
694b90: slt   $v0, $v0, $v1      ; sum|dx| < sum|dy| ?
694b94: beqz  $v0, 0x694bb0      ; no: stay undecided
```

Left alone: the fling velocity and its gain (float 6.0 at 0xa1efac), the list fling clamp, the swipe thresholds (`|v| > 5` on the main list, `|dx| > 40` on the view pager), the horizontal back-swipe margin of 10 px, and the file browser rows, which click only when the fling velocity is exactly 0 (`item_touch_event`, 0x69f5a8; see "Interactions and risks").

## What m3pfix writes

All three limits are immediates of existing instructions; no code is added, and no control flow changes.
A value `v` is written as follows (`touch_write` in `src/mods.c`):

| Limit | Value | Address (file offset) | Word written | Instruction |
| --- | --- | --- | --- | --- |
| Tap | `v` (0 to 20) | 0x6101fc (0x2101fc) | `vv 00 42 28` with `vv` = v + 1 | `slti $v0, $v0, v+1` (sum \|dx\|) |
| Tap | same `v` | 0x610210 (0x210210) | the same word | `slti $v0, $v0, v+1` (sum \|dy\|) |
| Buttons | `v` (0 to 20) | 0x618f14 (0x218f14) | `vv 00 42 28` with `vv` = v + 1 | `slti $v0, $v0, v+1` (sum \|dx\|+\|dy\|) |
| List | 1 (factory) | 0x694b88 (0x294b88), 8 bytes | `1c 00 c2 8f 50 00 42 8c` (the factory bytes) | `lw $v0, 0x1c($fp); lw $v0, 0x50($v0)` |
| List | `v` (2 to 20) | 0x694b88 (0x294b88), 8 bytes | `50 00 42 8c kk 00 42 24` with `kk` = v − 1 | `lw $v0, 0x50($v0); addiu $v0, $v0, v-1` |

File offset = VA − 0x400000.
`slti $v0, $v0, n` is the word `0x2842nnnn`, stored little-endian; m3pfix writes only the low byte of the immediate (the high byte stays 0, which is enough for the range 1 to 21).

Why the encodings mean what the window says:

- Tap and buttons: `slti n` means "less than n", that is "at most n − 1"; so the value shown is the immediate minus 1, and the factory immediates 2 and 3 show as 1 and 2 px.
A value of 0 writes `slti 1`: only a touch with no movement at all is a tap.
- List: at 0x694b84 `$v0` still holds the context pointer, so the redundant reload at 0x694b88 can become the `sum|dx|` load, and the freed word adds `v − 1`.
The unchanged `slt` at 0x694b90 then tests `sum|dx| + (v − 1) < sum|dy|`, that is "sum |dy| is at least sum |dx| + v".
The factory test `sum|dx| < sum|dy|` is the same as v = 1, so the value 1 writes the factory bytes back instead of an `addiu 0`.
The XBurst core interlocks loads, so using `$v0` right after the `lw` is fine.
- No branch or jump in `.text` targets any of the edited words (checked with a scan of every branch and jump in `.text`; the investigation reports the same).

### Example: the B5 design 7/7/8

Factory (1/2/1):

```text
006101fc: 02004228  slti  $v0, $v0, 2
00610210: 02004228  slti  $v0, $v0, 2
00618f14: 03004228  slti  $v0, $v0, 3
00694b88: 1c00c28f  lw    $v0, 0x1c($fp)
00694b8c: 5000428c  lw    $v0, 0x50($v0)
```

Tap 7, buttons 7, list 8:

```text
006101fc: 08004228  slti  $v0, $v0, 8
00610210: 08004228  slti  $v0, $v0, 8
00618f14: 08004228  slti  $v0, $v0, 8
00694b88: 5000428c  lw    $v0, 0x50($v0)
00694b8c: 07004224  addiu $v0, $v0, 7
```

The stock player with 7/7/8 has MD5 `7db04a92b271800395938833ccfaf01c` (8 bytes differ from stock `f52f17c351ec086b91154b490472d198`); this is the file `research/work/B5/player_B5_slop8`, and `tests/test_mods.c` checks the same MD5.

Another example, tap 0, buttons 0, list 2:

```text
006101fc: 01004228  slti  $v0, $v0, 1
00610210: 01004228  slti  $v0, $v0, 1
00618f14: 01004228  slti  $v0, $v0, 1
00694b88: 5000428c  lw    $v0, 0x50($v0)
00694b8c: 01004224  addiu $v0, $v0, 1
```

### The B5 design: 7, 7 and 8

The investigation designed one patch with the same slop of 8 for all three decisions: `slti 8` in the two generic tests and in the button test, and `addiu 7` in the list test.
In m3pfix terms that is tap 7, buttons 7, list 8: a tap may move up to 7 px per axis in most views and 7 px in total on settings rows and buttons, and a list scrolls only after 8 px of net vertical travel.
8 was a starting value; the investigation suggested 10 to 12 if taps were still lost and 6 if lists felt sticky.
The fling gain (6.0 → 18.0) and the list fling clamp were left out on purpose, because a larger gain would make more file-browser taps fail the exact-zero velocity check.

## How m3pfix reads and checks the limits

`touch_read` decodes the current values from the player file:

- the words at 0x6101fc and 0x610210 must both be `slti $v0, $v0, n` with the same n ≥ 1, and the word at 0x618f14 `slti $v0, $v0, m` with m ≥ 1; tap = n − 1, buttons = m − 1;
- the 8 bytes at 0x694b88 must be either the factory bytes (list = 1) or `lw $v0, 0x50($v0)` followed by `addiu $v0, $v0, k` with an immediate below 256 (list = k + 1);
- all three values must lie in their ranges (`touch_valid`).

If any of this fails, the player is not recognised and m3pfix writes nothing (see [How writing works](writing.md)).
The five words are part of the regions that are zeroed for the firmware identity check (`mask_patch_regions`), so any value m3pfix wrote still identifies FW1.1.1.

On "Write to player" m3pfix builds the wanted file with `touch_write`, which always rewrites all five words, and writes only the bytes that differ from the device, with the player stopped, then verifies the whole file by MD5.
Writing the factory values restores exactly the factory bytes (`tests/test_mods.c` checks this, and checks that every value of every limit reads back as written).
The values are also saved and loaded with the other settings ("Save my settings"; see [Presets and settings](presets-and-settings.md)).

In the window, each limit shows its factory value in grey, its current value in pixels (orange when it differs from the factory value) and an orange bar at the left when it differs from what is on the player.
The "-" and "+" buttons stay within the range.
The console tool `test_apply` sets them with `test_apply touch <tap> <button> <list>`; `test_apply touch 1 2 1` restores the factory values.

## Interactions and risks

- Effect not proven: with 7/7/8 on the device, a test of 30 taps on song list rows gave somewhat more misses than the 3 before the patch; the owner thinks the misses were their own taps.
The test is inconclusive, and the device was set back to the factory values.
List scrolling, settings rows and buttons and file browser rows worked normally with 7/7/8; the seek bar and the volume slider were not checked.
- Larger tap values: the move callbacks still fire for any movement as in stock, so a small drag on a seek bar or slider can additionally end in a click at the release point (where the thumb already is).
- Larger list values: the first `v − 1` px of a vertical drag do not move the list (a dead zone), and a slow drag that stays under the limit ends as a tap on the row under the release point instead of a tiny scroll.
The horizontal back-swipe (margin 10 px) and the right-edge fast scroll are unchanged.
- Value 0 for tap or buttons makes taps stricter than the factory player; it is allowed but not recommended.
- File browser rows are a separate tap killer that the limits do not fix: `item_touch_event` (0x69f5a8) clicks only if both fling velocities are exactly 0, and the velocity is truncated from `dx / dt_us × 1000 × 6.0`, so 2 px of residual movement about 10 ms before the release already gives |v| = 1 and loses the tap.
A velocity tolerance there is not designed yet.
- tslib's `dejitter delta=240` in `/etc/ts.conf` shapes the samples before the player sees them; the investigation proposes `delta=100` as a separate text-file change, which m3pfix does not make.
- No overlap with other m3pfix patch regions.
F2 (touch turns the screen on) swallows its waking swipe before these handlers run, so the limits do not apply to it.

## How to verify on the device

1. Read the player in m3pfix: the log line "Touch limits: tap 1 px, buttons 2 px, list scroll 1 px (factory)" shows the current values.
2. Set new values, "Write to player", then "Restart player".
3. Read the player again: the log must show the values just written.
4. Tap test: tap 30 times on different rows of a song list with a normal fingertip and count missed taps; repeat with the other setting.
5. A slow vertical drag shorter than the list limit must select the row; a drag of about twice the limit or more must scroll.
6. Settings rows and dialog buttons must click with a slightly sliding tap; seek bars and the volume slider must still drag normally.
7. File browser rows may still lose taps (the velocity check above); note how often.

## Undo

Press "Factory values" (or "Factory reset (everything)", which also resets the other changes) and "Write to player".
The factory immediates 2, 2 and 3 and the factory list bytes are written back; the player file then holds exactly the factory bytes in these five words.
