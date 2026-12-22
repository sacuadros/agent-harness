# Methodology

This file explains why each rule of the harness exists and how it works. It grows slice by slice.

## How the pieces fit

The harness runs inside the agent apps (the Claude app's Code tab, the Codex app, Copilot in VS Code) as instructions, skills, subagents, and hooks. It does not run the model and needs no API key. This is the path a change takes:

```mermaid
flowchart TD
    R[Request] --> C{Classify before the first write}
    C -- direct --> I[Do it at once]
    C -- large --> B[Plan: slices backlog or OpenSpec proposal<br/>you approve once]
    B --> S[Next slice or task]
    S --> P[pair: the slice's tests, see them fail, then the code]
    I --> V
    P --> V[Focused check; Critical: verification-ladders<br/>and one review, once, at the end]
    V --> G{Evidence gate at Stop:<br/>did a command that can fail run after the last code edit?}
    G -- no --> V
    G -- yes --> X[Report with a Risk line<br/>commits and pushes wait for you]
```

Each section below covers one of these pieces.

## One classifier

### Why

The agent used to decide the process in two places. Slice Flow sized the work (small or large), a separate rule picked the assurance level (Basic, Standard, Critical), and the list of risk items only appeared in the closing Risk line, after the work was done. A risk found at the end raised assurance too late to change how the work was built. A later pass cut the process down again, see [Speed review](#speed-review).

Process should scale with risk: a label change must not pay for the ceremony of a migration, and a migration must not get the checks of a label change. There is no solid evidence that more process always gives better results. The one study that measures process discipline directly, RigorBench ([arXiv 2606.22678](https://arxiv.org/abs/2606.22678)), was written by the authors of the framework it favors, uses one model and an LLM judge, and reports different figures between versions. So the harness adds process only where the risk calls for it.

### How

Step 2 of Slice Flow (`core/instructions/09-slice-flow.md`) is now "Classify before the first write". It decides both things at once, and the risk items are listed there and nowhere else:

| Question | Answer | Effect |
|---|---|---|
| Do the request and the code tell you what done means, and is it one session of work? | direct | done at once with the focused check; a few lines on what done means first when that is not obvious |
| Otherwise (several sessions, separate deliverables, long requirements) | large | a plan the user approves once, in the flow the PC chose (see [Planning flow](#planning-flow)) |
| Does it touch a risk item? (irreversible data or migrations, security, deploy or environment config) | Critical | Critical rungs of `verification-ladders` and one independent review, once, when the work is complete and before the commit is proposed |
| Anything else | Standard | the focused check that would fail if the change were wrong |

Contracts others consume, concurrency, and a missing regression test used to be risk items. They are ordinary work now: they are common, so listing them made most work Critical, and the checks for them still run as part of the Standard check. Basic is gone for the same reason: it differed from Standard by one diff readback. Trivial and medium collapsed into direct, because the line between them cost a decision on every request and the medium ceremony (criteria and test list stated in the reply) is now the single sentence on what done means.

The agent states the class in a plain sentence in the user's language ("large and Critical: migrates data") when the work is large or Critical. The closing Risk line is added only when the change touches a risk item, and names it; an item found along the way raises assurance to Critical before closing. `core/instructions/05-change-safety-delivery-evidence.md` only says what each level requires.

## Planning flow

### Why

Slice Flow plans large work as a backlog shown as a numbered list. A `.slices/<feature>.md` file exists only when the work will not finish in the session, it lives outside git, and it is deleted when the feature closes. There is no copy of it in Engram. Some repositories want the opposite: the plan and the specifications committed next to the code. OpenSpec does that, and it brings its own skills and CLI. Loading both flows in every session would spend instruction budget on a flow the PC does not use (see [Instruction size](#instruction-size)), so each PC picks one and its agents get only that one.

### How

`flow` in `~/.agent-harness/config.toml` is `slices` (the default) or `openspec`. `render` fills two placeholders: `{{flow}}` with the flow's name and `{{planning}}`, step 3 of `core/instructions/09-slice-flow.md`, with `core/flows/<flow>.md`. Everything else in that file is shared: authorization, the classifier, pacing, commits, the `Risk:` line, and the close.

```mermaid
flowchart TD
    A[install] --> B{flow in config.toml}
    B -- "slices (default)" --> S[Step 3 from core/flows/slices.md<br/>skills: backlog, pair]
    B -- openspec --> O[Step 3 from core/flows/openspec.md<br/>skills: pair]
    B -- anything else --> X[Stop: name the valid values]
    O --> D[doctor: is the openspec CLI on PATH?]
```

Large work in the OpenSpec flow:

```mermaid
flowchart LR
    I{openspec/ folder, openspec-* skills<br/>and CLI present?} -- no --> U[Stop: show the user<br/>openspec init or update]
    I -- yes --> P[openspec-propose<br/>or resume an active change]
    P --> V1[openspec validate name --strict]
    V1 --> C[You approve the proposal]
    C --> A[openspec-apply-change<br/>each task built with pair]
    A --> V2[Suite and validate again]
    V2 --> R[openspec-archive-change]
    R --> M[Commit proposal waits for you]
```

- The harness ships no OpenSpec skill. `openspec init` writes them into each repository at the version of the installed CLI, so a copy in the harness would go stale.
- `openspec validate <name> --strict` is the deterministic check: it exits 1 on a malformed proposal or delta. It also satisfies the evidence gate, which counts `openspec/config.yaml` and a change's `.openspec.yaml` as code.
- The agent never runs `openspec init` or `openspec update`. Claude Code's sandbox denies writes to a repository's `.claude/skills`, and in a repository set up before OpenSpec 1.0, `init` without an interactive terminal removes its old marker blocks from `CLAUDE.md` and `AGENTS.md` without asking.
- OpenSpec's skills ask questions at several points, and the archive skill hands the spec merge to a subagent. The flow says the harness wins on pace, questions, approvals, delegation, and commits.
- Archiving happens in the same delivery, before the commit proposal. OpenSpec's documentation prefers archiving after the pull request merges, but the harness does not watch merges, and a change left active would have to be remembered in a later session.
- Resuming needs no Engram mirror, as in the slices flow: `openspec list --json` shows the active changes and their task counts.
- A task group in `tasks.md` counts as a slice, so "con pausas" and the one-commit-per-slice rule keep their meaning.
- With `openspec`, `install` stops installing `backlog` and moves the installed copy to the backup folder. `pair` stays, because each OpenSpec task is built with it. The `story` skill no longer exists; `install` sets aside an installed copy the same way, through the record of files that were installed and are not any more.

### Limits

- The choice is per PC, not per repository. On a PC set to `openspec`, large work in a repository without `openspec/` stops and asks for `openspec init`.
- Checked with OpenSpec 1.6.0 and Claude Code on one Mac. Not checked: whether the Codex app loads skills from a repository's `.codex/skills` (newer OpenSpec documentation names `.agents/skills`), whether Copilot in VS Code lists the skills twice when a repository has both `.claude/skills` and `.github/skills`, and whether the terminal Codex and Copilot open has a CLI installed through nvm on its PATH.
- Tests cover the rendered text, the installed skills, and the `doctor` finding. No test runs OpenSpec.
- Spec Kit was considered as a third flow and left out: each flow needs its own instructions and tests, kept current with its tool.

## Verification ladders

### Why

"Run the applicable critical checks" did not say which checks. Unit tests alone give false confidence on full-stack work: in MACBench, application logic that spans turns was the largest group of unresolved errors, 33–50% of them, and repair from runtime feedback helped on average while too many repair attempts made the final result worse ([ACL Anthology](https://aclanthology.org/2026.emnlp-main.2172/)).

### How

The `verification-ladders` skill (`core/skills/verification-ladders/SKILL.md`) turns a diff into a list of checks:

```mermaid
flowchart LR
    D[Diff] --> S[Name the surfaces:<br/>backend, frontend, database, infra]
    S --> L[For each surface, climb to the<br/>rung of the assurance level]
    L --> X{Two or more surfaces?}
    X -- yes --> E[One pass through the real flow:<br/>clean state, run, persisted, restart, check again]
    X -- no --> Rp
    E --> Rp[Report per surface: rung, command, result,<br/>skipped rungs with the reason]
```

- Each level includes the rungs below it. The skill's table lists the rungs per surface.
- It uses the repository's own commands. A rung the repository has no tooling for is skipped and reported; the agent asks before adding a tool.
- Any migration, and any infra change that reaches production, is Critical.
- The Critical rungs run once, when the work is complete and before the commit is proposed, not after every slice. Following Fowler's distinction ([Harness engineering for coding agent users](https://martinfowler.com/articles/harness-engineering.html)), cheap checks run on every change and expensive ones run later. Mutation testing runs with those Critical rungs, on the changed modules only, when the repository already has the tool.
- After the same failure twice, the agent stops repairing and looks for the root cause.

## Skills that left

The harness no longer installs `performance-marketing-senior`, `seo-copy-senior`, `brand-graphic-design`, `chained-pr`, and `cognitive-doc-design`. `install` moves the installed copies to the backup folder.

- The first three are not part of building software, and every installed skill adds its description to the context of every session. `seo-copy-senior` was in use, so it was tested before staying out: the same SEO task, with and without the skill, on two models. Without it, neither model invented traffic figures, search volumes or a testimonial, which were the things the skill forbade. What the skill added was a delivery format and a habit of checking the primary source.
- `chained-pr` had no use in any of the three agents and no instruction called it. `work-unit-commits` still explains when a change should be split into chained pull requests.
- `cognitive-doc-design` had no instruction calling it either, and its description was already hidden in Claude Code (`name-only` in `skillOverrides`), so in Codex and Copilot it only cost context.

## Skills that call each other

### Why

Counting real sessions showed three skills that almost never loaded in Claude Code: `systematic-debugging` (0 uses), `software-architecture` (0) and `secure-development` (1). Nothing in the instructions or in another skill sent the agent to them, so they depended on the agent remembering. Codex did load them, which shows they are useful when reached.

### How

The skill that is already loaded at the moment of need names the one that owns the problem. This costs nothing in the always-loaded instructions.

```mermaid
flowchart LR
    P[pair: the same failure twice] --> D[systematic-debugging:<br/>find the root cause before a third attempt]
    V[verification-ladders: the risk item is security] --> S[secure-development:<br/>the controls to verify]
    T[pair: the slice changes a boundary,<br/>a contract or a data flow] --> A[software-architecture]
    W[work-unit-commits: the user asks for the PR] --> R[pr-description:<br/>each change stated exactly, with before/after evidence]
```

A test checks that each caller still names its target and that the target exists.

The handoff is not the only way in for `systematic-debugging`. The skill also loads from its own description at the first report of a failure, before any fix. Its earlier description said only when to use it, and in the eval suite the skill loaded in 0 of 6 runs. With a description that states what the skill does, it loaded in 9 of 9 runs where a failure was reported and in 0 of 6 where nothing failed (`evals/`, 2026-12-22, Claude Code only). The `pair` handoff stays as the backstop for a fix that did not work.

## Evidence gate

### Why

What an agent says about its own work is not evidence. In SWE-CoWork, 31% of the requirements one model reported as completed failed their tests ([arXiv 2611.20218](https://arxiv.org/abs/2611.20218)). In MACBench the best agent passed 70.6% of checklist items but completed only 10.7% of instances strictly ([ACL Anthology](https://aclanthology.org/2026.emnlp-main.2172/)). A turn that edits code and stops without running anything is a claim with nothing behind it.

The gate asks for one thing: after the last code edit, run something that can fail.

### How

The Stop hook (`core/hooks/enforce_memory_graph.py evidence`, the only mode the file has now; any other mode is ignored so an older config that still calls one does nothing) runs when the agent tries to end a turn in Claude Code, Codex or Copilot. It reads the transcript of the current turn and decides once.

```mermaid
flowchart TD
    A[Turn stops] --> B{stop_hook_active?}
    B -- yes --> Z[Let it stop]
    B -- no --> C{Code file edited this turn?}
    C -- no --> Z
    C -- yes --> D{Command that can fail, or subagent,<br/>after the last code edit?}
    D -- yes --> Z
    D -- no --> E[Block once: run the focused check<br/>or say in one line why none applies]
    E --> F[Agent answers, turn stops again]
    F --> B
```

The block message says how many code files the turn edited and that no command that can fail ran after the last edit. It asks for the focused check (test, build, or the command that shows the change works) or one line explaining why none applies. On the second stop `stop_hook_active` is set, so the gate never blocks twice. If the transcript cannot be read, the hook lets the turn stop.

What counts as code: any edited file except `.md`, `.mdx`, `.txt`, `.rst`, and anything under `.slices/`. Claude Code edits come from the `Edit`, `Write`, `MultiEdit` and `NotebookEdit` tools; Codex edits come from file-change items; Copilot edits come from `apply_patch`, `create_file`, `replace_string_in_file` and `multi_replace_string_in_file`. A Copilot edit whose file path cannot be read counts as code.

What counts as verification: a shell command (`Bash`, `PowerShell`, or `run_in_terminal` in Copilot) with at least one part that is not read-only, or a subagent call (`Agent` in Claude Code, subagent activity items in Codex, `runSubagent` and `execution_subagent` in Copilot) after the last code edit. A command before the last edit does not count, since the edit may have broken what it checked. Read-only commands do not count either, because they pass whether or not the change works: `ls`, `cat`, `grep`, `git status`, `git diff` and the rest of the `READ_ONLY` list in the hook. `git status && pytest` counts, because one part can fail.

### Known limits

- It does not check that the command is a test. `ls` after an edit no longer satisfies the gate, but `python3 -c pass` does. The read-only list is a list of names, so a repo whose real check is on it answers with the one-line reason.
- Edits made through a shell command, and MCP tools that run commands, are not seen.
- Copilot is covered through its `Stop` hook, called with `--copilot`. This was checked against the VS Code Copilot extension installed on one Mac: it accepts the `Stop` event name, reads hooks from `~/.copilot/hooks`, sends `transcript_path` and `stop_hook_active`, and reads the decision only inside `hookSpecificOutput`. The transcript reader was checked against real Copilot transcripts. The hook has not yet been seen firing in a live VS Code chat, where agent hooks are in preview.

### Risk by path

The closing `Risk:` line is the agent's own call, and it is asked for only when the change touches a risk item (a closing `Risk: none` is no longer requested), and the same hook checks it against one fact it can see: the paths the turn edited. The idea comes from [rsc-harness](https://github.com/ericrisco/rsc-harness), where the change sets the review tier and the author does not.

`RISK_PATHS` in the hook maps path patterns to classes within the three risk items Slice Flow names (irreversible data or migrations, security, deploy or environment config): secrets (`.env`, `secrets/`, `*.pem`), authentication (`auth/`, `login.*`, `session_*`), payments (`billing/`, `payments/`, `stripe.*`), migrations (`migrations/`, `db/migrate/`, `alembic/versions/`), and deploy or environment config (`.github/workflows/`, `.circleci/`, `Dockerfile`, `*.tf`). When a turn edited a code file on one of them and the final message has no `Risk:` line or says `Risk: none`, the gate blocks once and names the classes it saw. Any other value passes. When the evidence check fails too, one block carries both reasons.

Paths are matched below the repository root of each edited file, so a checkout named `payments-api` does not flag every file in it. An empty `Risk:` line counts as `none`. A test checks that each class in the table appears in the Slice Flow risk sentence, so the table stays a subset of that list and never becomes a second one. The hook's own behavior is unchanged by the speed review.

Limits:

- It reads names, not content: password hashing in `src/app.py` goes unseen. Anything that is not a path, such as a destructive change in an ordinary file, cannot be seen at all.
- It cannot tell whether the named item is the right one, only that the line is not `none`.
- It needs the final message. Claude Code and Codex send `last_assistant_message` in the Stop payload. VS Code's Copilot does not, so there the hook reads the last `assistant.message` of the turn from the transcript, and only when it has text and requests no tools; in the Copilot transcripts on one Mac that is how a finished turn ends. Whether that message is already written when the hook fires has not been seen in a live chat. When it is missing the check is skipped.

### Why it replaced the scope check

The scope check blocked turns that edited 5 files or 150 lines, sized from Edit and Write input it could only partly see. The evidence gate asks for what the rule above requires. Keeping both would stack two Stop prompts on the same turn, so the scope check was removed.

## CodeGraph is a recommendation

### Why

The harness used to deny Grep, Glob and search commands until CodeGraph had been queried in an indexed repository, in all three agents. In Copilot this needed three hooks per tool call (PreToolUse, PostToolUse and SessionEnd) to track whether CodeGraph had run, because Copilot's PreToolUse payload has no transcript path. Each denied search costs a retry, and the order is something a model can follow from one sentence. The OpenAI GPT-5 guide reports the same failure from the other side: a prompt that said to be thorough when gathering information made the model overuse search tools. A hard order about a tool is the kind of rule that over-triggers.

### How

The instructions (`core/instructions/02-codegraph-guidance.md`) recommend CodeGraph for structural questions and say how to initialize it. No hook enforces it. The PreToolUse hook was removed for Claude Code, Codex and Copilot, together with Copilot's PostToolUse and SessionEnd hooks. What stays: the guard that refuses CodeGraph lifecycle commands (`uninit`, `install`, `uninstall`, `upgrade`) in `harness_guards.py`, and the evidence Stop hook.

### Why the memory stop hook was removed

A Stop hook used to block a turn that edited a file or made 8 or more tool calls without an Engram write. Over 14 days of Claude Code transcripts (1,586 turns) it blocked 126 times, in 71 of 352 turns with edits, and memory calls appeared in 83% of turns with one to three edits. Saving is now an instruction: once, when non-trivial work closes.

### Limits

- Nothing checks that CodeGraph is used. Whether agents use it less now is not measured.
- `bin/harness stats` rows named `denied CodeGraph primero` only appear in weeks before the removal.
- `doctor` reports Copilot hook execution as unverified. Verify it by selecting Copilot in VS Code, running a disposable session that uses a harmless tool, and checking the [Agent Debug Logs](https://code.visualstudio.com/docs/agents/agent-troubleshooting/chat-debug-view#_logs-view). Hook configuration and synthetic payload tests do not prove live execution.
- CodeGraph indexes recognized source extensions, not every file in the repo. It excludes the extensionless `bin/harness`; use a targeted `rg` search and `view` range for that executable instead of assuming it appears in the graph.

## Context7 when unsure

### Why

Agents write library and API calls from memory, and memory can be out of date. Context7 serves current documentation for a library, so the call matches the version in use. In the sessions measured on one Mac, the three agents already called Context7 without being told to (54 calls in Claude Code, 182 in Copilot, 380 in Codex); the rule keeps that habit.

### How

One rule in Quality Guardrails, loaded in every session: when unsure that an API is current for the version in use, read its documentation with Context7, and when Context7 is unavailable, use the official documentation and say so. It used to say to read it before all library code, which sent the agent to Context7 for calls it already knew.

Each agent gets the server from a different place:

| Agent | Where Context7 comes from | What the harness does |
| --- | --- | --- |
| Claude Code | claude.ai connector | Nothing: no local file shows it |
| Codex | `mcp_servers` in `~/.codex/config.toml` | `doctor` reports it when missing |
| Copilot | `~/.copilot/mcp-config.json` or VS Code's user `mcp.json` | `install` adds it to the first file when neither has it; `doctor` reports it when neither has it |

One check decides "has Context7": an entry whose name contains `context7`, or whose `url` is on `context7.com`. `install` and `doctor` share it, so an existing `io.github.upstash/context7` entry is never duplicated. The entry `install` writes is `{"type": "http", "url": "https://mcp.context7.com/mcp", "tools": ["*"]}`.

```mermaid
flowchart TD
    A[install, Copilot selected] --> B{Any Context7 entry in mcp-config.json?}
    B -- yes --> C[Leave the file as it is]
    B -- no --> D[Add the context7 entry]
    E[doctor] --> F{Codex selected and no Context7 in config.toml?}
    F -- yes --> G[Report it]
    E --> H{Copilot selected and no Context7 in either file?}
    H -- yes --> G
```

### Limits

- No hook. Nothing can tell deterministically that an agent is about to use a library, so the rule is instructions only.
- Claude Code is not verified: `doctor` stays silent for it, because a warning would be false on every run for people who have the connector.
- No API key is written. Context7 works without one, and the harness never writes a secret into an MCP file.

## Engram cloud is optional

### Why

Engram is required by the rules, and CodeGraph is recommended: the memory rule applies on every PC. The cloud sync is a different thing. It needs a server and a token, and only some PCs have them. The auto-enroll hook (`engram_auto_enroll.py`) does one job: it enrolls projects for that sync. On a PC with no server it runs on every Stop and SessionStart and does nothing useful, so it is not installed there.

### How

One switch, `engram_cloud_server` in `~/.agent-harness/config.toml`, controls all of the sync. With it set, `install` writes the `ENGRAM_CLOUD_SERVER` and `ENGRAM_CLOUD_AUTOSYNC` variables and installs the auto-enroll script and its hook entries for Claude Code and Codex. Without it, `install` writes none of those, and removes any that an earlier install left, the same way it clears any file the repo stopped shipping. The standalone `--agent codex` mode follows the same rule. The memory rules, the evidence hook, and the Engram MCP registration do not depend on the switch.

```mermaid
flowchart TD
    A[install] --> B{engram_cloud_server set?}
    B -- yes --> C[Write the cloud variables]
    C --> D[Install engram_auto_enroll.py and its hook entries]
    B -- no --> E[Remove the cloud variables]
    E --> F[Remove the auto-enroll entries and script]
    D --> G[Engram MCP, memory rules and enforcement hooks]
    F --> G
```

## Instruction size

### Why

Every agent loads the instructions in `core/instructions/` in every session, so each sentence there is paid for in every turn. Evidence and vendor guidance point the same way:

- Following many instructions at once gets harder as their number grows. In IFScale the best models reach only 68% accuracy at 500 simultaneous instructions ([arXiv 2507.11538](https://arxiv.org/abs/2507.11538)). That is a synthetic task on 2025 models, so it shows a trend, not a threshold.
- Claude Code's documentation asks to "target under 200 lines per CLAUDE.md file" because longer files "reduce adherence" ([memory](https://code.claude.com/docs/en/memory)), and says "If something has to happen every time, make it a hook" ([best practices](https://code.claude.com/docs/en/best-practices)).
- Agents change code that needs no change: in FixedBench they propose unwanted changes in 35 to 65% of tasks where nothing had to change ([arXiv 2605.07769](https://arxiv.org/abs/2605.07769)). In another benchmark, removing an explicit consent declaration raised out-of-scope actions from 0.0% to 17.1% ([arXiv 2605.18583](https://arxiv.org/abs/2605.18583)).

No controlled study comparing hooks with written rules was found, so the split below follows the vendors' guidance, not a measurement.

### How

The instructions state each obligation once, in the section where it belongs, and spend one clause on what a hook already enforces:

| Before | After |
|---|---|
| Commit and push approval stated five times | Once, in Slice Flow's pace step |
| Commit format, worktree placement and forbidden CodeGraph commands explained at length | One clause each; the guard's own message carries the rest |
| "Before saying done, call `mem_session_summary`" | Removed: the Engram server says ordinary completion does not need it |
| Save memory "after any decision, bugfix, discovery" | Save once when non-trivial work closes: verified durable conclusions, grouped by topic |
| Backlog file layout and the test-by-test mechanics inside Slice Flow | Left to the `backlog` and `pair` skills, which load when needed |
| (nothing) | "No change is a valid outcome": when the code already does what was asked, say so and change nothing |

Rendered size per agent went from about 22,800 characters (3,300 words, 199 lines) to about 19,900 (2,900 words, 167 lines). A later pass removed the worktree placement rule, which the guard enforces with a message that names the right folder, and brought the largest render to about 20,300. The speed review then rewrote the instructions in plain conditional language, and `python3 bin/harness render <agent> | wc -c` printed about 11,750 in the slices flow. A later trim took out only what has an owner that is in effect whenever the rule applies: the CodeGraph lifecycle commands (the guard denies `uninit`, `install`, `uninstall` and `upgrade`, and asks before `codegraph index`) and the planning detail of large work (the `backlog` and `pair` skills, which that step loads). The pause words, the `AGENTS.md` documentation map and the OpenSpec-history line stayed, because their skills are not loaded in every case where they apply. The command now prints 11,385 for Claude Code, 11,381 for Codex and 11,346 for Copilot in the slices flow, and up to 11,817 in the OpenSpec flow. The rule that commit and PR text is formal and states exactly what changed added 82 characters, so the largest render is now 11,967. A test keeps each agent's instructions under 12,000 characters so they do not grow back unnoticed.

Rules a hook enforces on frequent actions keep their one clause: the commit format. Without it the agent learns the rule from a denied call in every session, which costs more than the sentence.

Architecture, security, dependency, documentation and anti-slop guidance stay as skills that load on demand, which is what the vendors recommend for specialized guidance.

### Limits

- The first trim was 13%. The speed review cut about 43% more by dropping rules and the wording that stressed them, not only by rephrasing.
- No test can show that the agent follows the shorter text better, and with several models in Copilot it is unverified for each one. The signal available without running agents headless is how often the hooks block or deny in real sessions, counted before and after; `bin/harness stats` counts it.

## Lean instructions

### Why

Freehand ([microsoft/FreeHand](https://github.com/microsoft/FreeHand), arXiv 2612.02442) gives the model a prompt of about 200 words that describes the runtime and prescribes nothing. Its authors report that frontier models score higher and cost less that way than in their first-party harnesses, and that the order reverses with smaller models. Those results are the authors' own, on autonomous benchmark tasks, and the gain comes from the whole runtime, not from the prompt alone. They are still a reason to test whether the full instructions help or get in the way with the models used here.

### How

`instructions = "lean"` in `~/.agent-harness/config.toml` makes `install` write `core/lean.md` instead of the sections in `core/instructions`: about 2,200 characters against about 11,400. The lean text states facts instead of a method: how the user wants to be answered, what waits for the user, the remote boundary, what the hooks deny and block, the `Risk:` line, and which tools exist. It keeps every rule that no hook enforces and whose loss would cost more than a slower turn: commits and pushes wait, the remote boundary, read-only requests, and not bypassing a guard. It drops the classification step, the test-first order, the subagent rules, the pause words, and the documentation rules. Guards, hooks, and skills are installed the same way in both variants.

### Limits

- Nothing here shows that lean is better. It exists to be compared with the probes in [`probes.md`](probes.md), per agent and per model.
- With a smaller model the full variant is the safer choice: that is where Freehand's own results favor the more prescriptive harness.
- The variant is per PC, not per model. A PC where Copilot switches between strong and weak models gets one variant for all of them.

## Measuring the harness

### Why

A rule that never fires and a rule that fires on every turn both need a second look, and a test suite shows neither. The work here happens inside the apps, on subscriptions, so a headless agent run cannot be the measuring tool. The record of real sessions is already on disk.

### How

`bin/harness stats` reads the sessions each agent keeps on disk and prints one section per agent, with one column per week. For Claude Code it reads the transcripts under `~/.claude/projects`:

- `turns`: prompts the user typed, slash commands and `!` commands included. Task notifications, reminders, and interruptions the app writes as user entries are not counted and do not end a turn.
- `code turns`: turns that edited a code file, by the evidence gate's own definition of code, and under it how many closed with a `Risk:` line in their last message.
- `denied <rule>`: tool calls a PreToolUse hook denied.
- `stopped <rule>`: turns a Stop hook blocked.
- `skill <name>`: skills the model loaded with its Skill tool. A skill the user called with a slash command is not counted.

For Copilot it reads `~/.copilot/session-state/<session>/events.jsonl`:

- `model <name> turns`, `median s per turn`, `median tools per turn`: a turn runs from a user message to the last reply before the next one, so it includes the time the user took to approve something. Its model is the one that wrote most of its messages.
- `denied <rule>` and `stopped <rule>`: a tool call Copilot marked as denied by the hook, and an `agentStop` hook that answered `block`.
- `skill <name>`: calls to Copilot's `skill` tool.
- `hook <type> calls`, `median ms`, `max ms`: the time between Copilot's own `hook.start` and `hook.end` events. One pair covers every command behind that hook type, the harness guards and any other tool's hooks together. A hook type that never took 5 ms has no command behind it and is left out.

For Codex it reads the rollouts under `~/.codex/sessions`:

- `model <name>` rows as in Copilot, with the duration Codex records when a task completes. Interrupted turns and subagent rollouts are not counted.
- `denied <rule>`: a tool output that opens with `Command blocked by PreToolUse hook:`. `stopped <rule>`: the prompt a Stop hook injected.
- `skill <name>`: commands that read a `skills/<name>/SKILL.md` file, which is how Codex loads a skill. Reading that file for another reason counts too.

A turn whose prompt opens with `probe:<name>` is also listed in a `Probes` section, one line per run, with its agent, model, seconds, tool calls, denials, Stop blocks, and skills. [`probes.md`](probes.md) has four fixed prompts to paste by hand, so the same task can be compared before and after a change to the harness, or between agents and models.

In all three agents, `commit <model> turns` counts the turns whose prompt only asks to commit or push: a prompt of 80 characters or less that opens with the request, in Spanish or English. `commit <model> reran a check` counts how many of them ran a test, a build, or a linter again without editing a code file first. The harness asks for zero: checks run before the commit is proposed. On the Mac where this was written, 17 of 104 such Claude Code turns reran a check between September and December 2026, 14 of them while the instructions still said to revalidate before a commit.

`stats` says how long a Copilot hook type took, not where the time went. `bin/harness doctor --hook-cost` answers that on the PC where it runs. It starts each link of one hook five times and prints the median:

- the shell alone: `bash`, or on Windows PowerShell without and with the user's profile;
- the interpreter the installed hook uses (the `python` key of `~/.agent-harness/config.toml`, else the `py -3` launcher on Windows), next to Python started directly;
- the guard alone, with a `git status` payload;
- the installed hook through the shell, the way Copilot runs it.

When the interpreter the hook uses is 50 ms or more slower than Python started directly, it prints the `python` line to set. Then it lists every command registered to run before a tool call, with its file and matcher: the user's hook files, the `hooks` key of `~/.copilot/settings.json`, each installed plugin's `hooks.json`, and the machine policy folder. Each command is a process start of its own, so three commands cost about three times one. The command changes nothing and runs no hook other than the harness guard.

Rules are grouped by the label their reason text opens with: `CodeGraph primero`, `Evidencia`, `Riesgo`, and `Regla global:` plus its first clause. No list of rules is hardcoded, so a hook removed in an earlier commit still shows in the weeks before its removal. The `denied CodeGraph primero` rows only appear in weeks before that hook was removed. On the Mac where this was written, the memory Stop hook blocked about ten turns a week until the commit that removed it.

### Limits

- The transcript format is undocumented. The command reads it as Claude Code 2.1.x writes it: a denial is an errored tool result that starts with `PreToolUse:<tool> hook error:`, and a Stop block is a user entry that starts with `Stop hook feedback:`.
- An `ask` that the user approved leaves no hook trace, so the report shows what the guards stopped and not what they asked about.
- The Copilot and Codex session formats are undocumented too. They were read as Copilot 1.0.x and the Codex rollouts of November 2026 write them, on a Mac. On Windows the Copilot folder is expected under `%USERPROFILE%\.copilot`; that has not been checked.
- Codex does not record how long a hook took, and Claude Code's turn time is not reported outside probes.
- `doctor --hook-cost` has only run on a Mac, where a hook costs about 40 ms. It does not read a repository's own hooks (`.github/hooks`, `.github/copilot/settings.json`, `.claude/settings.json`), and it does not know whether Copilot loads the PowerShell profile when it runs a hook, so it shows both timings.
- The `commit` rows recognize a check by name (pytest, unittest, jest, vitest, `npm test`, `cargo test`, and the like). A project whose check has another name is not counted, and neither is a request to commit written in a longer sentence.
- A probe is one run by hand. Models vary between runs, so one line is an anecdote; run a probe three times on each side when a difference matters.
- A count says how often a rule fired, not whether it was right to fire.
- A code turn without a `Risk:` line is not always a miss: the line closes a code change, and a change can span several turns. Edits made by subagents sit in their own transcripts and are not counted.

## Speed review

### Why

The harness made development slow, most of all on Windows with Copilot and several models, because it added protocol and checks the work did not need. The aim is that the agent multiplies the user's work while keeping good practice on the front and back end and not building what was not asked for. Four sources pointed the same way:

- "Evaluating AGENTS.md" ([arXiv 2602.11988](https://arxiv.org/abs/2602.11988)) found that context files do not generally improve task success and raise inference cost by over 20% on average. The instructions are well followed, which leads to more exploration, testing and reasoning. The authors recommend that human-written files include only what the agent needs beyond the README.
- Anthropic's [prompting best practices](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices) say to replace emphatic wording such as "CRITICAL: You MUST use this tool when..." with normal wording such as "Use this tool when...", because newer models overtrigger on it.
- OpenAI's [GPT-5 prompting guide](https://developers.openai.com/cookbook/examples/gpt-5/gpt-5_prompting_guide) says contradictory or vague instructions cost reasoning tokens spent reconciling them, and reports that Cursor found "Be THOROUGH when gathering information" made the model overuse search tools.
- Martin Fowler's [Harness engineering for coding agent users](https://martinfowler.com/articles/harness-engineering.html) says computational sensors (tests, linters, type checks) are cheap enough to run on every change, and expensive ones such as mutation testing belong after integration in the pipeline.

### How

Eight cuts, each approved:

1. Critical applies only to irreversible data or migrations, security, and deploy or environment config. There are two assurance levels, Standard and Critical. Critical checks and one independent review run once, when the work is complete.
2. `pair` writes a slice's tests together, runs them once to see them fail, then writes the code. One test at a time remains for a reproducible bug or when the user says "pair". The `git add` staging step is gone.
3. Two sizes, direct and large. The `story` skill was deleted, and each slice gets its details when `pair` builds it. The `.slices/` file exists only for work that will not finish in the session, with no Engram copy.
4. CodeGraph is a recommendation and its search-denying hooks were removed. `enforce_memory_graph.py` has only the `evidence` mode. Context7 is read when the agent is unsure the API is current.
5. The closing report is short: what changed, how it was checked, what was not checked or is pending, and whether it is local, committed or pushed. The `Risk:` line appears only when a risk item is touched.
6. Quality Guardrails has six bullets, and orchestration has five per agent: inline by default, a subagent only when it clearly pays, with no numeric thresholds.
7. Copilot runs one hook before a tool call and none after. `harness_guards.py bash --copilot` checks the command and also backs up an edited global config file. On Windows each hook is a `powershell` string that starts `py -3`, so the old setup started four shells per tool call. A `matcher` on that hook (a regex against the tool name, per GitHub's [hooks reference](https://docs.github.com/en/copilot/reference/hooks-reference)) skips reads, searches, web fetches, questions, the todo list, and subagent launches, where the guard has nothing to check. It names the tools to skip, not the tools to guard, so a tool the list does not know still reaches the guard.
8. The instructions were rewritten in plain conditional language for several models, down to about 11,800 characters per agent (see [Instruction size](#instruction-size)).

### Limits

- Nothing was measured on Windows. The Windows cost of the old Copilot hooks was inferred from the config, not timed.
- Whether each model follows the shorter text better is unverified.
- The sources are general studies and vendor guidance, not measurements of this harness.

## Considered and not done

| Idea | Decision | Reason |
|---|---|---|
| A runtime of our own that runs the model | Dropped | It needs API keys or the vendors' command-line tools; the work here happens inside the apps, on subscriptions. Two versions were built and discarded before any commit. |
| A/B evals of a skill | Not now | [rsc-harness](https://github.com/ericrisco/rsc-harness) runs them inside a Claude Code session with a workflow, so headless mode is no longer the blocker there; it still is for Codex and Copilot. Each run spends about four agents per skill and scenario, and its rubric has to come from the expected outcome and not from the skill text, or the result is circular. Deferred until `harness stats` shows which skill is worth measuring. |
| Removing the standalone `--agent codex` mode | Dropped | It is about 65 lines and does things the normal mode does not: it registers the Engram and CodeGraph MCP servers, keeps self-contained hooks under `~/.codex/hooks`, and runs the runtime checks. |
| Removing `core/retired.txt` | Later | Every PC has to run `install` once first, or its old copies are never cleaned. |
