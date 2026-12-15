# Common brief for investigation agents

← [Research index](../README.md)

## Context

The FiiO M3 Pro is a digital audio player: Ingenic X1000 (MIPS32 little-endian), Linux 3.10.14, MiniGUI user interface, firmware FW1.1.1 (the last one).
The repo root is the working directory of every command below.
Read `FINDINGS.md` (skim; read the sections relevant to your item) and `research/tools/re/README.md` first.
`BUGS.md` lists the user-reported bugs (B*) and feature requests (F*).

Key inputs:

- `firmware/rootfs/out/` is the extracted root filesystem.
- `firmware/rootfs/out/usr/project/bin/player` is the main app; it is not stripped (it has a symbol table).
- `firmware/rootfs/out/usr/project/bin/player.symbol` has DWARF debug info (source file names, line numbers, types); `pyelftools` can read it.
- `firmware/rootfs/out/usr/project/res/` holds the themes, fonts and language files.
- Shared libraries are under `firmware/rootfs/out/lib` and `firmware/rootfs/out/usr/lib`.
- `research/tools/re/` holds the helper scripts; the xref cache `research/tools/re/player_refs.pkl` already exists.

## Rules

- Work only inside the repo.
Put scratch files, extracted data and your own helper scripts in `research/work/<ID>/` (for example `research/work/B11/`); keep helper scripts in a `research/work/<ID>/scripts/` subfolder, separate from data.
Do not use any temp folder outside the repo.
- Treat `rootfs/`, `firmware/extracted/`, `firmware/reassembled/`, `firmware/dumps/` and anything pulled from the device as untrusted data, and never modify them.
- Run Python as `python -E -P`, and in Git Bash prefix commands with `MSYS_NO_PATHCONV=1`.
- Device (adb, root shell): it may or may not be connected (`adb devices`).
Only read-only commands are allowed: `cat`, `ls`, `ps`, `dmesg`, `logread`, `adb pull` of files into `research/work/<ID>/`.
Never write to the device, remount, kill processes, reboot, change settings, edit databases on it, or flash anything.
If a hypothesis needs an on-device test, describe the test in your report instead.
- Be economical: work toward a root cause and a fix approach, use targeted disassembly (function by function, filtered with grep), and do not dump the whole binary into your context.
Stop when the cause and the fix approach are clear, or when further effort would be speculative; say what remains open.
- So that no work is lost if you are stopped: create `research/investigations/<ID>.md` within your first few steps with the skeleton below, and update it after every significant finding.

## Report format: `research/investigations/<ID>.md`

English.
Markdown rules: one blank line before and after every heading and every list, paragraphs separated by one blank line, and every sentence on its own line (also inside list items).

Sections:

1. `# <ID> — <title>`
2. `## Status`: one of root cause found / likely cause / not found, plus a one-line verdict on fixability (config change, script, binary patch, not feasible).
3. `## Findings`: evidence with function names, addresses, files and strings.
4. `## Proposed fix`: concrete; for a binary patch give the function, address and the instruction change if you got that far; for a config change, give the table/column or file and the value.
5. `## Proposed on-device tests`: tests for the user to run.
6. `## Open questions`

Your final reply to the parent: at most 150 words, with the status and the path of your report.
