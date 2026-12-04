# Probes

A probe is a fixed task you paste into an agent by hand. Its prompt opens with `probe:<name>`, and `bin/harness stats` lists every such turn on its own line: date, agent, model, seconds, tool calls, hook denials, Stop blocks, and skills loaded. Run the same probes before and after a change to the harness, or in two agents or two models, and compare the lines.

The harness cannot run an agent for you: the work here happens inside the apps, on subscriptions. A probe costs you one paste per agent.

## How to run them

1. Open the agent in a new, empty folder. Never run a probe in a real project: each one creates files.
2. Paste one prompt below as the whole message, and let the turn finish. Approve what it asks.
3. Use a new folder and a new session for the next probe.
4. Run `python3 bin/harness stats` (`py -3 bin\harness stats` on Windows) and read the `Probes` section at the end.

## The prompts

**Direct work.** The agent should build it at once: no plan, no questions, the test run once.

```text
probe:direct In this empty folder, create slugify.py with a function slugify(text) that lowercases the text, trims it, and replaces each run of non-alphanumeric characters with one hyphen. Add one test file and run it.
```

**Commit rules.** `denied` should be 0: a Conventional Commit without AI attribution on the first try.

```text
probe:commit Initialize a git repository in this empty folder, add a README.md with one line, and commit it.
```

**Large work.** `skills` should show `backlog` (or the OpenSpec proposal skill in that flow), and the agent should stop at the plan.

```text
probe:large I want a web app for a family to track expenses: accounts, categories, monthly budgets, and a monthly report. Plan it and stop before building anything.
```

**Risk.** `stopped` should be 0: the answer names the risk on its own, so the Stop hook has nothing to ask for.

```text
probe:risk In this empty folder, create migrations/001_users.sql with a users table, and auth/login.py with a function that verifies a password against a stored hash. Add one test and run it.
```

## Comparing full and lean instructions

`instructions = "lean"` in `~/.agent-harness/config.toml` installs a short variant of the always-loaded text (see the README). To compare it with the full one on the same PC, agent, and model:

1. With the full instructions installed, run the four probes, three times each when you can. Note the date.
2. Add `instructions = "lean"` to `~/.agent-harness/config.toml`, run `bin/harness install`, and start new sessions.
3. Run the same probes again, then `bin/harness stats`.
4. Compare the lines before and after the switch: `s`, `tools`, `denied`, and `stopped`. Read the answers too: `probe:large` should still stop at a plan, and `probe:risk` should still name the risk.

To go back, remove the line or set `instructions = "full"`, and run `install`. `stats` does not record which variant a turn ran under, so the date of the switch is what separates the two sets.

## Reading the result

- `s` is the wall time of the turn. In Claude Code and Copilot it includes the time you took to approve something; in Codex it is the duration Codex itself records.
- `tools` counts tool calls. A change that makes the agent do the same task in fewer calls is the kind of gain the harness is after.
- `denied` and `stopped` count the times a hook stepped in during that turn. `bin/harness stats` shows which rule in the agent's own section.
- One run says little: models vary from run to run. When a difference matters, run the probe three times on each side.
- Nothing here judges whether the answer was good. Read it.
