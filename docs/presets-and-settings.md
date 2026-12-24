# Switch all on, factory reset, saved settings (F15, F16)

These buttons change nothing on the device by themselves.
They set the tick boxes, the code page table, the touch limits or the home order in the window; the device changes only through [Write to player](writing.md), and its confirmation dialog.
They are documented here because "Factory reset (everything)" opens that dialog at once.

| Button | What it sets in the window | Opens the write dialog |
| --- | --- | --- |
| "Switch all on" (top of the Bug fixes page) | Every fix on | No |
| "Switch all on" (top of the Features page) | Every feature on, except the "Not recommended features" group at the bottom (F2, F21, F22) | No |
| "Factory reset (everything)" (Maintenance page) | Factory code page table, every mod off, factory touch limits, factory home order, factory EQ | Yes |
| "Save as..." (My settings, Maintenance page) | Nothing; writes the window's state to a file on the PC, chosen in the Windows Save As dialog | No |
| "Load..." (My settings, Maintenance page) | The state from a file chosen in the Windows Open dialog, after checking it | No |

Sources: [`src/main.c`](../src/main.c), [`src/settings.c`](../src/settings.c), [`research/investigations/F15-F16.md`](../research/investigations/F15-F16.md).

## Where each switch is

Until m3pfix 2.0 (2026-12-23) a Presets page offered "Bug fixes only" and "Recommended"; the two "Switch all on" buttons and the "Not recommended features" group replace them.

The kind of every mod is fixed in `src/mods.c` (`Mod.feature`, `Mod.optional`).
N3 has no switch of its own: its bytes are part of N3b.

| Mod | Kind | Page | "Switch all on" reaches it |
| --- | --- | --- | --- |
| [N2](mods/N2.md) | Feature | Maintenance | no |
| [N3b](mods/N3b.md) | Fix | Bug fixes | yes |
| [B2](mods/B2.md) | Fix | Bug fixes | yes |
| [B11b](mods/B11b.md) | Fix | Bug fixes | yes |
| [F7](mods/F7.md) | Feature | Features | yes |
| [F8](mods/F8.md) | Feature | Features | yes |
| [F9](mods/F9.md) | Feature | Features | yes |
| [F10](mods/F10.md) | Feature | Features | yes |
| [B7](mods/B7.md) | Fix | Bug fixes | yes |
| [B8](mods/B8.md) | Fix | Bug fixes | yes |
| [B8b](mods/B8b.md) | Fix | Bug fixes | yes |
| [B9](mods/B9.md) | Fix | Bug fixes | yes |
| [B4](mods/B4.md) | Fix | Bug fixes | yes |
| [B1](mods/B1.md) | Fix | Bug fixes | yes |
| [B3](mods/B3.md) | Fix | Bug fixes | yes |
| [F2](mods/F2.md) | Feature, optional | Features, "Not recommended features" group | no |
| [F17](mods/F17.md) | Feature | Features | yes |
| [F18](mods/F18.md) | Feature | Features | yes |
| [F19](mods/F19.md) | Feature | Features | yes |
| [F20](mods/F20.md) | Feature | Features | yes |
| [F21](mods/F21.md) | Feature, optional | Features, "Not recommended features" group | no |
| [B12](mods/B12.md) | Fix | Bug fixes | yes |
| [F22](mods/F22.md) | Feature, optional | Features, "Not recommended features" group | no |
| [B14](mods/B14.md) | Fix | Bug fixes | yes |
| [B15](mods/B15.md) | Fix | Bug fixes | yes |
| [B16](mods/B16.md) | Fix | Bug fixes | yes |
| [F5](mods/F5.md) | Feature | Features | yes |
| [F1](mods/F1.md) | Feature | Features | yes |
| [B17](mods/B17.md) | Fix | Bug fixes | yes |
| [B18](mods/B18.md) | Fix | Bug fixes | yes |
| [B19](mods/B19.md) | Fix | Bug fixes | yes |
| [B21](mods/B21.md) | Fix | Bug fixes | yes |
| [B22](mods/B22.md) | Fix | Bug fixes | yes |

