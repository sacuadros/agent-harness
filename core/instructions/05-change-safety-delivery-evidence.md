## Change Safety & Delivery Evidence

- Verify in proportion to the risk named in {{flow}}:
  - **Standard** (most work): after the last edit, run the focused check that would fail if the change were wrong. For a user-facing flow, also try it in a real browser.
  - **Critical**: when the work is complete and before proposing the commit, run the Critical rungs of the `verification-ladders` skill for each surface the change touches, and run one independent review (`independent-reviewer`).
- Run each check once. Commit, push, or PR reuses the checks already run on that exact change; rerun only what a later edit invalidated.
- Preserve unrelated work in the tree.
- After a Git, worktree, or environment incident, inspect the state before retrying.
- Commits are Conventional Commits planned as work units (`work-unit-commits` skill), without `Co-Authored-By` or other AI attribution in commits or PR descriptions.
- Close with a short report: what changed, how it was checked, and what was not checked, failed, or is still pending. Say whether it is local, committed, or pushed.
