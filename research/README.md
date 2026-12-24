# Research

The reverse-engineering behind m3pfix: what the FiiO M3 Pro firmware does, the reported bugs and requests, one report per item, and the tools.
Every page here links back to this index.
The device changes that m3pfix makes are documented for users in [`docs/`](../docs/README.md); the program itself is described in the [root README](../README.md).

## Start here

- [HANDOFF](HANDOFF.md): the state of the work and of the owner's player, the code caves in use, what remains and the open questions.
- [FINDINGS](FINDINGS.md): the firmware itself: partitions, file systems, the recovery and its signature check, the player program.
- [BUGS](BUGS.md): every reported bug and request, with its state.

## Bugs (B)

- [B1](investigations/B1.md): Gapless playback unreliable
- [B1c](investigations/B1c.md): Gapless playback for cue-sheet entries
- [B2](investigations/B2.md): Custom lock-screen wallpaper disappears after an hour or more
- [B3](investigations/B3.md): Custom EQ makes the output much weaker
- [B4](investigations/B4.md): Periodic freezes
- [B5](investigations/B5.md): Touchscreen insensitive / not smooth / responds incorrectly
- [B5b](investigations/B5b.md): Taps lost on file browser rows (exact-zero fling velocity)
- [B6](investigations/B6.md): "Reloads" while playing, skipping or seeking
- [B7](investigations/B7.md): SD card often reported as damaged although it is fine
- [B8](investigations/B8.md): Playback resume at power-on freezes on one song
- [B8c](investigations/B8c.md): Resume: the order of the calls that recreate the resume table
- [B9](investigations/B9.md): Playback stops for no reason, or songs are skipped
- [B10](investigations/B10.md): FW1.1.0 → FW1.1.1 update fails at 4–5% ("Update Failed"), nothing installs afterwards
- [B11](investigations/B11.md): Accented European letters displayed wrongly
- [B11b](investigations/B11b.md): Valid UTF-8 tags shown double-encoded
- [B12](investigations/B12.md): Bottom bar buttons take many taps
- B13: the crash keeper lost new crash sets (no report of its own; see [BUGS](BUGS.md) and [Permanent ADB](../docs/permanent-adb.md))
- [B14](investigations/B14.md): The player's log arrives late and is lost at rotation
- [B15](investigations/B15.md): Embedded covers over 1.5 MB are skipped without a word
- [B16](investigations/B16.md): The clock is sometimes reset to 2020-01-01 at a restart
- [B17](investigations/B17.md): The named folder pictures are never used
- [B18](investigations/B18.md): Shuffle skips a song at every gapless switch
- [B19](investigations/B19.md): MP3 and FLAC seeks land too early after a large tag or picture
- [B20](investigations/B20.md): A seek near the end of a DJ-mix track seems to play the next song early (no fault)
- [B21](investigations/B21.md): A click after every MP3 seek
- [B22](investigations/B22.md): The new track's cover comes quickly, with a black cover while it loads
- [F25](investigations/F25.md): Date and time formats on the status bar and the lock screen
- [F26](investigations/F26.md): Instant lock screen from a home icon and a Settings row
- [F29](investigations/F29.md): While music plays, the screen wakes on Now Playing
- [F30](investigations/F30.md): The screen-off time on the charger and on battery, with "never"
- [F28](investigations/F28.md): After a restart the interrupted song comes back paused
- [F27](investigations/F27.md): Lock screen without the playing song or its buttons
- [F24](investigations/F24.md): Texts that do not fit scroll ping-pong (Now Playing, Track Info, file browser, everywhere else)
- [F23](investigations/F23.md): Hungarian menu language

## Features (F)

- [F1](investigations/F1.md): ReplayGain and gapless playback for MP3 and AAC
- [F2](investigations/F2.md): Wake the screen by touching it
- [F3](investigations/F3.md): Rearrange the home-screen icons
- [F5](investigations/F5.md): Show the bitrate in the file information
- [F6](investigations/F6.md): DAC identity and the eight "filter" modes
- [F7](investigations/F7.md): Room below the last list item
- [F8](investigations/F8.md): Letter bar at the right edge of the lists
- [F9](investigations/F9.md): Moving marks beside the letter bar
- [F10](investigations/F10.md): Letters for folders in the file browser
- [F11](investigations/F11.md): Set the device clock from the PC
- [F12](investigations/F12.md): Free home-screen arrangement
- [F13](investigations/F13.md): Custom font
- [F14](investigations/F14.md): Copy the FW1.1.1 update to a player on other firmware
- [F15-F16](investigations/F15-F16.md): Save and apply settings; factory reset
- [F17](investigations/F17.md): Cancel a media library update
- [F18](investigations/F18.md): Multi-file cue sheets
- [F19](investigations/F19.md): Enter a cue sheet like a folder
- [F20](investigations/F20.md): Track numbers in cue sheets
- [F21](investigations/F21.md): No delete on the player
- F22: No swipe up to Home (in the report of [B12](investigations/B12.md))

## New requests (N)

- [N2](investigations/N2.md): Keep USB ADB alive when the player switches USB to mass storage
- [N3](investigations/N3.md): Auto update (media library) switch is not saved at once
- [N3b](investigations/N3b.md): Settings that reach song.db only at a normal power-off

## Menus and settings (S)

- [S1](investigations/S1.md): Settings menu: can new items be added?
- [S2](investigations/S2.md): Runtime-configurable patches
- [S3](investigations/S3.md): Factory and test menu entry

## Briefs for agents

- [BRIEF](investigations/BRIEF.md): the common brief for investigation agents (house rules, tools, report format).
- [PATCH-BRIEF](investigations/PATCH-BRIEF.md): the common brief for patch-design agents.

## Tools

- [Reverse-engineering helpers](tools/re/README.md): symbols, disassembly, cross-references, pointers and unreferenced functions of the player program.
- `tools/gen/`: generators for the documentation and for files built into m3pfix; `tools/dev/`: device capture, link check and the public-repository publish script.
- `work/<id>/`: each item's patch specification (`patch.json`), its generator with emulator under `scripts/`, and captures (`check/` stays out of git).
