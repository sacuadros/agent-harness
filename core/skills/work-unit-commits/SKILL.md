---
name: work-unit-commits
description: "Plan commits as reviewable work units and write their messages. Trigger: implementation, writing a commit message, commit splitting, chained PRs, or keeping tests and docs with code."
license: Apache-2.0
metadata:
  author: gentleman-programming
  version: "1.0-claude"
---

## When to Use

Load this skill when deciding what belongs in each commit or PR.

Use it for:

- Splitting a feature into reviewable work.
- Preparing commits before opening a PR.
- Turning a large change into chained or stacked PRs.
- Keeping reviewer cognitive load healthy.
- Building backlog slices without accidentally producing a PR above ~400 changed lines.

## Critical Rules

| Rule | Requirement |
|------|-------------|
| Commit by work unit | A commit represents a deliverable behavior, fix, migration, or docs unit. |
| Do not commit by file type | Avoid `models`, then `services`, then `tests` if none works alone. |
| Keep tests with code | Tests belong in the same commit as the behavior they verify. |
| Keep docs with the user-visible change | Docs belong with the feature or workflow they explain. |
| Tell a story | A reviewer should understand why each commit exists from its diff and message. |
| Future PR-ready | Each commit could become its own chained PR if the change grows. |
| Size guard | If the planned change will exceed ~400 authored changed lines, plan commits as stacked PR slices before implementation. |
| Budget is not code-golf | Never shrink a diff by deleting comments, blank lines, docs, or tests, or by compressing code, to fit the ~400-line review budget. Slice by work unit or report the overage. |

## Commit message

Committing runs no test, build, or diff review: the change was verified before the commit was proposed. Run `git status` once to pick the files, then commit. Rerun a check only when an edit, merge, or rebase came after it.

Write as a senior engineer to the engineers who review the change or read it months later in `git log`. None of them has seen this session.

- **Register.** Formal, technical prose in complete sentences. No first person ("I added"), no "This commit", no colloquialisms, humor, emoji, or exclamation marks, and no vague verb (update, improve, tweak, handle) in place of what the change does.
- **Subject.** A Conventional Commit in the imperative, under 72 characters, that names the change in behavior: `fix(auth): reject expired refresh tokens`, not `fix: update auth files`.
- **Body.** Omit it only when the subject states the entire change, such as a version bump or a typo. Otherwise write short paragraphs wrapped at 72 columns, in this order:
  1. The problem or request, with the observable symptom or its cause.
  2. Every change in behavior the commit makes: the component, command, or function, what it did before, what it does now, and the exact values involved (defaults, limits, flags, error messages). Use one list item per change when there are several.
  3. What the diff does not show: a compatibility limit, a required follow-up, and what was not verified.
- **Exact.** State only what the diff contains, so that a reader can check each sentence against it and can tell what the commit does without opening it. Describe behavior, not edits: no file-by-file list the diff already shows. Give the measured number for any claim about performance, size, or time.
- **Plain words.** No harness vocabulary (slice, assurance, evidence, Risk line) and no references to the conversation ("as discussed", "per the user").
- **Language.** Use the language of the repository's history, or English when it has none.
- Apply `unslop` to remove AI patterns only. Its "Adding soul" section does not apply here: no opinions and no first person.

```text
fix(guards): read only the commit's own -m as its subject

A commit chained to a tag (git commit -F msg && git tag -a v1 -m "v1")
was denied because the guard took the tag message as the commit
subject. The guard now stops at the first shell separator after
`commit`.
```

## Split Examples

| Weak split | Better work-unit split |
|------------|------------------------|
| `add models` | `feat(auth): add token validation domain model and tests` |
| `add services` | `feat(auth): wire token validation into login flow` |
| `add tests` | Tests included with each behavior commit |
| `update docs` | Docs included with the user-facing change they explain |

## PR Relationship

Use work-unit commits as the foundation for chained PRs:

1. Build the smallest independent work unit.
2. Include verification for that unit.
3. Commit it with a Conventional Commit message.
4. If the PR approaches 400 changed lines, promote commits or groups of commits into chained PRs.

When the user asks for the PR itself, load the `pr-description` skill to write its description.

## Slice Relationship

Each backlog slice should map cleanly to one or more work-unit commits (normally one per accepted test and its code) with a clear start state, a clear finished state, verification in the same unit, and a rollback that does not remove unrelated work. Count authored additions plus deletions (excluding generated files) for the ~400-line budget. After one honest slicing pass, if no cohesive split fits, report the overage instead of shrinking the code.
