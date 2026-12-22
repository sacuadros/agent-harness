# Skill evals

Each case gives Claude Code one fixed task twice: once with the harness skills loaded and once with no skill at all. The score is the share of graders each side passes, and the difference between the two sides is what the skill adds on that task.

`claude plugin eval` runs the suite. It reads `.claude-plugin/plugin.json` at the repository root, which points at `core/skills`, so the cases always test the skills as they are in the working tree.

## Running it

The command needs the `claude` CLI signed in (`claude auth login`, once, in a terminal). A subscription sign-in works, and the runs count against the plan's usage.

```bash
claude plugin eval . --scaffold --allow-tools Bash Write Edit --no-publish -j 6
```

- `--scaffold` lets the four `debug-*` cases create their files with `scaffold.sh`. `--allow-tools` lets them run and edit those files. Every other case removes those tools again with `disallowed_tools`.
- `--no-publish` keeps the report on this machine. It is written to `evals/results/<timestamp>/report.html`, which git ignores.
- `--case 'commit-*'` runs only the cases whose name matches. `--runs 1` runs each side once instead of three times.
- `--keep-temp` keeps each run's transcript. The report shows which graders failed, but not the answer they read; the transcript does.

A full run is 72 agent runs: 12 cases, 3 runs per side. On 2026-12-22 the first ten cases took under 3 minutes at `-j 6` and reported 5.74 USD of usage.

## Reading the result

- **Score with and without.** A case where both sides score the same is a task the model already does without the skill.
- **`fired`.** A case has a grader that checks whether the `Skill` tool loaded the skill the case is about. It does not count toward the score. A case whose prompt should trigger a skill and does not is a problem with the skill's description.
- **Loading too often.** `debug-not-for-features` and `debug-not-for-fix-wording` are the opposite check: a task that is not debugging (new behavior, and a request that says "fix" where nothing fails), with a grader that passes only when `systematic-debugging` stays unloaded. That grader counts toward the score.
- **Indicators.** Graders marked `arm: with-only` check something only the skill asks for, such as its result format. They do not count toward the score either.

The command exits 1 when any case scores under 1.0 with the skills loaded. Read the scores per case; a case under 1.0 is a finding about the skill, not a broken build.

## What it does not measure

- An eval run loads no `CLAUDE.md`, settings, hooks, or personal skills. The suite measures the skills alone, so it cannot compare the `full` and `lean` instructions, and rules that the instructions or the guards enforce (such as no AI attribution in commits) are absent from both sides.
- It runs in Claude Code only. Codex and Copilot load the same skill text but may trigger it differently.
- Three runs per side separate large effects from noise and nothing finer.

## Adding a case

One directory per case with a `case.yaml`: the prompt, the tools, and the graders. Copy the closest existing case.

- Write the prompt as a user would. Do not name the skill.
- Use `regex` and `tool_used` graders only. An `llm` grader failed answers that met its criterion, and a test rejects that type.
- Add a grader only when an answer without the skill could pass it. Mark format checks `arm: with-only`.
- To check that a skill stays out of a task it is not for, give its `Skill` grader `min: 0`, `max: 0`, and `arm: both`.
- Run the new case once with `--runs 1 --keep-temp` and read the transcripts before trusting its graders.