The presets do not change the code pages, the touch limits or the home order.

## Factory reset (F16)

Sets the window to the factory state: `cs_factory` (the 21 factory code page names), every mod off, `touch_factory` (1, 2, 1, 0) and `home_factory` (the stock order 1–8).
If the device differs, the write dialog opens; written, the player program is byte-for-byte the stock FW1.1.1 file (MD5 `f52f17c351ec086b91154b490472d198`), because every patch region gets its factory bytes back, including the code page code patch and the home title stub.
Permanent ADB and a custom font are not touched: they are separate files with their own buttons ([Permanent ADB](permanent-adb.md), [Player font](font.md)).

## Saved settings (F15)

"Save as..." suggests `m3pfix-data\settings\my-settings.txt` next to `m3pfix.exe` (then the last file used); any name and folder can be chosen.
The card then shows the file name and folder:

```text
# m3pfix settings for the FiiO M3 Pro (FW1.1.1). Edit with care; 'Load' checks every value.
codepages=CP1250,ISO-8859-2,CP1252,...    all 21 table entries, in order
mods=N2,B2,B11b,F7,F8,F9,F10,...       ids of the mods that are on; the others are off
touch=1,2,1,0                             tap, buttons, list scroll start, file browser rows
scroll=nowplaying,songinfo,files          F24 scrolling text parts that are on (also: other)
datetime=4,1,0,0,0,0,de                   F25 date and time, only when on (see below)
lockscreen=nobuttons                      F27: nosong and/or nobuttons, only when one is off
letterbar=nohighlight                     F9: nohighlight or off (no letter bar), only then
slider=off                                F9 without the position slider, only then
sliderhold=15                             F9: how long they stay after scrolling, in 100 ms (0 the player's), with F9
screenoff=0,32767                         F30: seconds on battery, on the charger (0 the player's, 32767 never)
home=2,3,4,7,5,0,0,0                      item ids of the 8 slots, 0 = empty
```

A file saved before 2026-12-15 may name N3; it is read as N3b, which now holds N3's bytes.

"Load..." reads the chosen file into a copy and checks every line before using any of it; it only fills the window (the card says which file was loaded), and "Write to player" then writes it:

- `codepages`: exactly 21 names, each at most 23 characters and known to the device's libiconv (`cs_name_valid`);
- `mods`: known ids only;
- `touch`: four values within their ranges (`touch_valid`);
- `home`: eight ids forming a valid order (`home_valid`: each item at most once, Settings present);
- `scroll` (optional): the [F24](mods/F24.md) parts that are on, of `nowplaying`, `songinfo`, `files` and `other`; a file without it (saved before F24) switches every part off;
- `datetime` (optional, [F25](mods/F25.md)): date format (-1 = each clock face's own, 0-8 in the window's order), weekday 0/1, clock (0 the player's switch, 1 24 h, 2 12 h), AM/PM 0/1, seconds on the lock screen 0/1, seconds in the status bar 0/1, the language of the AM/PM words; a file without it means the player's own formats;
- `lockscreen` (optional, [F27](mods/F27.md)): `nosong` and/or `nobuttons`; a file without it means the stock lock screen;
- `letterbar` (optional, [F9](mods/F9.md)): `nohighlight` turns F9's highlight off, `off` the letter bar; a file without it keeps both;
- `slider` (optional, [F9](mods/F9.md)): `off` turns F9's position slider off; a file without it keeps the slider;
- `sliderhold` (optional, [F9](mods/F9.md)): how long the letter bar and the slider stay after scrolling, in 100 ms, one of 0 (the player's setting), 5, 10, 15, 20, 30, 50, or `always`; a file without it means 15;
- `screenoff` (optional, [F30](mods/F30.md)): two values, battery and charger, each one of the window's choices (0, 10, 15, 20, 30, 45, 60, 90, 120, 180, 300, 600, 900, 1800, 3600, 32767); a file without it means the player's own setting;
- the first four lines present; unknown keys or lines without `=` are errors.

Only a fully valid file is taken over.
A bad file changes nothing, and the log names the problem.
