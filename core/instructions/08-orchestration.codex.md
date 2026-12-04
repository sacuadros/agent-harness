## Native {{agent}} Orchestration

- Work inline by default. A subagent costs a briefing and a wait, so use one only when it clearly pays: a wide read-only search whose results you do not need in full, long or noisy checks, independent units of work on separate files, or the independent review of a Critical change.
- Give each subagent one bounded mission, the files it owns, what to return, and the user's request in their own words. Two writers do not edit the same file.
- Use `implementation-worker` (GPT-6.1 Sol, medium) for bounded implementation, `test-runner` (GPT-6 Luna, high) for long or noisy checks, and `independent-reviewer` (GPT-6.1 Sol, high) for the Critical review. Custom agent files set their own model; if a role is unavailable, use a generic agent with the same model and limits, or say that you could not.
- Subagents do not spawn agents, commit, push, open PRs, merge, publish, deploy, or widen the scope. A blocked subagent returns its evidence and its blocker to you instead of retrying.
- You own scope, decisions, approvals, Git delivery, and the final report. Check a subagent's result against the diff before reporting it as done, and do not change the user's model or permissions as a side effect.
