#!/bin/sh
# disassemble functions and keep only calls, strings, branches, immediates, globals
P=firmware/rootfs/out/usr/project/bin/player
MSYS_NO_PATHCONV=1 python -E -P research/tools/re/dis.py $P "$@" | grep -v -E "get_cur_date|get_log_file|stderr|\[D\]|snd_pcm_writen|close@@GLIBC_2.0\+0x50|malloc@@GLIBC_2.0\+0x120|'factory_win.c'|0x2c\(\\\$sp\)" | grep -E "====|jal|jalr|; |b[a-z]* |addiu +\\\$[a-v][0-9], \\\$zero|slti|lui" | grep -v -E "lui +\\\$v0, 0xa[0-9a-f] *$|lui +\\\$v0, 0xaf *$|lui +\\\$v1, 0xa2 *$|lui +\\\$v1, 0xaf *$|lui +\\\$a1, 0xa2 *$"
