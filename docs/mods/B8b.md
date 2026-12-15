# B8b — Seek: stop waiting after 10 s

| | |
| --- | --- |
| m3pfix switch | "Seek: stop waiting after 10 s" (Bug fixes page), `MOD_SEEKWAIT` |
| Kind | Fix; in the "Bug fixes only" and "Recommended" presets |
| Changes | 104 bytes of code in `/usr/project/bin/player`, two ranges: 24 bytes in `av_task_seek` (0x875770–0x875787) and 80 bytes for the new function `seek_wait` in the code cave of the dead function `test_enter_usb_disk_mode` (0x530b6c–0x530bbb) |
| Takes effect | After "Restart player": the write stops the player, which starts again only with the reboot |
| Undo | Untick and "Write to player": the factory bytes are written back |
| Device status | Written to the owner's device on 2026-12-09 (checked by MD5); everyday use, seeking included, checked by the owner the same day; the timeout itself (a seek that never ends) has not been tested |
| Sources | [`research/investigations/B8.md`](../../research/investigations/B8.md) (fix 3, and the "Patches" section), [`research/work/B789/scripts/gen_b789.py`](../../research/work/B789/scripts/gen_b789.py), [`research/work/B8b/patch.json`](../../research/work/B8b/patch.json) |

## What changes for the user

Stock: every seek (the resume position at power-on, and the seek bar) waits until the decoder has finished it, without any time limit.
If the demuxer's seek never returns (a damaged or index-less file, or a saved position in a file that was replaced), the play thread waits forever and playback is frozen.

With B8b: the play thread stops waiting after about 10 s and carries on.
A normal seek is not affected: it finishes in well under 10 s and returns exactly as before.

B8b does not repair the decoder: if its worker is really stuck, it stays stuck, and the file may still not play (see "Interactions and risks").

## How the stock player works

A seek is a command executed by the play thread: the resume seek in `loop` (0x4b4574) and the seek bar through `handler_jump` (0x4cbba4) both call `av_ioctl(handle, 0x207, time)`, which ends in `av_task_seek` (0x8756e8) in the AV library part of `player`.
That code is position-independent: it reaches its helpers through the GOT (`$gp` = 0xaf7180 in this function).

`av_task_seek(ctx, time)`, condensed from the disassembly (the GOT entries `-0x7d30`, `-0x7ce0` and `-0x7d2c` were resolved from the ELF to `av_wait_sem`, `av_delay` and `av_give_sem`):

```text
875710..87572c  av_wait_sem(ctx->[0x4a8], -1)   ; take ctx's semaphore, no timeout
875734..875744  av_delay(120)
875748: lw    $gp, 0x10($fp)
87574c..875754  ctx->[0x410] = time              ; seek target
875758..875760  ctx->[0x408] = 6                 ; command 6 = seek
875764..87576c  ctx->[0x404] = 1                 ; "command pending" flag for the worker
875770: b     0x875790                ; test the flag first
875774: nop
875778: addiu $a0, $zero, 0xa         ; loop body: av_delay(10)
87577c: lw    $v0, -0x7ce0($gp)
875780: move  $t9, $v0
875784: jalr  $t9
875788: nop
87578c: lw    $gp, 0x10($fp)
875790: lw    $v0, 0x20($fp)          ; ctx
875794: lw    $v0, 0x404($v0)
875798: bnez  $v0, 0x875778           ; flag still set: poll again, without a limit
87579c: nop
8757a0..8757bc  av_give_sem(ctx->[0x4a8])        ; release the semaphore
8757c0: move  $v0, $zero              ; return 0
```

The worker thread `av_player_task` (0x8740f8) clears `ctx+0x404` only after the demuxer's seek (`fmt+0x89c`) has returned (store at 0x874af8), and it reaches the command check (0x874420) only while its status allows it.
So if the demuxer seek never returns, or the worker is blocked elsewhere, the calling thread polls forever.

The play thread is also the thread that the UI talks to through the single-slot command mailbox; the UI side waits at most 5 s for a command (`wait_cmd_done`, see `research/investigations/B6.md`), so the UI does not hang for ever, but playback does.

## What the patch does

The six words at 0x875770, from the `b` into the poll loop to the start of the loop body, are replaced by a call to a new bounded wait:

```text
875770: lw    $a0, 0x20($fp)          ; a0 = ctx
875774: jal   seek_wait               ; 0x530b6c
875778: nop
87577c: lw    $gp, 0x10($fp)          ; reload this function's $gp from its stack slot
875780: b     0x8757a0                ; the stock "give semaphore and return 0"
875784: nop
```

