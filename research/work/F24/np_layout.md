# Now Playing layout: widths, centring, margins

File offset = vaddr − 0x400000 (checked against the words below).

## How the widths come about

### Framework

`def_measure` 0x6109d4: sets +0xe4 = 0, calls the view's own measure (+0x6c), measures the children with the view's current width as the available width (`disp_measure_child` 0x610b24: child +0x70 with `(r−l)&0xffff | spec<<16`), sets +0xe4 = 1, calls its own measure again.

`def_layout` 0x61077c calls the view's layout (+0x38) and then the children's.

### Title bar (`create_play_title_view` 0x592bd0)

`on_title_view_measure` 0x593960: first pass (+0xe4 = 0) `SetRect(0,0,0x14a,0x3c)` (330 × 60), so the children are measured against 330; second pass: width = widest child, height = sum.

Title (id 1, scroll_text_view): it has no measure of its own, so its rect stays the creation rect 0,0–340,45; the parent then becomes 340 wide and `title_view_on_layout` 0x59345c centres it at 0..340.

`title_view_on_layout` then calls `set_scroll_text_box(child, child)` (box = view rect) and `set_scroll_text_marge(child, 0, 0, 0, 0)` at every layout (0x5935bc–0x5935d0).

`set_scroll_text_marge(v, left a1, top a2, right a3, bottom sp+0x10)` 0x696db4 writes priv+0x5c, +0x64, +0x60, +0x68 (all zeroed if left+right ≥ width or top+bottom ≥ height).

`scroll_text_on_draw` (measure flag 0x20): box = view rect inset by those margins (+0x28 = l + 0x5c, +0x30 = r − 0x60); text rect = box left .. box left + text width, at least box right; overflow +0x70 = text right − box right.
Overflow > 0 → `DrawText` format 0x20 (left), else 0x21 (centred in the box). Only the box is blitted; FillBox of the background covers the whole view rect.

So in stock code a long title is already drawn left-aligned in a 340 px box with overflow > 0; it cannot be centred while it overflows.
In the screenshot (`np.png`) "CAREFUL " (about 8 letters) is missing on the left and only the last "E" on the right: that is an offset in progress (F24's), not centring.
If it does not move between two screenshots a few seconds apart, check F24's restart: stock `set_st_view_text` resets +0x74 only when +0x24 == 0, and F24 keeps +0x24 ≥ 1, so the walker must write offset 0 when it sees +0x24 == 0 (new title).

Artist (id 2, text_view): `text_on_measure` 0x69a184 gives width = min(available, text width) = min(330, text) in the first pass; `title_view_on_layout` centres it: (340 − w)/2, so 5 px each side when long.

Index/count (ids 3/4): short, no change needed.

### Cover page: codec line and album (`create_play_code_info` 0x58a9f0, inside `create_lrc_cover_view` 0x587600)

```
L2 = create_linear_layout(w=-1, h=-1, orientation 2 (vertical), align 0x10)   ; 0x58aae0
  L1 = create_linear_layout(-1, -1, 1 (horizontal), 0x10)                    ; 0x58aa00
    text_view id 1 (font 0x12, codec "M4A | 44.1 kHz | 16 bit") + image view id 0xa (SQ icon)
  text_view id 2 (font 0x13, top margin 7): the album, set in update_play_code_info
```

`linear_layout_on_measure` 0x6914b0: width −1 (wrap) makes the first pass width 0x7fffffff, so the children are measured with available = 0xffff, and `text_on_measure` gives the album its full text width; second pass: L2 width = widest child = album text width.

`cover_on_layout` 0x5879b8 centres L2 (id 2) in the 340 px cover view at y 0x15e: left = (340 − w)/2 < 0 for a long album, so the line is cut equally on both sides and never overflows (text_view overflow = text width − view width = 0).

`linear_layout_on_layout` 0x691148, vertical with align 0x10: child x = (L2 width − child width)/2 (0x6912dc–0x691308), so the children are centred inside L2.

## Smallest patch: 4 words, no new code

| Site (vaddr) | Offset | Stock | New | Effect |
| --- | --- | --- | --- | --- |
| 0x5935c4 | 0x1935c4 | `00002821` move a1,zero | `2405000c` addiu a1,zero,12 | title left margin 12 |
| 0x5935cc | 0x1935cc | `00003821` move a3,zero | `2407000c` addiu a3,zero,12 | title right margin 12 |
| 0x5939a4 | 0x1939a4 | `2407014a` addiu a3,zero,0x14a | `2407013c` addiu a3,zero,0x13c | title bar first-pass width 316: artist ≤ 316, centred → ≥ 12 px each side |
| 0x58aae0 | 0x18aae0 | `2404ffff` addiu a0,zero,-1 | `2404013c` addiu a0,zero,0x13c | code-info layout L2 fixed 316 wide: album ≤ 316 |

Results:

- Title: box 12..328; fits → centred in the box (= on screen); too long → left-aligned from x 12, overflow = text width − 316 > 0, F24 scrolls inside the box; the 12 px edges keep the background (only the box is blitted).
- Artist: width min(316, text), placed at (340 − w)/2; long → 12..328, drawn from its start (text_view draws the left part of its mem DC), overflow > 0 for F24.
- Album: width min(316, text); centred in L2 (0x10), L2 centred at x 12; long → 12..328 from its start, overflow > 0; fits → centred as before.
- Codec line (L1): content width, centred inside L2 as before; unchanged on screen.
- The second title-bar pass still takes the widest child (title 340), so the title stays at 0..340.

F24 then works unchanged: scroll_text overflow is +0x70 (recomputed with the margins on the next measure, which every new title triggers; the margins are set at the first layout, before the first draw); text_view overflow = +0x28 − (+0x40 − +0x38) with the view now 316 wide, and `alloc_mem_dc` sets +0x30 = 1.

`set_scroll_text_marge` does not set the measure flag itself; the first draw after creation measures (flags 0x3a set at creation) and every `set_st_view_text` sets 0x3a, so no extra word is needed.

Not chosen: `text_view_set_fix_width` (makes the mem DC fixed width, so the text is cut and +0x30 never becomes 1, no scroll); a clamp in `text_on_measure` (global, would touch every text_view in every window); a margin inside `scroll_text_on_draw` (global too).

## Caves

None needed for this.

Still free and verified dead (no jal, no address pair, no stored pointer; `xrefs.py`, `ptr.py`), not used by F24 or any other mod:

- 0x698e84–0x69909f (540 B): `text_view_need_scroll`, `text_view_start_scroll`, `text_view_stop_scroll`; only callers are the dead title helpers.
- 0x699670–0x69978f (288 B): `scroll_callback` + `scroll_done_callback`; only reference is from `text_view_start_scroll`.
- 0x593378–0x59345b (228 B): `is_title_text_need_scroll`, `title_text_scroll`, `title_text_stop_scroll`.
