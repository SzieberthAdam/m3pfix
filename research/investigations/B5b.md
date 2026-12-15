# B5b — Taps lost on file browser rows (exact-zero fling velocity)

← [Research index](../README.md)

## Status

Root cause found for the file browser (by disassembly; not yet measured with a finger).
Fixability: a small in-place binary patch of `player` (two identical 72-byte rewrites, no code cave), with the tolerance in one immediate per handler.
The patch is checked by emulation; in m3pfix it is the fourth touch limit, "Files" (`docs/touch-limits.md`).

## Findings

### The exact-zero test

`item_touch_event` (0x69f5a8, the file browser row handler, installed as the touch handler `obj+0x54` by `create_slv_file_item` at 0x69dce4, reached from `get_file_child_view` of `create_file_scroll_list_view_ex`) handles the fling message (type 2, `a1` = vx, `a2` = vy) like this:

```text
69f954: lw $v0,0x40($fp); lw $v0,0xc8($v0); bnez $v0,fail   ; last |dx| must be 0
69f964: lw $v0,0x40($fp); lw $v0,0xcc($v0); bnez $v0,fail   ; last |dy| must be 0
69f974: lw $v0,0x44($fp); bnez $v0,fail                     ; vx must be exactly 0
69f980: lw $v0,0x48($fp); bnez $v0,fail                     ; vy must be exactly 0
69f98c: lw $v0,0x40($fp); lw $v0,0x58($v0); beqz $v0,fail   ; click callback present
69f99c: ... jalr click(obj, x, y)
```

So a file browser row clicks only when both fling velocities are exactly 0.

`scroll_text_touch_event` (0x697ce0, the handler set by `create_scroll_text_view_ex` at 0x696ab4) has byte-for-byte the same block at 0x6980a4..0x6980eb.
Scroll text views are created by `create_play_title_view` (the title line of the play screen), `create_container_view_whit_st` (picture viewer) and `show_ebook_reading_win`; they are not list rows, so this second site matters less, but it has the same defect and the same patch.

### No other list or row handler has it

`research/work/B5b/scripts/velscan.py` lists every function that spills `a1`..`a3`, compares the type with 2, and uses the raw `a1`/`a2` value (not passed to `unpackage_touch_xy` or to a call).
Only `item_touch_event` and `scroll_text_touch_event` test the velocity against zero.
The other uses are thresholds (`on_list_view_touch_event` clamp ±12, `pic_on_touch_handle` swipe, `on_touch_event_wrap`) or coordinates.

The other rows do not look at the velocity at all:

- Song list rows (`create_sl_item`, 0x5da444), category rows (`create_cate_item`, 0x5b6d44), the old file list items (`create_file_list_item`) and the theme rows are plain `create_vg` views, whose handler is `def_deal_my_touch_event` (0x60fde4): it clicks on the fling message if `sum|dx| < 2` and `sum|dy| < 2` (the B5 touch limits), with no velocity test.
- Settings rows and text buttons use `click_able_touch_event` (0x618c60): path length `< 3` (B5 touch limit), no velocity test.
- The list itself (`on_list_view_touch_event`, 0x694884) forwards the fling message to the row unchanged (`dispatch_msg_to_child(list, vx, vy, 2)` at 0x694f98, only in mode 0, that is when the list did not start scrolling and is not an anchor list).

So the velocity tolerance only matters for file browser rows (and scroll text views); song list rows are a control for the on-device test.

### How the velocity is computed

`loop_touch` (0x643558) reads one tslib sample at a time (`ts_read(ts, &samp, 1)`, tslib chain `input` → `pthres pmin=1` → `dejitter delta=240` → `linear`):

- For every pressed sample it sends `0x186aa` (move) only if x or y changed, but always stores the sample as "last" (`0x38($fp)` = x, `0x3c($fp)` = y, 0x643d94) and its time `0x44($fp)` = `float(int32(sec * 1000000 + usec))` (0x643da4..0x643de0).
- On the release sample (pressure 0) it sends `0x186ab` (release), then computes `dt = t_release - t_last` in microseconds (same int32-to-float conversion, so about 128 µs of rounding).
- If `dt == 0`, both velocities are 0.
- Otherwise `vy = trunc((y_release - y_last) / dt * 1000.0 * 6.0)` (0x643eb4..0x643f1c) and `vx` the same with x (0x643f20..0x643f88), that is `v = trunc(6 * px per ms)`.
- It sends `0x186ac` with `a1 = vx`, `a2 = vy`.

