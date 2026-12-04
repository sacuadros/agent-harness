## Native {{agent}} Orchestration

- Work inline by default. A subagent costs a briefing and a wait, so use one only when it clearly pays: a wide read-only search whose results you do not need in full, long or noisy checks, independent units of work on separate files, or the independent review of a Critical change.
- Give each subagent one bounded mission, the files it owns, what to return, and the user's request in their own words. Two writers do not edit the same file.
- Use `implementation-worker` for bounded implementation, `test-runner` for long or noisy checks, and `independent-reviewer` for the Critical review. They run on your selected model unless their files set one. {{agent}} cannot restrict their tools, so their prompts say that the reviewer and the test runner do not edit files. If one is unavailable, work inline and say so.
- Subagents do not spawn agents, commit, push, open PRs, merge, publish, deploy, or widen the scope. A blocked subagent returns its evidence and its blocker to you instead of retrying.
- You own scope, decisions, approvals, Git delivery, and the final report. Check a subagent's result against the diff before reporting it as done, and do not change the user's model or permissions as a side effect.