The reload of `$gp` is needed because `av_delay`, which `seek_wait` calls, sets `$gp` for itself; the stock loop reloads it after each delay for the same reason.
The rest of the old loop (0x875788–0x87579f) is no longer reached.
The stock code before 0x875770 (semaphore, `av_delay(120)`, setting the target, the command and the flag) and after 0x8757a0 is unchanged.

`seek_wait` (80 bytes at 0x530b6c, inside the dead `test_enter_usb_disk_mode`, after the F3 stub and the F7 helper) is ordinary non-PIC code with a stack frame:

```text
530b6c: addiu $sp, $sp, -0x20
530b70: sw    $ra, 0x1c($sp)
530b74: sw    $s0, 0x18($sp)
530b78: sw    $s1, 0x14($sp)
530b7c: move  $s0, $a0                ; s0 = ctx
530b80: addiu $s1, $zero, 1000        ; s1 = polls left
530b84: lw    $t0, 0x404($s0)         ; loop: flag still set?
530b88: beqz  $t0, 0x530ba4           ; no: the worker has taken the seek, return
530b8c: nop
530b90: jal   0x418d60                ; .pic.av_delay(10): the PIC stub sets $t9 and jumps to av_delay
530b94: addiu $a0, $zero, 10          ; delay slot: argument
530b98: addiu $s1, $s1, -1
530b9c: bnez  $s1, 0x530b84
530ba0: nop
530ba4: nop                           ; done:
530ba8: lw    $ra, 0x1c($sp)
530bac: lw    $s0, 0x18($sp)
530bb0: lw    $s1, 0x14($sp)
530bb4: jr    $ra
530bb8: addiu $sp, $sp, 0x20
```

As pseudo-code:

```c
void seek_wait(ctx_t *ctx)
{
    for (int left = 1000; left != 0; left--) {
        if (ctx->flag_404 == 0)     /* the worker has taken the seek */
            return;
        av_delay(10);               /* 10 ms */
    }
    /* about 10 s: give up waiting */
}
```

Like the stock loop, it checks the flag before the first delay, so a seek that is already done returns at once.
The limit is 1000 polls of 10 ms, about 10 s (plus the 120 ms that `av_task_seek` already waits before it sets the flag).
`$s0` and `$s1` are saved and restored, so the caller's registers are as the ABI requires.

The generator emulates `seek_wait` instruction by instruction: with the worker finishing after 1, 5 and 999 polls it returns after exactly that many delays, and with a worker that never finishes it gives up after 1000; each time `$s0`, `$s1` and `$sp` are checked to come back unchanged and every delay is checked to be `av_delay(10)`.

After a timeout `av_task_seek` releases the semaphore and returns 0, as after a successful seek.
The seek request stays in `ctx` (`0x404` = 1, command 6, the target); the worker performs it if it ever gets there, and the next `av_task_seek` simply overwrites target and command.

## Bytes written

<!-- generated:bytes -->

2 byte range(s), 104 bytes in all, in `/usr/project/bin/player` (file offset = VA − 0x400000).

#### VA 0x875770 (file offset 0x475770), 24 bytes, in `av_task_seek+0x88`

Code; 6 of 6 words change.

Factory:

```text
00875770: 07000010  b 0x875790
00875774: 00000000  nop
00875778: 0a000424  addiu $a0, $zero, 0xa
0087577c: 2083828f  lw $v0, -0x7ce0($gp)
00875780: 25c84000  move $t9, $v0
00875784: 09f82003  jalr $t9
```

Patched:

```text
00875770: 2000c48f  lw $a0, 0x20($fp)
00875774: dbc2140c  jal 0x530b6c
00875778: 00000000  nop
0087577c: 1000dc8f  lw $gp, 0x10($fp)
00875780: 07000010  b 0x8757a0
00875784: 00000000  nop
```

#### VA 0x530b6c (file offset 0x130b6c), 80 bytes, in `test_enter_usb_disk_mode+0x44`

Code; 20 of 20 words change.

Factory:

