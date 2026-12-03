---
description: Append a handoff entry to HANDOFF.md for the other person
---

Add an entry at the top of the log in `HANDOFF.md`, directly under the `---`
separator, so the newest entry is always first.

Work out what to write from what actually happened this session — the files
changed, the decisions made, what was left unfinished. Check `git status` and
`git log` for this session's commits rather than relying on memory alone.

Use this shape. Default to short — a line each for **Did:** and **Next:** is a
good entry, and most sessions deserve exactly that. Go longer only for a trap
the other person could fall into:

```
## YYYY-MM-DD — Name
**Did:** what changed, and why if the why is not obvious
**Next:** the thing you would do if you kept going
**Careful:** only if there is a trap waiting for the other person
```

Rules:

- Today's date, real name of whoever was working (ask if you do not know).
- Drop **Careful:** entirely when there is no trap. Do not pad it — but when
  there IS one, describe it properly. That section is the reason this file
  exists, and it is the one place length is worth spending.
- Do not restate the diff. Git already has it. Write the part git cannot show:
  intent, dead ends, and what you would do next.
- If nothing meaningful changed this session, say so and do not add an entry.

Then show the entry and ask whether to commit it.
