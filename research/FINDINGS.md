# FiiO M3 Pro — firmware reverse-engineering findings

← [Research index](README.md)

This document captures everything learned while reverse-engineering the FiiO M3 Pro firmware shipped in `M3Pro.zip`.

The headline result is a hardware-free, passwordless **root shell** over USB ADB, unlocked from the device UI.

Confirmed working on-device on 2026-11-21.

## Device identity

| Property | Value |
| --- | --- |
| Model | FiiO M3 Pro (digital audio player) |
| SoC | Ingenic X1000 (XBurst MIPS32, little-endian), board machine name `halley2`, FiiO "J3" platform |
| Kernel | Linux 3.10.14-g37b5666, gcc 4.7.2 (Ingenic 2016.11), built by `FiiO@asc`, `#3 PREEMPT Mon Apr 26 2021` |
| Userland | Buildroot 2014.05, BusyBox |
| UI | MiniGUI; main app `/usr/project/bin/player` (MIPS ELF, ~8.14 MB, not stripped; `player.symbol` carries DWARF) |
| DAC | ESS ES9218P: the player opens `/dev/es9218` and sets the volume through the ES9218 mixer controls |
| PMU / charger | X-Powers AXP173 |
| Bluetooth | CSR8675 (I2S + UART0); A2DP SBC / AAC / aptX / aptX-HD / LDAC; works as source and sink |
| WiFi | Broadcom BCM43438; AP mode via `hostapd` (default SSID `ingenic_test`, open) |
| USB-C CC | TI TUSB320; USB OTG controller Synopsys DWC2 (`jz-dwc2`) |
| Touch | Hynitron CST3xx |
| Display | `truly_tft240240` SLCD panel, PWM backlight; MiniGUI `defaultmode=340x800-16bpp` |
| Flash | Ingenic SFC SPI-NAND (`jz_sfc_nand`), 128 MB |
| RAM | 64 MB DDR (about 57 MB usable on the owner's player; the x-loader patches `mem=` and also knows 32 MB) |
| Firmware version | FW1.1.1 |

Note on the DAC: the player also contains code and a debug path for an AKM AK4377 (`/sys/kernel/fiio/debug/fiio_ak4377`), a leftover of the shared FiiO code line; the kernel has no driver for it.
The filter setting writes the ES9218P's register 7, checked against the datasheet ([F6](investigations/F6.md), [`docs/dac-filter.md`](../docs/dac-filter.md)).

## Firmware package structure

`M3Pro.zip` unpacks to `recovery-update/` containing `global.xml` and a `nand/` folder with `update000.zip` … `update074.zip`.

Every `updateNNN.zip` is an Android-style OTA package signed with SignApk (`META-INF/CERT.RSA`, `META-INF/com/android/otacert`).

`update000.zip` additionally carries `device.xml` and `update.xml`, which describe the flash layout and image list.

The three firmware images are split across the chunks:

- `x-loader-pad-with-sleep-lib.bin` — 1 chunk (`update001`), 26 624 bytes, flashed at offset `0x0`.
- `xImage` (kernel) — 4 chunks (`update002`–`005`), 3 153 984 bytes, flashed at `0x100000`.
- `system.ubi` (UBIFS rootfs) — 69 chunks (`update006`–`074`), 70 090 752 bytes, flashed at `0xb20000`.

The chunks concatenate in sorted filename order to reconstruct each image exactly (sizes match).

## Flash / partition layout

From `device.xml` (128 MB NAND, `capacity=0x8000000`):

| Partition | Offset | Size | MTD |
| --- | --- | --- | --- |
| uboot (holds the x-loader) | `0x0` | `0x100000` | mtdblock0 |
| kernel | `0x100000` | `0x420000` | mtdblock1 |
| recovery | `0x520000` | `0x600000` | mtdblock2 |
| rootfs | `0xb20000` | `0x5000000` | mtdblock3 |
| data | `0x5b20000` | `0x24e0000` | mtdblock4 |

The `recovery` partition is NOT included in `M3Pro.zip`.
It was dumped from the rooted device on 2026-12-08; see the next section.

The on-device `/proc/mtd` matches this table exactly (erase block `0x20000`).

## Recovery partition (dumped from the device)

Dumped with `dd if=/dev/mtd2ro of=/tmp/recovery.bin bs=131072` over the root ADB shell, then `adb pull`.

The dump is `firmware/dumps/recovery.bin`: 6 291 456 bytes, MD5 `7548bfdda9b06951ab04f178dd542eeb` (identical on the device and on the PC).

Contents:

- A uImage `Linux-3.10.14-g8959bc8`, built 2020-04-15, 4 780 032 bytes, data CRC valid; the rest of the partition is `0xFF`.
- The kernel is a self-extracting gzip image (payload at offset `0x4060`), decompressed to `firmware/dumps/recovery_unpacked/recovery_kernel.bin`.
- The initramfs is an xz-compressed cpio at offset `0x666560` of the decompressed kernel, extracted to `firmware/dumps/recovery_unpacked/initramfs/` (file list in `initramfs_list.txt`).

Initramfs highlights:

- `/sbin/recovery` — the "Linux recovery updater" (Ingenic-style; minizip, libmtd, ubi tools built in), started by `/etc/init.d/S99recovery`.
- `/res/key/key.pub` — one public key in Android `mincrypt` "v2" format: RSA-2048, exponent 65537, `n0inv=0xfb59a363`.
- `/etc/recovery.conf` — a network update server `http://194.169.2.59:8008/data/recovery` (a factory LAN address).
- `/sbin/envsetup.sh` — mounts the data partition, copies WiFi/ADB tools from it, and sets a fixed ethernet IP `194.169.2.60`; a factory flashing setup.
- Updates come from storage (`M3Pro.zip` → `recovery-update/<dir>/updateNNN.zip`, `update.xml`) or from the network.

### OTA signature enforcement

The recovery updater checks every package with the Android "whole-file signature" scheme (the AOSP `verifier.c` logic): RSA-2048 over SHA-1, the signature stored in the zip comment footer.

Its strings include `whole-file signature verified against key %d`, `failed to verify whole-file signature` and `Failed to verify file: %s`, and it loads keys from `/res/key/key.pub`.

Every official chunk zip carries the matching SignApk footer (zip comment 1567 bytes, `sigStart=1549`, marker `0xFFFF`).

Consequence: a self-built or modified `M3Pro.zip` will be rejected by recovery unless it is signed with FiiO's private key, which we do not have.

This does not block modifications: with the root shell the MTD/UBI volumes can be written directly, without going through recovery.

### Enforcement confirmed by disassembly

`/sbin/recovery` is a stripped, non-PIC MIPS32 LE executable; functions below are named by address (starts taken from `.pdr`).

- `0x4097b0` is the core verifier (AOSP `verify_file`).
It loops over the loaded keys and calls `RSA_verify(key, sig, 256, sha1)` at `0x46f880`; the key stride is 524 bytes (mincrypt `RSAPublicKey`).
It returns 0 on exactly one path, right after logging `whole-file signature verified against key %d`.
Every other exit (open/read errors, short or malformed footer, EOCD mismatch, no key matching) returns 1.
- `0x40406c` is the wrapper: it loads `/res/key/key.pub` (failure → `-1`), calls the verifier, and returns `-1` when the result is 1, else 0.
Since the verifier only ever returns 0 or 1, the "anything but 1 is success" test is not exploitable.
- The wrapper has three call sites (`0x4042a0`, `0x405434`, `0x4066c8`), and every one is followed by `bltz` to an abort path.
- In `0x4041d4` (verify-then-unzip for each package) the check runs before `/usr/bin/unzip`, so nothing from an unsigned package is unpacked or written.
- The abort paths delete `/tmp/update` and the `recovery-update` folder and log `update failed! start remove update_recovery`.

Conclusion: an unsigned or re-signed (with a foreign key) package is rejected before any flash write.
The only ways around it are writing flash directly from the root shell, or patching `/sbin/recovery` in the `recovery` partition (risky: a broken recovery removes the update safety net).

## Boot flow

The x-loader is a first-stage SPL (there is no u-boot stage).

It initializes DDR, reads the kernel from NAND, and jumps to the uImage at `0x80F00000`.

It hard-codes the kernel command line.

The normal-mode command line is:

```
mem=xxM@0x0 no_console_suspend console=ttyS2,115200n8 lpj=5009408 ip=off init=/linuxrc ubi.mtd=3 root=ubi0:rootfs ubi.mtd=4 rootfstype=ubifs rw
```

Key consequences: the serial console is UART2 (`ttyS2`) at 115200 8N1, and the rootfs is mounted read-write.

Recovery mode is selected by any of: a NAND flag word `0x5a5a5a5a`, the CPM scratch register `0xB0000034` low half equal to `0x1a1a` (a software "reboot to recovery"), or GPIO `PA19` held low at boot (the physical key combo).

Userspace boot: `/init` → `/sbin/init` (BusyBox) → `/etc/inittab` → `/etc/init.d/rcS` → the `S??*` scripts in order.

`/etc/init.d/S90adb` is the master launcher despite its name; it starts ADB and USB mass storage, then launches the player via `/usr/project/bin/play.sh`.

`play.sh` runs `player_daemon`, which forks `player` and auto-restarts it on exit.

## Access / accounts

`/etc/passwd` gives root the shell `/bin/sh`.

`/etc/shadow` has `root::…` — the root password field is EMPTY, so root has no password.

`/etc/securetty` permits root login on the console and on `ttyS0`–`ttyS3`.

Two shells land as root with no password: the always-on `::respawn:-/bin/sh` on `/dev/console` (the UART), and `/sbin/adbd` over USB.

`adbd` is started in an infinite loop by both `/etc/init.d/S90adb` and `/etc/init.d/S90misc` (via `/sbin/adbserver.sh`), so the daemon is always running.

However, the `adb` USB gadget function is NOT exposed by default — the `mass_storage,adb` enable block is commented out in both scripts, and the player selects USB functions at runtime.

## How to get a root shell (hardware-free)

This is the primary method, confirmed on-device.

1. On the player, open `Settings → About` (device-info screen).
2. Tap the SD-card-size row — the 3rd row, just under the firmware-version line — 10 times quickly.
3. Keep each tap within about 0.4 s of the previous one; a longer pause resets the counter to 1.
4. An `ADB MODE` popup confirms success.
5. On a PC, run `adb devices` (the device appears), then `adb shell`, then `id` — `uid=0(root)`.

Why it works (from disassembly of `player`): the About-screen click handler `item_on_click` counts rapid taps, and on the 10th tap it dispatches on the tapped row's id.

Row id `2` calls `enable_adb_debug()`, which writes `functions=adb`, VID `18d1`, PID `d002`, `enable=1` to `/sys/class/android_usb/android0` and shows the `ADB MODE` dialog.

Row id `1` copies logs to the SD card, and row id `6` shows the touch-IC version; those are harmless.

The empty root password then makes `adb shell` a root shell.

Alternative path: the engineering test screen (`ui/test/other_test.c`) has an `ADB` item (`test_enter_usb_adb_debug_mode`) that runs the same enable commands, but entering the factory/test menu needs a separate trigger, so the About-screen tap is simpler.

## Making ADB permanent

The rootfs mounts read-write, so a one-time root shell is enough to persist the change.

From a root shell, remount and edit the boot script:

```
mount -o remount,rw /
```

In `/etc/init.d/S90adb`, uncomment the block that sets the USB gadget, so it reads roughly:

```
echo 0 > /sys/class/android_usb/android0/enable
echo 18d1 > /sys/class/android_usb/android0/idVendor
echo d002 > /sys/class/android_usb/android0/idProduct
echo mass_storage,adb > /sys/class/android_usb/android0/functions
echo 1 > /sys/class/android_usb/android0/enable
```

After a reboot, ADB is exposed on every boot without the tap trick.

Always back up the original script before editing.

The method in use on the owner's device leaves `S90adb` untouched: m3pfix installs a separate `/etc/init.d/S89m3pfix_adb` that runs the same five writes with `adb` alone, and then a watcher.
The player writes `enable=0` when the USB screen is left, the cable is unplugged or the Bluetooth receiver starts; the watcher waits until `enable` has read 0 for 3 seconds in a row and turns ADB-only USB back on, so ADB works while the player is in normal use (`src/player_patch.c`, `research/investigations/N2.md`).
In file transfer mode the N2 patch keeps ADB in the gadget (`mass_storage,adb`).

## Guaranteed fallback: UART serial console

If the tap trick ever stops working, the UART always yields root.

The console is `ttyS2` at 115200 8N1, and `/etc/inittab` runs a passwordless root shell there (`::respawn:-/bin/sh`).

This needs opening the device and attaching a 3.3 V USB-to-UART adapter to the `ttyS2` TX/RX/GND test points; do not use a 5 V adapter.

## Modifiable behaviors

Most playback and system settings live in SQLite tables on the `/data` UBIFS partition (`PLAYCONFIG`, `SYSCONFIG`, `EQ_CONFIG`, `CUSTOM_GAIN`), editable at runtime from a root shell.

- Maximum volume: `PLAYCONFIG.MAX_VOL` (the UI itself spans 30–60; raising this lifts the cap).
- Default / boot volume and balance: `BOOT_VOL`, `CUSTOM_VOL`, `BALANCE`.
- Equalizer: 5-band at 62 / 250 / 1k / 4k / 16k Hz (`EQ_CONFIG`, `CUSTOM_GAIN`).
- Gapless, fade: `GAP`, `FL`; `REPLAY_GAIN` is stored but has no effect in the stock player (see [F1](investigations/F1.md)).
- DAC digital filter: `WAVE_FILTER` (8 low-pass modes), plus `DAC_MODE`.
- Output and SPDIF: `OUTPUT` (Phone Out / Line Out), `SPDIF_MODE`.
- USB default mode: `SYSCONFIG.USB_MODE` (charge / mass storage / USB-DAC).
- Automatic media library update: `SYSCONFIG.UML` (1 = auto, 0 = manual), also in the stock UI under `Settings → Update media library → Auto update`; see "Media library scanning".
- WiFi AP: `/etc/hostapd.conf` (SSID `ingenic_test`, currently open), `/etc/udhcpd.conf`.
- Bluetooth: `/etc/bluetooth/main.conf` (name, class, discoverability).
- Un-silence boot console: remove `echo 0 > /proc/sys/kernel/printk` near the end of `/etc/init.d/S90adb`.
- Serial login: uncomment the `ttyS3` getty in `/etc/inittab`.
- Root password: set a hash in `/etc/shadow` to close the empty-password login.
- Display / touch: `/etc/MiniGUI.cfg` (`defaultmode=340x800-16bpp`), `/etc/ts.conf`.

## Media library scanning

Every automatic library scan in `player` is gated by `get_uml_mode() == 1` (the `SYSCONFIG.UML` column, read at boot by `load_cb`):

- `usb_destroy` (`usb_win.c`), when the PC/USB mass-storage connection ends;
- `dialog_dismiss_callback`, after the SD-card inserted/removed dialogs (`show_tf_in_dialog`, `show_tf_out_dialog`);
- `disw_cb` (`sd_event.c`) → `update_ml` → `scan_with_ui`.

The manual entries are `Settings → Update media library → Update now` (`on_item_click` → `createSacnView` → `show_scan_win`) and the `umll_select_enter` / `dlg_uml_msg_handler` menus.
`refresh_uml_wrap` scans unconditionally, but nothing references it (dead code).

Persistence (stock; [N3b](investigations/N3b.md) changes it): the player keeps settings in memory and writes them to `song.db` only on a normal power-off (`power_off` → `save_config` → `save_sys_config`) or on a few dialogs that save explicitly; the `Auto update` switch (`on_item_click` in the scan settings) does not save.
A reboot from the shell or a crash therefore loses settings changed since the last normal power-off; this happened once during testing (the switch came back on after a patch reboot).

Turning `Auto update` off was confirmed on-device (2026-12-08): after copying music over USB and unplugging, no scan starts, and the new files are playable at once through Browse.
No binary patch is needed for this.

## Hidden / debug features

- Factory Mode (`ui/win/factory/factory_win.c`): LCD color tests and key tests.
- DFU mode window (`dfu_mode_win.c`).
- `/testsuite/` Ingenic hardware test harness (`runtest.sh`, mic record/playback, suspend/resume, storage stress).
- On-device `gdb` at `/usr/project/bin/gdb` plus the un-stripped `player.symbol`.
- SD core-dump trigger: a file named `/mnt/sd_0/fiio_linux_app_debug_cmd` on the card enables core dumps to `/mnt/sd_0/M3Prolog/` (it does NOT open a shell).
- Firmware update path: the player reads `/mnt/sd_0/M3Pro*.bin` / `M3Pro.zip` from the SD root.

## Open questions and caveats

- OTA signature enforcement: answered and confirmed by disassembly; packages must carry an RSA-2048 whole-file signature from FiiO's key, and a failed check aborts before any unzip or flash write (see "OTA signature enforcement").
Direct MTD/UBI writes from the root shell bypass recovery entirely.
- The DAC is an ES9218P (see "Device identity").
- The findings are read from the FW1.1.1 player binary; the About row and the `ADB MODE` popup are confirmed on the device.

## Reproduction (tooling)

- Unpack: `unzip`.
- Reassemble: concatenate the chunk payloads in sorted order.
- Extract UBIFS: `pip install --user ubi_reader`, then `python -m ubireader.scripts.ubireader_extract_files -k -o <out> system.ubi` (symlink / chown warnings on Windows are harmless; file contents are intact).
- Disassemble: `pip install --user pyelftools capstone`, then parse the ELF and disassemble with capstone in `CS_ARCH_MIPS` + `CS_MODE_MIPS32 | CS_MODE_LITTLE_ENDIAN`.
- Treat the extracted firmware as untrusted data: keep analysis scripts in a separate directory and pass binary paths as arguments.
- Screenshots: `python -E -P research/tools/dev/fbshot.py <out.png>` reads `/dev/fb0` (340 × 800, RGB565) over ADB; it works while the player is in normal use, and a frame taken during a redraw can show a row twice or a missing glyph.

## Key paths in this repo

- `firmware/M3Pro.zip` — the original signed OTA package (FiiO's; not in this repository, like everything under `firmware/`).
- `firmware/extracted/recovery-update/nand/` — the unpacked chunk zips and their XML manifests.
- `firmware/reassembled/x-loader.bin`, `firmware/reassembled/xImage`, `firmware/reassembled/system.ubi` — the three reconstructed images.
- `firmware/rootfs/out/` — the extracted root filesystem.
- `firmware/dumps/recovery.bin` — the raw `recovery` MTD partition dumped from the device.
- `firmware/dumps/recovery_unpacked/` — the recovery kernel decompressed, its initramfs extracted, and the initramfs file list.
