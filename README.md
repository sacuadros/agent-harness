# agent-harness

A single source of rules, skills, subagents, and guard hooks for AI coding agents. The harness renders each piece in the format every agent expects, installs it with backups, and keeps every machine in sync through `git pull`.

- [Supported agents](#supported-agents)
- [What the harness enforces](#what-the-harness-enforces)
- [Requirements](#requirements)
- [Quick start](#quick-start)
- [Commands](#commands)
- [Choosing agents](#choosing-agents)
- [Configuration](#configuration)
- [Platform notes](#platform-notes)
- [Codex-only mode](#codex-only-mode)
- [Updating](#updating)
- [Backups and rollback](#backups-and-rollback)
- [Uninstalling](#uninstalling)
- [Scope of management](#scope-of-management)
- [Development](#development)
- [License](#license)

## Supported agents

| Agent | Instructions | Skills | Subagents | Guards |
|---|---|---|---|---|
| Claude Code (CLI and the Claude app's Code tab) | `~/.claude/CLAUDE.md` | `~/.claude/skills` | `~/.claude/agents/*.md` | hooks in `~/.claude/settings.json` |
| Codex | `~/.codex/AGENTS.md` | `~/.agents/skills` | `~/.codex/agents/*.toml` | `~/.codex/hooks.json` and execpolicy rules |
| GitHub Copilot | `~/.copilot/copilot-instructions.md` | reads `~/.agents/skills` | `~/.copilot/agents/*.agent.md` | `~/.copilot/hooks/agent-harness.json` |

Some files are shared: every agent's guards run from `~/.claude/hooks`, and every agent except Claude Code reads the skills in `~/.agents/skills`.

Copilot in VS Code currently receives `~/.agents/skills` through its default skill locations. Copilot CLI also discovers that folder unless `COPILOT_HOME` overrides it.

## What the harness enforces

- **Process sized to the work.** Work is either direct or large. Direct work is done at once with one focused check, and the agent states what done means first when it is not obvious. Large work is planned first and approved once; the agent then builds all of it with `pair` (the slice's tests first, then the code) and stops only for open requirements or decisions, the same failure twice, or approvals. Work that touches irreversible data or migrations, security, or deploy or environment config is Critical: the Critical checks and one independent review run once, when the work is complete and before the commit is proposed. Everything else is Standard. Commits and pushes always wait for the user. Saying "pair" or "con pausas" slows it down.
- **Slices or OpenSpec for large work.** By default large work is a backlog of one-line vertical slices, each given its details when `pair` builds it, and kept in a `.slices/` file only when the work will not finish in the session. A PC can plan large work as OpenSpec changes instead; see [Planning flow](#planning-flow-slices-or-openspec).
- **Shared guards** (`core/hooks/harness_guards.py`): Conventional Commits without AI attribution; approval before SSH, PR, publish, deploy, a push that rewrites or deletes remote history, a recursive delete that reaches outside the project and the temp folders (also seen inside `bash -c`, `eval`, a subshell, and `find -delete`, and behind a wrapper such as `nohup`), or a git command that discards work with no undo (`reset --hard`, a forced `clean`, a forced `checkout` or `switch`, a `checkout` or `restore` of the whole tree, `branch -D`); Codex, whose prefix rules cannot match a path or a flag wherever it sits in the command, denies those last two instead of asking; no reads of credential files or Keychain secrets; no CodeGraph lifecycle commands; and a backup before any edit to global agent config. The same rules apply to MCP tools that run commands, such as Desktop Commander. A guard that raises an error denies the action. One that cannot start, crashes before it answers, or times out is blocked in Claude Code (`onFailure: "block"`, with a 15-second timeout so a slow interpreter start does not block every command). Codex has the same setting from CLI 0.173.0, where a failed check stops the tool; whether it counts a timeout as a failure has not been checked. An older Codex lets the command run, and then only its execpolicy rules ask before a commit, a push that rewrites history, SSH, a PR, a publish, or a deploy, while nothing stops a recursive delete or a git command that discards work. Copilot denies the call when the guard crashes or exits with an error, but lets it through when the guard times out, so its timeout is 30 seconds.
- **Least privilege by configuration.** Claude subagents cannot spawn their own (`CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH=1`), Copilot subagents get an explicit `tools:` list without `agent`, and Codex shell commands do not inherit `ENGRAM_CLOUD_TOKEN`, which only its Engram MCP server receives.
- **CodeGraph is a recommendation.** The instructions suggest querying CodeGraph before broad searches in an indexed repository, but no hook denies a search. A hook that did so was removed for all three agents because each denied call costs a retry.
- **Evidence gate** (`core/hooks/enforce_memory_graph.py`, `evidence` mode) in Claude Code, Codex, and Copilot. A turn that edited code and afterwards ran no subagent and no command that can fail is asked once to run the focused check or explain why none applies. Read-only commands such as `ls`, `cat`, or `git status` do not count. It does not verify that the command is a test, and edits made through the shell go unseen. The same hook checks the closing `Risk:` line against the paths the turn edited. The line is asked for only when the change touches a risk item: after an edit under a path for secrets, authentication, payments, migrations, or deploy config, a missing line or `Risk: none` is blocked once. That check reads names, not content. It takes the final message from the Stop payload in Claude Code and Codex, and from the transcript in Copilot, whose payload has none. Copilot's hooks use its camelCase events (`preToolUse`, `agentStop`). Copilot runs one hook before a tool call (`harness_guards.py bash --copilot`, which checks the command and backs up an edited global config file) and none after it, because on Windows every hook starts its own shell. Its `matcher` skips the tools the guard has nothing to check in (reads, searches, web fetches, questions to the user, the todo list, and subagent launches); any other tool, known or new, still starts it. The gate reads the Copilot harness's runtime tool names (`bash`, `apply_patch`); before that, it could not read `apply_patch` and never blocked in VS Code. A block in a live VS Code session has not been observed yet. Rationale and design: [`docs/methodology.md`](docs/methodology.md).
- **Context7 for library code.** Every agent's instructions say to read current documentation through Context7 when it is unsure the API is current for the version in use, and to say so when Context7 is unavailable. `install` adds the server to Copilot's `~/.copilot/mcp-config.json` when none is present, and `doctor` reports a Codex or Copilot setup without it. Claude Code is not checked, because it receives Context7 as a claude.ai connector that no local file shows. No hook enforces this rule.
- **Inline by default.** The agent uses a subagent only when it clearly pays: a wide read-only search, long or noisy checks, independent units of work on separate files, or the independent review of a Critical change. The reviewer runs at high effort in Claude Code and Codex, whatever level the session uses.

## Requirements

- macOS, Linux, or Windows 10/11 (native, not WSL).
- Git and Python 3.11 or newer. Python 3.14 enables the Codex compressed-transcript checks; older versions skip them. If `python3` on the PATH is older than 3.11, `bin/harness` stops and says so: run it with a newer interpreter (`/opt/homebrew/bin/python3 bin/harness install`) and set `python` in the [per-machine settings](#per-machine-settings), so that the hooks do not depend on the PATH of the session that ran `install`.
- Claude Code 2.1.319 or newer. Older versions let a failing guard through and have known permission and sandbox bypasses.
- The agents you use, installed and signed in.
- [Engram](https://github.com/Gentleman-Programming/engram) and [CodeGraph](https://github.com/colbymchenry/codegraph), which the rules expect. Engram cloud sync is optional.

## Quick start

### macOS and Linux

```bash
git clone https://github.com/sacuadros/agent-harness.git ~/personal-repos/agent-harness
cd ~/personal-repos/agent-harness
bin/harness install --dry-run   # preview the changes
bin/harness install             # choose agents and write; replaced files are backed up first
bin/harness check               # verify the installation
bin/harness doctor              # read-only health report
```

### Windows (PowerShell)

In this README, `~` means `%USERPROFILE%`.

```powershell
winget install --id Git.Git -e                # Git, plus the Git Bash that Claude Code uses when present
winget install --id Python.Python.3.14 -e     # Python and the py launcher the hooks run through
git clone https://github.com/sacuadros/agent-harness.git $HOME\personal-repos\agent-harness
cd $HOME\personal-repos\agent-harness
py -3 bin/harness install --dry-run
py -3 bin/harness install
py -3 bin/harness check
py -3 bin/harness doctor
```

On Windows, prefix every `bin/harness` command in this README with `py -3`.

### After the first install

- **Codex** asks you to trust new hooks the first time it sees them. Approve them once in the Codex app. `bin/harness doctor` lists any harness hooks Codex has not trusted yet. Keep every Codex on the machine current (app, CLI, and VS Code extension): an approval given in the app was not recognized by CLI 0.163.0 or by the extension's 0.171 alpha, and Codex does not run a hook it does not trust.
- **The Claude app's Code tab** runs Claude Code on the same `~/.claude` (rules, skills, subagents, hooks, MCP servers), so one install covers both. The app ships its own Claude Code version, which may differ from the `claude` CLI that `doctor` checks.
- **Copilot in VS Code** runs the harness hooks in its Copilot harness, the default since VS Code 1.143. `doctor` still reports execution as unverified until you check a disposable Copilot session's agent debug logs, because a configured hook file alone does not prove that VS Code ran it.

## Commands

| Command | Purpose |
|---|---|
| `bin/harness install` | Render and install the harness for the selected agents. `--dry-run` previews, `--choose` reopens the agent picker, `--agents claude,codex` skips it. |
| `bin/harness check` | Exit with status 1 on drift, broken config, a failed hook selftest, or literal secrets. |
| `bin/harness doctor` | Read-only report: outdated Claude Code, Engram, and CodeGraph; Engram MCP and cloud status; Codex hook trust; Copilot hook execution status; leftover files. `--hook-cost` instead times each link of one Copilot hook on this PC (the shell, the interpreter, the guard, and the installed hook as Copilot runs it) and lists every command Copilot runs before a tool call, the harness's and any other tool's. |
| `bin/harness stats` | Read-only report from the sessions Claude Code, Copilot, and Codex keep on disk, one section per agent and one column per week: the turns that only asked to commit or push and how many of them ran a check again, the tool calls a hook denied and the turns a Stop hook blocked, by rule, and the skills the model loaded. Claude Code adds how many code-editing turns closed with a `Risk:` line. Copilot and Codex add turns, seconds per turn, and tool calls per turn for each model, and Copilot adds how long each hook type took. Turns whose prompt opens with `probe:<name>` are listed one line per run ([`docs/probes.md`](docs/probes.md)). `--days N` sets the window (default 28). |
| `bin/harness render <agent>` | Print the instructions rendered for one agent. `--flow openspec` prints them for the OpenSpec flow, and `--lean` prints the short variant. |
| `bin/harness restore <timestamp>` | Undo an install from its backup folder. |
| `bin/harness uninstall --agents <list>` | Remove the harness from one or more agents. |
| `bin/harness clean` | List or delete old backups. |

## Choosing agents

The first `install` in a terminal detects the agents on the machine, by their own config or command, shows the folder each one uses, and asks you to pick at least one. The choice is saved in `~/.agent-harness/agents`, and later `install`, `check`, and `doctor` runs follow it. Use `--choose` to change it or `--agents` to skip the picker. Dropping an agent leaves its files in place; `bin/harness uninstall` removes them.

Without a terminal or a saved choice, `install` covers Claude Code, Codex, and Copilot (when its config folder exists). On Windows, where Python ships without `curses`, the picker is a numbered prompt that accepts numbers or names (`claude,codex`) and asks again when an answer matches no agent.

## Configuration

### Per-machine settings

`~/.agent-harness/config.toml` stays local and is never committed:

```toml
python = "/opt/homebrew/bin/python3"                  # hook interpreter; default: python3 on PATH, py -3 on Windows
engram_cloud_server = "https://engram.example.com"   # Engram cloud server; omit to keep Engram local
sandbox = true                                        # OS-level sandbox; omit to leave it as it is
flow = "openspec"                                     # how large work is planned: slices (default) or openspec
instructions = "lean"                                 # how much is always loaded: full (default) or lean
```

### Instructions: full or lean

`instructions` decides how much text every session loads on this PC. `full` is the default: about 11,500 characters of rules and workflow. `lean` is about 2,300: it describes the user and the environment (language, what waits for approval, the remote boundary, what the hooks deny and block, the `Risk:` line) and leaves the method to the model. The guards, the hooks, and the skills are the same in both. Run `install` after changing it; until then `check` reports drift. `bin/harness render <agent> --lean` prints it. `lean` is an experiment for frontier models; [`docs/probes.md`](docs/probes.md) says how to compare the two.

### Planning flow: slices or OpenSpec

`flow` decides how large work is planned on this PC. Run `install` after changing it; until then `check` reports drift. Direct work, the assurance levels, the `Risk:` line, and the commit rules are the same in both flows.

| | `slices` (default) | `openspec` |
|---|---|---|
| Plan | A backlog shown as a numbered list; `.slices/<feature>.md` (kept out of git) only when the work will not finish in the session | An OpenSpec change in `openspec/changes/<name>/`, committed with the code |
| The one approval | The backlog | The proposal, after `openspec validate <name> --strict` passes |
| Build | `pair` for each slice | `openspec-apply-change`, each task built with `pair` |
| Close | Delete the working file | `openspec-archive-change` merges the specs and archives the change, before the commit proposal |
| Skills installed | `backlog`, `pair` | `pair`; `install` moves `backlog` to the backup folder |

Each agent's instructions carry one flow only. `bin/harness render <agent> --flow openspec` shows the other one without installing it.

The harness does not install OpenSpec. With `flow = "openspec"`:

- **Each PC** needs the `openspec` CLI on the PATH (Node 22.12 or newer, `npm install -g @fission-ai/openspec`). The OpenSpec skills call it on every step, and `doctor` reports when it is missing. OpenSpec sends anonymous usage data unless `OPENSPEC_TELEMETRY=0` is set.
- **Each repository** needs `openspec init --tools claude,codex,github-copilot` once, and `openspec update` after a CLI upgrade. Commit what they write: `openspec/` and the `openspec-*` skills under `.claude/skills`, `.codex/skills`, and `.github/skills`. Run both yourself: the agent stops and shows the command. Claude Code's sandbox denies writes to a repository's `.claude/skills`, and in a repository set up before OpenSpec 1.0, `init` without an interactive terminal removes its old blocks from `CLAUDE.md` and `AGENTS.md` without asking.
- Direct work that changes a requirement already in `openspec/specs/` goes through a change too, so the specs stay true.

This was checked with OpenSpec 1.6.0 in Claude Code. Not yet checked: whether the Codex app loads skills from a repository's `.codex/skills` (newer OpenSpec documentation names `.agents/skills`), whether Copilot in VS Code lists the skills twice when a repository has both `.claude/skills` and `.github/skills`, and whether the PATH that Codex and Copilot give their terminal includes a CLI installed through nvm.

### OS-level sandbox (opt-in)

The guards match command text, so a form they do not foresee gets through. With `sandbox = true`, the operating system denies the read instead.

- **Claude Code:** `install` turns on the Bash sandbox in `~/.claude/settings.json` and denies reads of the stores listed under `[sandbox]` in `core/permissions.toml` (SSH, AWS, GnuPG, and netrc). `git fetch`, `git pull`, and `git push` run outside it, because git over SSH fails inside the sandbox on macOS. Your own sandbox entries stay. Native Windows has no sandbox, and whether the Claude app's Code tab applies the setting is not documented.
- **Copilot in VS Code:** `install` never rewrites VS Code's `settings.json`, so `doctor` prints the settings to add: `chat.agent.sandbox.enabled` and the denied folders.
- **Codex:** `install` writes a permission profile, `default_permissions = "harness"`, that extends `:workspace` and denies reads of the stores under `[codex.profile]` in `core/permissions.toml`. For SSH it denies only the private keys, so git over SSH keeps working. A config that still sets the legacy `sandbox_mode`, or names another profile, is left as it is; `doctor` reports a `sandbox_mode` that keeps the profile off. Permission profiles are beta in Codex and have not been checked on Windows.

Removing the line stops `install` from adding entries; it does not remove the block, because the harness cannot tell its entries from yours. A command that needs a denied store fails inside the sandbox and asks to run outside it.

When `engram_cloud_server` is set, `install` gives Claude Code and Codex `ENGRAM_CLOUD_SERVER` and `ENGRAM_CLOUD_AUTOSYNC=1`, and installs the auto-enroll hook (`engram_auto_enroll.py`) that enrolls projects for sync. When it is absent, `install` removes both variables, the hook entries, and the script. The token is never stored in a file; set it as described below. `doctor` prints the cloud status and reports a missing token; on a Mac where Claude's Engram MCP goes through `engram_mcp.sh`, it checks with the token launchd gives that script, and reports an `engram serve` that started without the token, because autosync stays off until it restarts.

### Engram MCP server

Engram's Claude plugin stopped shipping its MCP server in version 0.1.16. When no `engram` server is registered, its entry has no command, or it does not start the way this PC needs (through `engram_mcp.sh` on a macOS PC with Engram cloud, `engram` itself otherwise), `install` backs up `~/.claude.json` and registers one with `claude mcp add --scope user`, removing the old entry first. An entry with a command of your own stays. If the `claude` CLI is not on PATH, it prints that command for you to run. `doctor` reports a missing server.

### Engram cloud token on macOS

Store the token in the Keychain and expose it to every app at login, so it never sits in a config file:

```bash
security add-generic-password -s engram-cloud-token -a "$USER" -w   # prompts for the token
```

Then create a LaunchAgent at `~/Library/LaunchAgents/<your-label>.engram-token.plist` whose program runs
`/bin/launchctl setenv ENGRAM_CLOUD_TOKEN "$(/usr/bin/security find-generic-password -s engram-cloud-token -w)"; /usr/bin/open -a Claude` with `RunAtLoad` set, and load it with `launchctl load`. An app opened later inherits the variable, and Codex receives it through `env_vars` in its Engram MCP config, which the harness manages. Remove Claude from Login Items (System Settings > General > Login Items) and untick "Reopen windows when logging back in" when you log out, so the LaunchAgent is what opens Claude at login. A Claude opened before the token is set passes no token to the Engram plugin's SessionStart hook, which starts `engram serve` when none is running, and that server syncs nothing until Claude restarts. On a PC with `engram_cloud_server`, `install` also registers Claude's Engram MCP through `~/.claude/hooks/engram_mcp.sh`, which reads the token from launchd when it is missing.

### Engram cloud token on Windows

Store it as a user environment variable. The prompt hides the input, and the token stays out of PowerShell history:

```powershell
$token = Read-Host 'Engram cloud token' -AsSecureString
[Environment]::SetEnvironmentVariable('ENGRAM_CLOUD_TOKEN', [Net.NetworkCredential]::new('', $token).Password, 'User')
Remove-Variable token
```

Restart Claude Code and the ChatGPT app so they pick it up. Codex receives it through the same `env_vars` entry. To sync Engram on Windows, also write `engram_cloud_server` to `$HOME\.agent-harness\config.toml` before running `install`.

## Platform notes

### Windows

- **Claude Code** runs the hooks directly, without a shell, so they work with or without Git Bash. They also guard its PowerShell tool.
- **Codex** runs its hooks through PowerShell in the Codex app, the ChatGPT app, the VS Code extension, and the CLI. Approve them once after the first install, and again whenever an update changes a hook command; `install` lists `.codex/hooks.json` when that happens.
- **Copilot** runs a hook's `powershell` command on Windows and its `bash` command elsewhere; `install` writes the right one for the machine.

### GitHub Copilot in VS Code

- VS Code's Copilot harness, Copilot CLI, and the Copilot app read the rules from `~/.copilot/copilot-instructions.md`. The deprecated Local harness read a copy in the profile's `prompts` folder; `install` no longer writes it and moves an installed copy to the backup folder, as it does with a copy the Migrations view leaves in `~/.copilot/instructions`.
- Migrated MCP servers land in `~/.copilot/mcp-config.json`, which Settings Sync does not carry, so migrate them on each machine. `install` adds `engram` and `context7` when either is missing and leaves existing entries and other servers untouched.

## Codex-only mode

To manage only Codex, add `--agent codex` to `install`, `check`, and `doctor`:

```bash
bin/harness install --agent codex --dry-run
bin/harness install --agent codex
bin/harness check --agent codex
bin/harness doctor --agent codex   # same as: bin/harness check --agent codex --runtime
```

This mode installs self-contained hooks under `~/.codex/hooks`, the Codex instructions and subagents, and the harness skills under `~/.agents/skills`. It preserves other agents' files and third-party skills, and backs up replaced files the same way as a full install. When `engram` or `codegraph` is on PATH, it also registers missing local MCP servers while preserving existing entries, including remote or disabled ones. Engram receives `ENGRAM_CLOUD_TOKEN` by variable name; the value is never written to the config.

`check --agent codex` verifies files, config, and hook selftests. `doctor --agent codex` also checks hook activation and integration prerequisites through the local Codex CLI's `hooks/list` API, reports new, modified, disabled, or missing hooks, and exits with status 1 when readiness cannot be verified. It does not start model turns, run hooks, or change trust; installing hooks never grants trust automatically. Review the installed hooks in Codex under Settings > Hooks or with `/hooks`. An older CLI without this API is reported as unverified.

The managed Codex rules request approval for plain `git commit` shell commands. Codex routes that request according to the active approval settings. From CLI 0.180.0, Codex sends those requests to an automatic reviewer in eligible workspace-write sessions that name no reviewer, so `install` (in this mode and in the normal one) writes `approvals_reviewer = "user"` to `~/.codex/config.toml` when the key is missing. A reviewer you set yourself stays. `doctor` reads the settings through the local CLI and flags disabled rule prompts or any reviewer other than the user. A reviewer or approval mode chosen in the active session still wins over the file. An automatic review does not replace the explicit user authorization required by Slice Flow.

If the machine has compressed Codex transcripts, runtime checks also require Python 3.14 or newer for the hook interpreter. The MCP checks report missing or disabled Context7 registrations in the user Codex config, and check registration and executable availability for Engram and CodeGraph; they do not authenticate to remote MCP servers or test Engram cloud replication.

## Updating

```bash
git pull && bin/harness install && bin/harness check
```

In Windows PowerShell:

```powershell
git pull; if ($?) { py -3 bin/harness install }; if ($?) { py -3 bin/harness check }
```

Releases are git tags in SemVer, starting at `v1.0.0`. The commit types decide the next number: a breaking change raises the major, a `feat` the minor, and a `fix` the patch. To pin a machine to a release, check out its tag before `install`. `install` writes `git describe --tags --always --dirty` to `~/.agent-harness/version`, such as `v1.0.0` or `v1.0.0-2-gabc1234` for two commits after it, and `doctor` reports a machine installed from a version other than the checkout's.

`install` also removes what newer versions stopped shipping. It records the files it writes in `~/.agent-harness/installed.json` and moves those the repository no longer has to the backup folder; until then, `check` reports them as stale. A machine without that record gets one on its first install, so cleanup starts with the next change.

## Backups and rollback

Before `install` replaces or retires a file, it copies it to `~/.agent-harness/backups/<timestamp>/`, keeping its path relative to your home, and writes a `manifest.json` that also lists the files it created.

If a path it writes, or a folder above it, is a link to a missing path (such as a dotfiles volume that is not mounted), `install` names the link, writes nothing, and exits with status 1. `--dry-run` does the same. Restore the target or remove the link, then run it again.

- **Restore:** `bin/harness restore <timestamp>` undoes a whole install. Anything it removes moves to a `<timestamp>-before-restore` folder.
- **Not restored:** `~/.claude.json` and the Engram MCP entry. Backups that predate the manifest must be copied back by hand.
- **Codex:** after a restore that touches `~/.codex/hooks.json`, trust the hooks again with `/hooks`.

To prune old backups:

```bash
bin/harness clean                   # list what would be deleted
bin/harness clean --yes             # delete it; this cannot be undone
bin/harness clean --keep 10 --yes   # keep more than the default 5
```

`clean` keeps the 5 newest entries in `~/.agent-harness/backups/` and the 5 newest copies the guard made in `~/.claude/backups/`, and deletes the rest. Backups kept by other tools are left alone.

## Uninstalling

```bash
bin/harness uninstall --agents copilot --dry-run   # preview what would be removed
bin/harness uninstall --agents copilot             # remove the harness from one agent
bin/harness uninstall --agents claude,codex,copilot
```

Uninstalling moves the agent's instructions, skills, and subagents to a backup folder, removes the harness hooks from its config, and removes the Codex rules block and the environment variables the harness set. Hook scripts and skills that another agent still uses stay until that agent is removed too. Permission rules, plugin switches, MCP servers, the Codex `approvals_reviewer`, and the Engram token protection stay, because the harness cannot distinguish yours from its own. The agent is dropped from the saved choice, so a later `install` does not bring it back. To undo, run the `restore` command it prints.

## Scope of management

- **Managed:** the files listed under [Supported agents](#supported-agents); harness hook entries in `settings.json` and `hooks.json`, merged in place so other entries keep their position; one marked block in `~/.codex/rules/default.rules`; and the permission and token keys listed in `core/permissions.toml`.
- **Retired:** old copies listed in `core/retired.txt`, including what the harness once installed for OpenCode and Pi, are moved to the backup folder.
- **Left alone:** every other setting, plugin, MCP server, skill, and agent, including third-party skills such as HyperFrames.

## Development

| Piece | Source |
|---|---|
| Instructions | `core/instructions/NN-section.md`, with `NN-section.<agent>.md` variants where the text differs by agent |
| Skills | `core/skills/<name>/`, with `name.<agent>.ext` for agent-specific files |
| Subagents | `core/agents/<name>.toml`: one prompt plus a table per agent |
| Guards | `core/hooks/` |
| Rationale for each rule | `docs/methodology.md` |
| Fixed tasks to compare before and after a change | `docs/probes.md` |
| Skill evals: the same task with and without each skill | `evals/`, run with `claude plugin eval` (see `evals/README.md`) |
| Permissions, retired copies | `core/permissions.toml`, `core/retired.txt` |

After editing, run the tests and reinstall:

```bash
python3 -m unittest discover -s tests
bin/harness install
```

CI runs the hook selftests and the full suite on macOS, Linux, and Windows.

On Linux, CI also runs `python3 -m tests.codex_smoke` with a pinned Codex CLI. The smoke test installs into a temporary home, checks hook discovery and trust status through `hooks/list`, and evaluates the installed command rules.

For a Desktop check after installation, review the hooks under Settings > Hooks.

## License

MIT (see `LICENSE`). `NOTICE` credits the vendored skills from gentle-ai (Apache-2.0) and superpowers (MIT).
