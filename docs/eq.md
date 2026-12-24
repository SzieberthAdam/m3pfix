# Equalizer (F4)

| | |
| --- | --- |
| m3pfix page | "Equalizer": the list "EQ presets" (seven presets and Custom 1-3) and the editor of the selected one |
| Changes | The presets' curves: 280 bytes of data in `/usr/project/bin/player` (`eq_point` and `eq_rate`, rows 0-6, the odd floats); their names: the `eq` texts of the player's language folders (as the [language list](menu-language.md)); Custom 1-3: `/eq_custom_1.txt` … `/eq_custom_3.txt` |
| Takes effect | After "Write to player" and the restart |
| Undo | "Factory EQ" (or "Factory reset (everything)") and "Write to player" |
| Device status | Not written yet |
| Sources | [`src/eq.c`](../src/eq.c), [`src/eq.h`](../src/eq.h), [`research/investigations/B3.md`](../research/investigations/B3.md) ("Where the EQ lives", "Notes for F4") |

## What the page does

- The list shows the player's EQ menu in its order: the seven presets (factory: Rock, Classical, Jazz, Pop, Dance, Vocal, Metal), then Custom 1-3, each with a small picture of its curve.
- A preset can be moved up or down (buttons, or drag and drop onto another preset); Custom 1-3 stay at the end, as on the player.
A moved preset takes its curve and its name along.
- The editor of a preset: its name, the curve (20 Hz to 20 kHz, -15 to +12 dB, computed like the player: five RBJ peaking filters, Q 1.5), and the five bands, each with a frequency (third-octave steps, 20 Hz to 20 kHz) and a gain (0.5 dB steps, -15 to +12 dB).
The points of the bands on the curve can be dragged with the mouse: sideways for the frequency (three significant digits), up and down for the gain (0.5 dB steps).
A band above 0 dB gets a warning: the player gives presets no headroom, so a boost can clip loud music.
- The editor of a custom slot: the gains of its five fixed bands (62 Hz, 250 Hz, 1 kHz, 4 kHz, 16 kHz; -12 to +12 dB), as the player's own editor; their points on the curve move only up and down.
- "Save as..." and "Load..." work on the selected slot: one curve per text file on the PC (`m3pfix-data\eq\`; five bands, the factory preset it is and its own name).
The factory curves are there from the first start, one file each (`Rock.txt` … `Metal.txt`, and a flat `Flat.txt`), to load into any slot.
Loading a factory curve into a preset brings its name too (in every language); the preset that had that name takes the loaded slot's old one, so each factory name stays once.
Loading into Custom 1-3 takes the curve at the slot's five fixed frequencies when the file's bands are others.
- "Factory EQ" sets all factory presets and flat custom curves at once.
- Nothing changes on the player until "Write to player".

## Names

- An empty name shows the factory name of the preset the curve came from, in every language of the player (a moved Rock is still "Rock", or "Рок" in Russian).
- An own name is the same in every language; it may hold letters of any script the player's font has, up to 31 bytes, but none of `"`, `|`, `\`, `&`, `'`, `$`, `` ` `` (they would break the player's text files or the script that writes them).
- The player labels its presets with the eq texts `rock` … `metal` of the current language; m3pfix writes the names into those texts of all 11 language folders, with the same machinery and the same factory copy as the [language list](menu-language.md) (`/usr/project/res/m3pfix_lang`, the names in `.../eq`), so the two never undo each other.
The factory list with factory names puts the factory folders back.

## How it is written

- The curves are part of the player program: they go with the other program bytes of "Write to player", which shows them in the write's changes; the FW1.1.1 check of m3pfix leaves these bytes out, so a player with changed presets is still recognised.
- Custom 1-3 and the names are written after the program, with the player stopped (m3pfix stops it if the program write had nothing to do): each custom file is pushed, checked by MD5, renamed into place and checked again.
- The player is restarted afterwards ("Write and restart"), and reads everything at start.

## Tests

- `tests/test_mods.c`: the presets read from the stock player are the factory ones of `src/eq.c`; writing them back changes no byte; a change reads back; the EQ bytes are masked for the FW1.1.1 check.
- `tests/test_slots.c eqtest` prints the script for the factory language list with Rock and Classical swapped and Pop named "Bass Boost"; on a copy of the factory folders on the PC it gave, for example, `"rock":"Klassik"`, `"classical":"Rock"` and `"pop":"Bass Boost"` in German, `"rock":"Классический"` in Russian.

## How to verify on the device

1. Move a preset, rename one, change a curve and Custom 1, "Write to player" and restart.
2. On the player, the EQ list shows the new order and names; the changed preset and Custom 1 sound changed; switch the player's language: the names follow it (the own name stays).
3. "Factory EQ", write: the factory list, names and curves are back.
