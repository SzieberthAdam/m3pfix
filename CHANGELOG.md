# Changelog

## 2.0 (2026-12-24)

### New features

- [F24](docs/mods/F24.md) Scrolling text: a line that does not fit scrolls slowly to its end and back, separately for Now Playing, Track Info, the file browser and everywhere else.
- [F25](docs/mods/F25.md) Date and time formats: date order, weekday, 12 or 24 hours and seconds on the lock screen and in the status bar.
- [F26](docs/mods/F26.md) Instant lock screen: a home screen icon and a Settings row that lock the screen at once.
- [F27](docs/mods/F27.md) Lock screen without the song, or with the song but without its buttons.
- [F28](docs/mods/F28.md) Resume paused: after a power-on the last song comes back at its place, paused; Play starts it.
- [F29](docs/mods/F29.md) Wake to Now Playing: while music plays, the screen comes back on at Now Playing.
- [F30](docs/mods/F30.md) Screen-off time: separate times on battery and on the charger, from 10 s to 1 h, or never.
- The "Letter bar and slider" block ([F9](docs/mods/F9.md)):
  - the letter bar on or off; without it the right edge scrolls the list, and file names reach closer to the right edge;
  - the highlight of the letters on screen on or off;
  - the position slider on or off; it no longer flickers while dragging;
  - how long the letter bar and the slider stay after scrolling: the player's own, 0.5 to 5 s, or always.
- Equalizer page ([F4](docs/eq.md)): the player's presets (order, names, curves) and Custom 1-3 can be edited.
- The m3pfix window speaks 39 languages, the player's 11 and the 28 the Language page can give the player's menus.

### Bug fixes

- [B18](docs/mods/B18.md) Shuffle no longer skips a song at a gapless track change.
- [B19](docs/mods/B19.md) MP3 and FLAC seeks land at the right place.
- [B21](docs/mods/B21.md) No click after a seek in an MP3.
- [B22](docs/mods/B22.md) Covers are fast and never the previous song's.
- [B1](docs/mods/B1.md) Gapless cuts the encoder delay and padding of MP3 (LAME, Xing, Info) and AAC M4A files (iTunSMPB, edit list), and checks the format before a track starts (no silent track after a sample-rate change).

### m3pfix

- "Switch all on" on the Bug fixes and Features pages replaces the Presets page; the factory reset and My settings are on the Maintenance page.
- A player written by 1.0 is recognised; switches whose bytes changed since are shown as older versions and updated by the next write.

## 1.0 (2026-12-15)

First release: bug fixes and features for the FiiO M3 Pro with firmware FW1.1.1, each with its own switch; code pages, touch limits, home screen, player font, menu language, permanent ADB, clock and full backup.
