# Presets, factory reset, saved settings (F15, F16)

These buttons change nothing on the device by themselves.
They set the tick boxes, the code page table, the touch limits or the home order in the window; the device changes only through [Write to player](writing.md), and its confirmation dialog.
They are documented here because "Factory reset (everything)" opens that dialog at once.

| Button | What it sets in the window | Opens the write dialog |
| --- | --- | --- |
| "Bug fixes only" | Every mod that is not a feature on, every feature off | No |
| "Recommended" | Every mod that is not optional on (the fixes and the features), the optional ones (F2, F21, F22) off | No |
| "Factory reset (everything)" | Factory code page table, every mod off, factory touch limits, factory home order | Yes |
| "Save as..." (My settings) | Nothing; writes the window's state to a file on the PC, chosen in the Windows Save As dialog | No |
| "Load..." (My settings) | The state from a file chosen in the Windows Open dialog, after checking it | No |

Sources: [`src/main.c`](../src/main.c), [`src/settings.c`](../src/settings.c), [`research/investigations/F15-F16.md`](../research/investigations/F15-F16.md).

## Presets

The kind of every mod is fixed in `src/mods.c` (`Mod.feature`, `Mod.optional`).
N3 has no switch of its own: its bytes are part of N3b.

| Mod | Kind | "Bug fixes only" | "Recommended" |
| --- | --- | --- | --- |
| [N2](mods/N2.md) | Feature | off | on |
| [N3b](mods/N3b.md) | Fix | on | on |
| [B2](mods/B2.md) | Fix | on | on |
| [B11b](mods/B11b.md) | Fix | on | on |
| [F7](mods/F7.md) | Feature | off | on |
| [F8](mods/F8.md) | Feature | off | on |
| [F9](mods/F9.md) | Feature | off | on |
| [F10](mods/F10.md) | Feature | off | on |
| [B7](mods/B7.md) | Fix | on | on |
| [B8](mods/B8.md) | Fix | on | on |
| [B8b](mods/B8b.md) | Fix | on | on |
| [B9](mods/B9.md) | Fix | on | on |
| [B4](mods/B4.md) | Fix | on | on |
| [B1](mods/B1.md) | Fix | on | on |
| [B3](mods/B3.md) | Fix | on | on |
| [F2](mods/F2.md) | Feature, optional | off | off |
| [F17](mods/F17.md) | Feature | off | on |
| [F18](mods/F18.md) | Feature | off | on |
| [F19](mods/F19.md) | Feature | off | on |
| [F20](mods/F20.md) | Feature | off | on |
| [F21](mods/F21.md) | Feature, optional | off | off |
| [B12](mods/B12.md) | Fix | on | on |
| [F22](mods/F22.md) | Feature, optional | off | off |
| [B14](mods/B14.md) | Fix | on | on |
| [B15](mods/B15.md) | Fix | on | on |
| [B16](mods/B16.md) | Fix | on | on |
| [F5](mods/F5.md) | Feature | off | on |
| [F1](mods/F1.md) | Feature | off | on |
| [B17](mods/B17.md) | Fix | on | on |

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
home=2,3,4,7,5,0,0,0                      item ids of the 8 slots, 0 = empty
```

A file saved before 2026-12-15 may name N3; it is read as N3b, which now holds N3's bytes.

"Load..." reads the chosen file into a copy and checks every line before using any of it; it only fills the window (the card says which file was loaded), and "Write to player" then writes it:

- `codepages`: exactly 21 names, each at most 23 characters and known to the device's libiconv (`cs_name_valid`);
- `mods`: known ids only;
- `touch`: four values within their ranges (`touch_valid`);
- `home`: eight ids forming a valid order (`home_valid`: each item at most once, Settings present);
- all four lines present; unknown keys or lines without `=` are errors.

Only a fully valid file is taken over.
A bad file changes nothing, and the log names the problem.
