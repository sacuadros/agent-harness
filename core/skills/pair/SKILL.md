---
name: pair
description: "Build a slice or a change with its tests first. Use automatically after the backlog is approved, for an OpenSpec task, or when the user says \"pair\"."
---

# Pair

You drive and keep going; the user steps in only when needed. Work on one slice at a time: the next unchecked one in the approved backlog, the OpenSpec task, or the change the user asked for.

## Steps

1. **Say what done means.** Two to five lines: the behavior the user will see, and what stays out. When the slice changes a system boundary, a service contract, or a data flow, load the `software-architecture` skill first. If something is still open after reading the code, ask it all in one round.
2. **Tests.** Write the slice's tests at the level the user would check (endpoint, UI, or CLI): one per rule, and one per existing behavior you touch. Run them once and confirm they fail for the expected reason.
3. **Code.** Write the minimum code that passes them and run the focused tests again. Refactor only to remove duplication this slice created.
4. **Close the slice.** Run the suite once. Check each line from step 1 against something observed: test output, or a command or URL the user can try. Then start the next slice; stop here only when the user said "con pausas".

For a reproducible bug, or when the user says "pair", go one test at a time instead: one failing test, the code that passes it, then the next. With "pair", stop after each one.

## Stop and report

- **The same failure twice** after a fix attempt: load the `systematic-debugging` skill and find the root cause before a third attempt.
- **A test in the way:** do not edit, skip, delete, or weaken a test, or special-case its input, to get green. If a test is wrong, say why before changing it.

## At the end

Do not commit. Report each slice's outcome, every failed, skipped, or pending check, and the suggestions you left undone. Then propose the commits, one per slice when their files do not overlap, and ask once with options: commit, commit and push, or not yet. When a `.slices/` file exists, check off each slice as it closes and delete the file when the feature closes.
