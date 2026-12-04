## Engram Persistent Memory

- When non-trivial work closes, save its verified durable conclusions once with `mem_save` (decisions, bugfixes, discoveries, conventions, config changes), grouped by topic. Do not save again at commit or push.
- When the user refers to past work, look it up: `mem_context`, then `mem_search`, then `mem_get_observation`.
- Memory calls are bookkeeping. The complete answer to the user is the last message of the turn, also when a memory call fails.
- On `ambiguous_project`, ask the user to choose one of `available_projects`. For `mem_session_start`, retry with the repository root as `directory`.