There is only one difference of two samples, no window and no averaging.
tslib `dejitter` replaces every pressed sample by a weighted average of the last up to 4 samples, but passes the pen-up sample through with the raw last coordinate.
So for a finger that is "still", `x_release - x_last` is the dejitter residual: the gap between the raw position at lift-off and the smoothed position of the last pressed sample, typically 1 to 2 px from normal fingertip jitter and the roll of the finger as it lifts.

A tap is lost when `|dx| >= dt_ms / 6` on either axis.
With a release that follows the last pressed sample by 6 ms or less, 1 px of residual is enough (|v| = 1); with 10 ms, 2 px is enough (1.2 → 1).
This also explains why raising the B5 touch limits did not help in the file browser: a larger list margin lets more slightly moving taps reach the row, and exactly those taps carry a non-zero residual and are dropped by the velocity test.

## Proposed fix

Accept the tap when `|vx| <= T` and `|vy| <= T`, with `T = 2` as the starting value.
With T = 2 a tap is lost only when `|dx| >= dt_ms / 2` (for example 5 px within the last 10 ms), which is already a flick, not a tap.

## Patch

Deliverables: `research/work/B5b/patch.json`, the generator with the instruction-level emulation `research/work/B5b/scripts/gen_vel_tol.py`, and the survey script `research/work/B5b/scripts/velscan.py`.
The checked output is `research/work/B5b/player_B5b` (stock plus B5b only).

Command: `python -E -P research/work/B5b/scripts/gen_vel_tol.py firmware/rootfs/out/usr/project/bin/player research/work/B5b/patch.json --out-bin research/work/B5b/player_B5b` (`--tol N` for another value).

### What changes

Two in-place rewrites of 18 words (72 bytes) each, no code cave:

| Handler | VA | File offset | T word |
| --- | --- | --- | --- |
| `item_touch_event` | `0x69f954`–`0x69f99b` | `0x29f954` | `0x69f968` |
| `scroll_text_touch_event` | `0x6980a4`–`0x6980eb` | `0x2980a4` | `0x6980b8` |

The stock block reloads `obj` three times and has four `nop` delay slots; the new block folds the reloads, fills the delay slots and uses the freed words for a range test:

```text
lw    $v0,0x40($fp)        obj
lw    $v1,0xc8($v0)        last |dx|
bnez  $v1,fail
lw    $v1,0xcc($v0)        last |dy|   (delay slot)
bnez  $v1,fail
addiu $v1,$zero,T          T           (delay slot; the only word m3pfix needs to change)
lw    $v0,0x44($fp)        vx
addu  $v0,$v0,$v1          vx + T
sll   $a0,$v1,1            2T
sltu  $v0,$a0,$v0          2T <u vx + T, that is |vx| > T
bnez  $v0,fail
lw    $v0,0x48($fp)        vy          (delay slot)
addu  $v0,$v0,$v1
sltu  $v0,$a0,$v0          |vy| > T
bnez  $v0,fail
lw    $v0,0x40($fp)        obj         (delay slot)
lw    $v0,0x58($v0)        click callback
beqz  $v0,fail             (delay slot: the unchanged lw $v0,0x40($fp) that starts the call path)
```

`(v + T) <=u 2T` is the usual one-compare test for `-T <= v <= T`; it is also right at the int32 extremes (checked).
The tolerance is the low half of one word per handler: `addiu $v1,$zero,T` = `0x2403TTTT`, file bytes `TT TT 03 24`, valid for 0 <= T <= 0x3fff.
T = 0 behaves exactly like stock (checked by emulation), but is not byte-identical; "off" in m3pfix should write the `orig` bytes back, as for the touch limits.
`patch.json` records this under `"parameter"`.

