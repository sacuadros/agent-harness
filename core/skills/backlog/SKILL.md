---
name: backlog
description: "Turn a feature request into one-line vertical slices before any code. Use automatically when the work will span several sessions or separate deliverables, or the user asks for a backlog."
---

# Backlog

Produce the smallest set of vertical slices that delivers the request. No technical design here; each slice gets its details when the `pair` skill builds it.

## Steps

1. Read the request. Ask about every requirement, scope, or product decision the request and code do not settle (who uses it, what each user sees, how they sign in), all in one round, each with a suggested minimal answer as the first option. Offer expensive capabilities (offline, i18n, teams, multi-tenant, roles) as out of scope unless the user asked for them.
2. Write each slice as `As <user>, I want <one thing> so that <benefit>.`
   - One behavior per slice. Split any slice that does two things.
   - Each slice can be committed alone without breaking the build.
   - Each slice crosses every layer it needs and the user can verify it by using it.
   - No database-only, API-only, or UI-only slices. Setup belongs to the first slice that needs it.
3. Order by value and dependency. The first slice is the thinnest working path through the system.
4. Show the backlog as a numbered list, with every assumption marked as one. This is the only checkpoint before building. Offer options with "approve and build every slice" first, then adjust (reorder, split, or drop) and stop.
5. After approval, load the `pair` skill for the first slice yourself; do not ask the user to type a command.

## Working file

Keep one only when the work will not finish in this session, or the user asks for it. It lives in `.slices/<feature>.md`, out of git:

```bash
mkdir -p .slices && ex="$(git rev-parse --git-path info/exclude)" && { grep -qxF '.slices/' "$ex" || echo '.slices/' >> "$ex"; }
```

In PowerShell:

```powershell
New-Item -ItemType Directory -Force .slices | Out-Null; $ex = git rev-parse --git-path info/exclude; if (-not (Select-String -Path $ex -Pattern '^\.slices/$' -Quiet -ErrorAction SilentlyContinue)) { Add-Content $ex '.slices/' }
```

```markdown
# <Feature>
Branch: `<branch>` · Runner: `<test command>`

Request: "<the user's words, in their language>"

- [ ] 1. As <user>, I want <one thing> so that <benefit>.
- [ ] 2. ...

Notes
- <date> <a decision the user made, or what the next session needs to know>
```

Check off each slice as it closes and delete the file when the feature closes; the commits keep the history.

## Rules

- Add no requirement the user did not ask for, and build on no assumption the user has not confirmed.
- When the user changes a requirement, rewrite only the affected slices and say which ones reopen.
