## CodeGraph

For structural or codebase questions (repo maps, architecture, call flow, dependencies, symbol references, impact analysis, "how does X work"), use CodeGraph before broad filesystem searches. This ordering is mandatory.

Every Git worktree needs its own `.codegraph/` index. Never copy, symlink, or reuse another checkout's index.

- Prefer the `codegraph_explore` MCP tool when available; it returns relevant source, call paths, and blast radius in one call.
- Without it, run the upstream `codegraph` CLI directly, not through wrappers, and only its read-only commands: `status`, `query`, `explore`, `node`, `files`, `callers`, `callees`, `impact`, `affected`. Never run or recommend `uninit`, `install`, `uninstall`, or `upgrade`; use `codegraph index` only to recover a corrupt index or after an upgrade that asks for it.

Required order:

1. Resolve the project root with `git rev-parse --show-toplevel || pwd`. Initialize CodeGraph without asking in a real project, never in `$HOME`, temporary directories, or non-project folders.
2. Check for `<project-root>/.codegraph/` before any broad Read/Glob/Grep exploration. If it is missing and CodeGraph is available, run `codegraph init` from `<project-root>` once.
3. After edits, rely on watcher auto-sync by default. Run `codegraph sync` only when the watcher is disabled or CodeGraph reports stale files that do not refresh normally.
4. Only fall back to normal filesystem tools after CodeGraph initialization or use fails, and briefly explain the fallback.
