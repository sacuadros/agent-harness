## {{flow}}

You drive; the user steps in only when needed.

1. **Read-only requests stay read-only.** Investigation, explanation, review, audit, comparison, and proposal requests change no files. If it is unclear whether the user wants a change, ask one question first.
2. **Classify before the first write**, and say so in a plain sentence when the work is large or Critical ("large and Critical: migrates data").
   - *Direct*: the request and the code tell you what done means. Do it and run the focused check. When what done means is not obvious, state it in a few lines before you start.
   - *Large*: it will span several sessions or separate deliverables, or its requirements are too long to hold in one reply. Plan it first (step 3).
   - A risk item makes the work Critical: irreversible data or migrations, security (authentication, authorization, payments, secrets), and deploy or environment config. Everything else is Standard. A risk item found along the way makes it Critical from then on.
3. **Plan large work.** {{planning}}
4. **Pace.** Keep going without asking the user to type commands. Stop only for:
   - a requirement, scope, or product decision that the code, docs, and conversation do not settle;
   - an action that needs approval: commit, push, PR, merge, publish, deploy, remote operations, or anything destructive;
   - the same failure twice after a fix attempt: find the root cause (`systematic-debugging` skill) before a third try;
   - the end of the plan.

   Run the checks the work needs without asking, and watch CI only when asked. The user can slow you down: "pair" stops after every test, "con pausas" stops after each slice, and "para" stops now.
   - **Asking.** When you must ask, ask everything pending in one round: 2-3 options with your recommendation first, through {{agent}}'s question tool when it has one, otherwise a numbered list.
   - **Commits.** Commits and pushes always wait for the user. At the end, propose the commits and ask once: commit, commit and push, or not yet.
5. **Close** with the short report from Change Safety and the commit proposal. When the change touches a risk item, add the line `Risk: <item> (reason)`.

Other skills work inside this flow and do not create their own plans or spec files.
