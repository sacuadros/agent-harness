## CodeGraph

In a repository with a `.codegraph/` index, CodeGraph usually answers a structural question (call flow, references, impact, "how does X work") in one call, so try it before a broad search. A plain search is fine for a known file, a literal string, or anything that is not source code.

- Use the `codegraph_explore` tool when it is available; otherwise the read-only commands of the `codegraph` CLI (`explore`, `query`, `callers`, `callees`, `impact`).
- When a real project has no index and CodeGraph is installed, run `codegraph init` once from the project root. Each Git worktree needs its own index.
- Leave `uninit`, `install`, `uninstall`, and `upgrade` to the user. Run `codegraph index` only to recover a corrupt index or after an upgrade that asks for it.
