# Set clock from PC (F11)

| | |
| --- | --- |
| m3pfix switch | "Set clock from PC" in the player panel (`pp_set_clock`, job `JOB_SET_CLOCK`) |
| Changes | The system clock and the hardware clock (RTC) of the M3 Pro |
| Takes effect | At once; the status bar shows the new time from its next minute update |
| Undo | Set the time again (on the player or with the button) |
| Device status | Used on the owner's device on 2026-12-10 and 2026-12-14; the time survives reboots and a full power-off (checked on 2026-12-15), but was lost on some earlier occasions (see "Notes"); the display of the player's clock is in use since 2026-12-14 |
| Sources | [`src/player_patch.c`](../src/player_patch.c), [`research/investigations/F11.md`](../research/investigations/F11.md) |

## How the player keeps time

- The device has no time zone configured: `date` prints UTC, and the player shows the system clock as it is (`toolbar_format_time` formats `get_cur_date`, which is `time` + `localtime`, as `%02d:%02d`).
- The SoC has a real-time clock (`/dev/rtc0`, driver `jz-rtc`), read at boot; busybox `hwclock` reads and writes it.
- The player's own time setting (`set_time`) calls `settimeofday` and `write_rtc`.
- The status bar redraws the time from a periodic message (`toolbar_update_time_callback`, registered by `init_toolbar` through `register_message_subscriber`), so a changed clock shows from the next update, not at once.

## What m3pfix does

It formats the PC's local time and runs, in the root shell:

```sh
date -s 'YYYY-MM-DD HH:MM:SS' >/dev/null && hwclock -w && date '+%Y-%m-%d %H:%M:%S'
```

- `date -s` sets the system clock (as UTC, since the device has no zone; so the device shows the PC's local wall-clock time).
- `hwclock -w` copies the system clock into the RTC, so the time survives a restart and a power-off (see "Notes" for the times it was lost).
- The last `date` prints the time the device now has; m3pfix logs it, or the error if the command failed.

Then it reads the player's clock again (`date +%s`, see below).

`test_apply clock` runs the same function from the console.

## The player's clock in m3pfix

"Read player" and "Set clock from PC" also read the player's clock with `date +%s` (`pp_read_clock`), together with this computer's time at that moment.
The row "Set clock from PC" then shows it under its title ("The M3 Pro's clock: YYYY-MM-DD HH:MM"), next to this computer's time on the right.
The shown time runs on from the moment it was read: it is the read value plus the time passed on this computer since then, formatted as UTC, because the player shows its clock as UTC.
A year 2020 date there means the clock was lost at the last restart.

## Notes

- Because the device keeps no zone, daylight-saving changes are not followed; press the button again after a change.
- The player's `/data/userfs/def_time.cfg` (value `1` on the owner's device) is not touched.
- The time is not always kept: after restarts on 2026-12-13 and 2026-12-14 the clock started from 2020-01-01 again, but after the m3pfix write-and-restarts of 2026-12-14 23:31 and 23:55 it was right (one minute after each boot).
A full power-off keeps it too: on 2026-12-15 the player was switched off with the USB cable out (shutdown at 23:59:20) and on again about three minutes later; at boot the kernel set the clock from the RTC (`jz-rtc: setting system clock to 2026-12-15 00:02:58 UTC`), and it was within a second of the PC's.
But the restart after an m3pfix write at about 00:48 on 2026-12-15 lost it again: at that boot the kernel set the clock from the RTC to `2020-01-01 00:00:07`, while the restarts at 23:55 and 00:03 kept it.
So the RTC sometimes loses the time at a reboot: the cause is FiiO's start script, which launches the player again during every shutdown; that player sets 2020-01-01 when it cannot read `/data/userfs/def_time.cfg` any more ([B16](mods/B16.md) fixes it).
The clock shown in m3pfix tells whether it was lost (a 2020 date).
