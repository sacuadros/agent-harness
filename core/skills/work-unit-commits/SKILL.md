---
name: work-unit-commits
description: "Plan commits as reviewable work units. Trigger: implementation, commit splitting, chained PRs, or keeping tests and docs with code."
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

## Work Unit Checklist

Before committing, confirm from evidence already gathered for this change; rerun nothing it already covers:

- [ ] The commit has one clear purpose.
- [ ] The repo still makes sense after applying only this commit.
- [ ] Tests or docs for this unit are included when relevant.
- [ ] Rollback is reasonable without reverting unrelated work.
- [ ] Focused test command and exact result are recorded.
- [ ] Runtime harness command/scenario and exact result are recorded, or explicit `N/A` explains why no runtime boundary exists.
- [ ] Rollback boundary names the exact files/behavior removable without unrelated work.
- [ ] The commit message explains the outcome, not the file list.

## Commit message

Write for a teammate who has not seen this session and reads the commit months later in `git log`.

- **Subject.** A Conventional Commit in the imperative, under 72 characters, that names the change in behavior: `fix(auth): reject expired refresh tokens`, not `fix: update auth files`.
- **Body.** Skip it only when the subject says everything. Otherwise write short paragraphs of full sentences, wrapped at 72 columns: the problem or request behind the change, what the change does about it, and what the reader needs that the diff does not show, such as a limit, a changed default, or a follow-up.
- **Plain words.** No harness vocabulary (slice, assurance, evidence, Risk line), no references to the conversation ("as discussed", "per the user"), and no file-by-file list the diff already shows.
- **Language.** Use the language of the repository's history, or English when it has none.
- Apply `unslop` to the message before committing.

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

## Commands

```bash
# Review the story before committing
git diff --stat
git diff --cached --stat

# Check recent commit style
git log --oneline -5
```
