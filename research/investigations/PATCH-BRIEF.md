# Common brief for patch-design agents

← [Research index](../README.md)

## Context

Read `research/investigations/BRIEF.md` first: its context, rules (repo-only work, untrusted inputs, `python -E -P`, `MSYS_NO_PATHCONV=1`, read-only device access) and Markdown rules all apply.
Read `HANDOFF.md` for the current state of play.

The investigation found the cause; this step turns it into an exact, verified binary patch that m3pfix can apply.
Do not edit the m3pfix sources (`src/`, `tests/`, `docs/`): the parent session integrates the results.

## Baseline

The patch target is the stock FW1.1.1 file `firmware/rootfs/out/usr/project/bin/player`.
Your patch must not overlap the code page table, its 4-byte code patch at VA `0x53a21c`, or any edit in `src/mods.c`: if you use a code cave, take it from the free ones in `HANDOFF.md` ("Code caves in use"), state its exact range, and prefer the smallest cave that fits.

## Deliverables

1. `research/investigations/<ID>.md`: update the existing report (or create it with the `BRIEF.md` skeleton) with a `## Patch` section: what changes, why it is safe, the side effects.
2. `research/work/<ID>/patch.json`: a list of edits, each `{"va": "0x…", "file_offset": "0x…", "orig": "<hex>", "new": "<hex>", "note": "…"}`, plus top-level `"target": "usr/project/bin/player"`, `"stock_md5"` and `"patched_md5"` (MD5 of the stock file with only your edits applied).
3. `research/work/<ID>/scripts/gen_<id>.py`: checks the stock bytes, assembles the patch, runs it in the instruction-level emulator on the cases of the report, checks the overlaps, and writes `patch.json` (see `HANDOFF.md`, "How a mod is made").

## Rules for the patch

- Smallest change that does the job; data patches beat code patches; NOPs and constant changes beat code caves.
- Respect MIPS delay slots, `$gp`-relative addressing and the PIC call convention (`lw $t9, …($gp)`; `jalr $t9`) when you call a function.
- No on-device writes: describe the on-device test (commands to push the patched file to `/tmp` and compare, then what to check after the parent installs it) in `## Proposed on-device tests`.
- Final reply to the parent: at most 150 words with the status, the cave range if any, and the report path.
