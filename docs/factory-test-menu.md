# The factory test menu

The FW1.1.1 player has a hidden test menu from the factory.
m3pfix has no switch for it: it is reached with one empty file on the SD card, and this page explains how and what is in it.
Nothing in it was tried on a device; the description comes from the player's code ([`research/investigations/S3.md`](../research/investigations/S3.md)).

## How to open it

1. Put an empty file named `M3Pro20200418.bin` in the root of the SD card (the content does not matter, only the name).
2. Open Settings: a fourth row, `tool`, appears below the usual three; no restart is needed.
   With [F26](mods/F26.md)'s Lock screen row on, it is the fifth row.
3. Tap it: three buttons, Touch test, Display test and Other test.

To hide it again, delete the file and open Settings once more.

Copy the file to the card either from the PC while the player is connected as a drive, or through ADB, but not both at the same time.

## What is in it

- Touch test: draws the points you touch; a short press of the power key clears and closes it.
- Display test: shows the pictures (PNG, JPG, BMP) in the root of the card full screen, one after the other; any key except power closes it.
- Other test: a list of 13 rows with Chinese labels only.

| Row | Label | What it does | Safe? |
| --- | --- | --- | --- |
| 1 | 幻灯片 | Colour slideshow | Yes |
| 2 | TP电源复位10S | Switches the screen power off and on every 10 s while open | Yes; the screen blinks |
| 3 | TP电源复位5Min | The same every 5 minutes | Yes |
| 4 | TP棋盘 | Touch grid test | Yes |
| 5 | ADB调试模式 | Switches USB to ADB | The card drive disappears from the PC until the cable is replugged or the player restarts |
| 6 | USB HOST眼图测试 | USB test signal mode | No: USB stops working until row 7 or a restart |
| 7 | 退出USB HOST眼图测试 | Ends the USB test signal mode | Yes |
| 8 | 计步器灵敏度调节 | Pedometer sensitivity | Does nothing (the M3 Pro has no pedometer) |
| 9 | 计步器 | Pedometer count | Does nothing |
| 10 | 录音 | The recorder | Yes; writes a WAV file only if you record |
| 11 | 系统睡眠 | Puts the system to sleep at once | Not tested; a restart wakes it |
| 12 | 使能USB HOST | Labelled "enable USB host", but removes the sound drivers | No: no sound until a restart, and the player may hang |
| 13 | 查看TP固件版本号 | Shows the touch controller's firmware version | Yes |

Nothing in the menu writes the firmware, the settings or the media library, and a restart undoes every row.

## The other factory mode: do not use

A second, separate factory test starts when a file named `M3Pro.bin` is in the root of the card and Play/Pause is held while the player starts.
It runs a key, screen, standby and audio test, and on exit it saves factory values over your settings: volume 60, play mode, output, lock screen, sleep timer and backlight time.
Its line-out test plays at line level, which is loud in headphones.
Do not keep a file named `M3Pro.bin` on the card.

## Related

- The 10 taps on the About page that switch on ADB are a different mechanism and need no file ([Permanent ADB](permanent-adb.md)).