```text
00530b6c: f41b2b0c  jal 0xac6fd0
00530b70: 00000000  nop
00530b74: 1800c2af  sw $v0, 0x18($fp)
00530b78: a100023c  lui $v0, 0xa1
00530b7c: c40a4424  addiu $a0, $v0, 0xac4
00530b80: f41b2b0c  jal 0xac6fd0
00530b84: 00000000  nop
00530b88: 1800c2af  sw $v0, 0x18($fp)
00530b8c: a100023c  lui $v0, 0xa1
00530b90: fc0a4424  addiu $a0, $v0, 0xafc
00530b94: f41b2b0c  jal 0xac6fd0
00530b98: 00000000  nop
00530b9c: 1800c2af  sw $v0, 0x18($fp)
00530ba0: a100023c  lui $v0, 0xa1
00530ba4: a00d4424  addiu $a0, $v0, 0xda0
00530ba8: 24c2140c  jal 0x530890   ; check_file_exsit
00530bac: 00000000  nop
00530bb0: 21184000  move $v1, $v0
00530bb4: 01000224  addiu $v0, $zero, 1
00530bb8: 07006214  bne $v1, $v0, 0x530bd8
```

Patched:

```text
00530b6c: e0ffbd27  addiu $sp, $sp, -0x20
00530b70: 1c00bfaf  sw $ra, 0x1c($sp)
00530b74: 1800b0af  sw $s0, 0x18($sp)
00530b78: 1400b1af  sw $s1, 0x14($sp)
00530b7c: 21808000  move $s0, $a0
00530b80: e8031124  addiu $s1, $zero, 0x3e8
00530b84: 0404088e  lw $t0, 0x404($s0)
00530b88: 06000011  beqz $t0, 0x530ba4
00530b8c: 00000000  nop
00530b90: 5863100c  jal 0x418d60   ; .pic.av_delay
00530b94: 0a000424  addiu $a0, $zero, 0xa
00530b98: ffff3126  addiu $s1, $s1, -1
00530b9c: f9ff2016  bnez $s1, 0x530b84
00530ba0: 00000000  nop
00530ba4: 00000000  nop
00530ba8: 1c00bf8f  lw $ra, 0x1c($sp)
00530bac: 1800b08f  lw $s0, 0x18($sp)
00530bb0: 1400b18f  lw $s1, 0x14($sp)
00530bb4: 0800e003  jr $ra
00530bb8: 2000bd27  addiu $sp, $sp, 0x20
```

<!-- /generated:bytes -->

## How m3pfix detects and switches it

The mod is "on" when every byte range holds the patched bytes and "off" when every range holds the factory bytes; anything else makes m3pfix refuse to write (see [How writing works](../writing.md)).
Switching it writes only the bytes that differ, with the player stopped, and verifies the whole file by MD5 afterwards.

## Interactions and risks

- B7, B8, B8b and B9 were designed and built together, by one generator (`research/work/B789/scripts/gen_b789.py`).
- No byte range overlaps any other mod (`research/work/combined/scripts/check_all.py`).
- Patched alone onto the stock player the file has MD5 `3674d14999b86374593e45cdbca4032a` (also in `tests/test_mods.c`).
- Code cave: `test_enter_usb_disk_mode` (0x530b28, 248 bytes) has no callers (`xrefs.py` finds no reference to it), so its body is free; it is shared by four mods in fixed, non-overlapping slices: the F3 empty-slot title stub (0x530b28–0x530b3b), the F7 helper (0x530b40–0x530b6b), B8b `seek_wait` (0x530b6c–0x530bbb) and B4 `scan_wait` (0x530bbc–0x530c1f).
Each mod writes only its own slice, so they can be switched independently.
- With [B8](B8.md): B8 makes a resume that hangs happen only once; B8b ends the hang itself.
- B8b protects the play thread, not the decoder.
After a timeout the worker may still be stuck in the demuxer, so the file may stay silent, and later commands that need the worker (stop, next song, close) may also stall; with the 5 s limit of `wait_cmd_done` on the UI side the UI should stay usable, but this was not tested.
- If a seek legitimately takes longer than 10 s (a very slow card, a huge file without an index), the caller now stops waiting while the worker still seeks; the playback position is then updated later than the play thread expects.
No such case is known; it was not tested.

## How to verify on the device

These tests come from the investigation; none of the timeout tests has been run yet.

1. Everyday check (done on 2026-12-09): dragging the seek bar works as before.
2. If a file is known whose seek hangs the stock player, drag the seek bar to the problem position: with B8b, playback should come back (or at least the player should react) after about 10 s.
3. During such a hang, `adb shell ls /proc/<player pid>/task` and `cat /proc/<player pid>/task/*/wchan`: one thread should sit in a sleep (the 10 ms poll) while the worker thread is in a read or a futex; with B8b the sleeping thread should leave that state after about 10 s.
4. Resume test (with B8): seed `MEMORY_PLAY` by hand with a very large `POSITION` for a known file, restart, and confirm that the player gets past the seek.
