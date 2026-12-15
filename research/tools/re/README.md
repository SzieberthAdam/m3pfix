# Reverse-engineering helpers

← [Research index](../../README.md)

Run every script with `python -E -P` (not `-I`, which hides the `--user` packages `pyelftools` and `capstone`).

In Git Bash, prefix commands with `MSYS_NO_PATHCONV=1`.

All scripts take the ELF path as the first argument; they work best on `firmware/rootfs/out/usr/project/bin/player`, which keeps its symbol table.

- `syms.py <elf> <regex>` — list function/object symbols whose name matches the regex (address, size, type, name).
- `dis.py <elf> <func|0xADDR:SIZE> ...` — disassemble functions with call targets, globals and string literals annotated.
- `xrefs.py <elf> <cache.pkl> <func|0xaddr> ...` — callers (`jal`) and address references (`lui`/`addiu`, loads/stores) of a symbol; the first run builds the cache (slow, a minute or so), later runs are instant.
- `ptr.py <elf> <0xaddr> ...` — find a 32-bit pointer value stored anywhere in the file (callback tables, vtables).

Notes on `player`: non-PIC MIPS32 little-endian, built at -O0 with a frame pointer, so locals live at `N($fp)`.
Calls into shared libraries go through the PLT and are mislabeled by `dis.py` (shown as `close@@GLIBC+..`, `snd_pcm_writen+..`); treat those as "some libc call".
Logging boilerplate (`get_cur_date`, `get_log_file`, `stderr`, `[D]: [...]` format strings) can be filtered out with `grep -v`.