Stock MD5 `f52f17c351ec086b91154b490472d198`, patched MD5 `0dcea25ec8dd90f30a38e73a005b6471` (T = 2; 94 bytes differ).

### Checks

- The generator checks the 18 stock words of each block against the expected instructions, and that the word after the block is the `lw $v0,0x40($fp)` that becomes the last delay slot.
- A scan of every branch and jump in `.text` finds no target inside either rewritten block (the block start is reached by fall-through from the type test).
- No branch sits in a delay slot; `$v1` and `$a0` are dead on both exits (the call path reloads `$v1` at `+0x50` and `$a0` at `+0x60`; the fail path only sets `$v0 = 1` and returns).
- The XBurst core interlocks loads, so using `$v1` right after its `lw` is fine (the same assumption as the B5 list patch).
- Emulation (a small MIPS interpreter in the generator runs the real bytes): 17298 input combinations per handler (`obj+0xc8` and `+0xcc` in {0, 1, 5/7}, callback null or not, vx and vy in -12..12 plus int16/int32 extremes), each run on stock, on the patch with T = 0 and with T = 2.
  Stock and T = 0 click exactly when `c8 == cc == 0 && vx == vy == 0 && callback`; T = 2 clicks exactly when `c8 == cc == 0 && |vx| <= 2 && |vy| <= 2 && callback`; on the click path `$v0` holds `obj`, as the stock call path expects.
- Overlaps: `research/work/combined/scripts/check_all.py` over all `patch.json` files reports no overlap involving B5b.
  Nothing in the HANDOFF "Code caves in use" list or the B5 touch-limit words (`0x6101fc`, `0x610210`, `0x618f14`, `0x694b88`, `0x694b8c`) is near; the nearest other patch is N3 at `0x69fef0`.

### apply_check output (T = 2, `item_touch_event`; the `scroll_text_touch_event` block is identical at `0x6980a4`)

```text
  before:
   > 0069f954: 4000c28f  lw       $v0, 0x40($fp)
   > 0069f958: c800428c  lw       $v0, 0xc8($v0)
   > 0069f95c: 1a004014  bnez     $v0, 0x69f9c8
   > 0069f960: 00000000  nop
   > 0069f964: 4000c28f  lw       $v0, 0x40($fp)
   > 0069f968: cc00428c  lw       $v0, 0xcc($v0)
   > 0069f96c: 16004014  bnez     $v0, 0x69f9c8
   > 0069f970: 00000000  nop
   > 0069f974: 4400c28f  lw       $v0, 0x44($fp)
   > 0069f978: 13004014  bnez     $v0, 0x69f9c8
   > 0069f97c: 00000000  nop
   > 0069f980: 4800c28f  lw       $v0, 0x48($fp)
   > 0069f984: 10004014  bnez     $v0, 0x69f9c8
   > 0069f988: 00000000  nop
   > 0069f98c: 4000c28f  lw       $v0, 0x40($fp)
   > 0069f990: 5800428c  lw       $v0, 0x58($v0)
   > 0069f994: 0c004010  beqz     $v0, 0x69f9c8
   > 0069f998: 00000000  nop
     0069f99c: 4000c28f  lw       $v0, 0x40($fp)
  after:
   > 0069f954: 4000c28f  lw       $v0, 0x40($fp)
   > 0069f958: c800438c  lw       $v1, 0xc8($v0)
   > 0069f95c: 1a006014  bnez     $v1, 0x69f9c8
   > 0069f960: cc00438c  lw       $v1, 0xcc($v0)
   > 0069f964: 18006014  bnez     $v1, 0x69f9c8
   > 0069f968: 02000324  addiu    $v1, $zero, 2
   > 0069f96c: 4400c28f  lw       $v0, 0x44($fp)
   > 0069f970: 21104300  addu     $v0, $v0, $v1
   > 0069f974: 40200300  sll      $a0, $v1, 1
   > 0069f978: 2b108200  sltu     $v0, $a0, $v0
   > 0069f97c: 12004014  bnez     $v0, 0x69f9c8
   > 0069f980: 4800c28f  lw       $v0, 0x48($fp)
   > 0069f984: 21104300  addu     $v0, $v0, $v1
   > 0069f988: 2b108200  sltu     $v0, $a0, $v0
   > 0069f98c: 0e004014  bnez     $v0, 0x69f9c8
   > 0069f990: 4000c28f  lw       $v0, 0x40($fp)
   > 0069f994: 5800428c  lw       $v0, 0x58($v0)
   > 0069f998: 0b004010  beqz     $v0, 0x69f9c8
     0069f99c: 4000c28f  lw       $v0, 0x40($fp)
  emulation: 17298 cases x 3 (stock, T=0 == stock, T=2 == |vx|,|vy| <= 2) ok

patched md5 0dcea25ec8dd90f30a38e73a005b6471, differing bytes: 94
```

