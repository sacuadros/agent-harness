---
name: pr-description
description: "Write a pull request title and description in the formal register of a senior engineer writing to other engineers: the problem, every change in behavior stated exactly, before/after evidence, the checks run, and what was not verified. Use when the user asks to open, prepare, or describe a PR."
---

# PR Description

Write the description; do not open the pull request. Opening one needs the user's approval for the destination and the operation.

Use only evidence from the exact change being delivered: the final diff and the checks already run on it. Rerun nothing they cover.

When the repository has a pull request template, fill in its sections and apply the rules below to their content. Otherwise use the sections that follow.

## Sections, in this order

1. **Title.** The form of a commit subject: a Conventional Commit in the imperative, under 72 characters, that names the change in behavior.
2. **Context.** Two or three sentences: the problem or request behind the change, with the observable symptom or its cause. Link the issue when there is one.
3. **Changes.** One list item per change in behavior. Each item names the component, command, or function, what it did before, what it does now, and the exact values involved: defaults, limits, flags, error messages. Include the changes a reviewer would not expect from the title: a renamed flag, a changed default, a removed code path, a new dependency. A change to migrations, authentication, payments, secrets, or deploy config is stated here as a fact, with the files where it lives.
4. **Before and after.** Pick the form that matches the change:
   - A UI change: the same screen before and after, as screenshots, or a short recording when the change is an interaction.
   - A behavior change with no UI: the same command or request before and after, with its output.
   - No observable change (a refactor): say so, and name the test that pins the behavior.
5. **Diagram.** Only when the change crosses two or more surfaces or changes a flow: one Mermaid diagram of the flow after the change. Skip it otherwise.
6. **Checks.** Each command and its result. List every skipped or failed check with the reason.
7. **Not verified.** What no check covered and what is left for a later change. Omit the section when there is nothing to list.

## Rules

- Write as a senior engineer to the engineers who will review the change. None of them has seen this session. Use formal, technical prose in complete sentences, in the language of the repository's existing PRs. No first person, colloquialisms, humor, emoji, or exclamation marks, and no vague verb (update, improve, tweak, handle) in place of what the change does.
- State only what the diff contains. Every sentence in Changes can be checked against the diff, and every change in behavior in the diff appears in Changes. Reread the description when the diff changes after it was written.
- Give the measured number, and how it was measured, for any claim about performance, size, or time.
- Do not say who must review the change, or whether a review is required or optional. The team decides that, not the author.
- Never invent evidence. When a screenshot or a "before" cannot be captured, say what is missing and why.
- Capture the "before" from the base branch, not from memory.
- Say what harness terms mean or leave them out, since a reviewer does not know what a slice or an assurance level is.
- Apply `unslop` to remove AI patterns only. Its "Adding soul" section does not apply here: no opinions and no first person.
- No AI attribution in the description.
- Be exact, then brief: state each change once and add nothing a reviewer does not need.