### Why it is safe, and the risks

- A row inside a list receives the fling message only in mode 0, that is when the list did not start scrolling (stock: less than 1 px of vertical travel; with the B5 limits, up to the list margin).
  A slow scroll that has already moved the list never reaches the row, so it cannot become a click.
- The new case is a gesture that stayed below the list's scroll margin and ended with a small residual velocity (|v| <= 2, that is under about 2 px per 6 ms at lift-off): stock dropped it, the patch clicks the row under the release point.
  This is the main risk: the very start of a slow scroll that is abandoned within the list margin now opens the row; with the factory list margin (1 px) that is practically impossible, with a large margin (8 px) it is the intended "dead zone" behaviour.
- A flick within the margin still has |v| > 2 at typical speeds and is still not a click.
- The `obj+0xc8`/`obj+0xcc` tests (the last step of the row's own touch sequence must be zero) are kept unchanged; inside a list the row only ever sees the synthesized down and release at the same point, so they are 0 there.
- Scroll text views outside lists (play screen title, picture viewer, e-book) get the same tolerance; their last-step test is unchanged, so a moving finger still does not click.
- Fling gain: if the gain at `0xa1efac` is ever raised from 6.0 (see `B5.md`), scale T with it (18.0 → T = 6), otherwise the file browser loses taps again.
- T is not a pixel distance: it is `trunc(6 * px/ms)` at lift-off; values 1 to 4 are sensible.

## Proposed on-device tests

0. Before installing (transfer only to `/tmp`, after the owner's go-ahead): `adb push research/work/B5b/player_B5b /tmp/player_B5b`, then `adb shell md5sum /tmp/player_B5b` must read `0dcea25ec8dd90f30a38e73a005b6471`.
   The installed player carries other mods, so its MD5 differs; remove `/tmp/player_B5b` afterwards.
1. File browser taps, before and after: open a folder with at least 15 entries, tap 30 times on different rows with a normal fingertip (go back after each one), count the taps that did nothing.
   Do it once with the touch limits at factory values and once at 7/7/8, before and after B5b (four counts).
   Expected: clearly fewer misses after B5b, most of all together with the larger limits.
2. Song list taps (control): 30 taps on song list rows, before and after B5b.
   Expected: no change, because song rows have no velocity test; misses there come from the list margin (B5 touch limits).
3. Slow scrolls: in the file browser and in a song list, start 20 very slow vertical drags of about 1 cm and lift the finger while still moving slowly.
   Expected: the list scrolls and no row opens; note every accidental open.
4. Tiny aborted drags: 20 times, press a file row, move about 2 to 4 px and lift.
   Stock with factory limits: the list scrolls a pixel or nothing happens; after B5b with 7/7/8 limits the row opens (intended).
5. Flicks: 20 quick flicks in the file browser must scroll and never open a row.
6. Play screen title and the picture viewer: tap and slide on them; behaviour must be as before except that slightly moving taps are taken.

## Open questions

- The real time between the last pressed sample and the pen-up sample (and whether the CST3xx controller reports a final moved position at lift-off) was not measured; reading `/dev/input/event0` during taps (read-only, `B5.md` test 2) would give the real distribution of |v| and show whether T = 2 is enough.
- Whether the play title view and the e-book scroll text views have a click callback at all was not traced; the patch is harmless there either way.
- A better velocity (a window of the last 3 or 4 samples in `loop_touch`) would remove the root weakness for flings and swipes too; it needs a cave and is not designed here.
