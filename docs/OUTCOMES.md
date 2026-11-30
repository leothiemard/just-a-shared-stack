# Outcomes

An outcome is a statement of what should stay true, with the command that proves it and the limits on what an agent may do to keep it true. A task ends when it ships. An outcome is never finished: it is checked again on a schedule, and when the check fails it gets repaired. The idea comes from [Principles of Outcome Engineering](https://www.outcomeengineering.systems/).

Outcomes belong to projects, so they live in the lore, not in this stack.

## Where

There is one note per outcome, at `Projects/<project>/<Outcome name>.md`. The `outcome` tag marks it, and the project hub links to it. To list every outcome in the zone:

```sh
grep -rlE '^tags:.*\boutcome\b' "$(jass path lore)/Projects"
```

## Format

```markdown
---
project: <project>
tags: [project, <project>, outcome]
created: YYYY-MM-DD
updated: YYYY-MM-DD
cadence: weekly
state: green | red | unknown
checked: YYYY-MM-DD
---

# <Outcome name>

**Outcome:** <what stays true, in one sentence>

**Proof:** in <checkout>, `<command>` exits 0. <What each non-zero exit means.>

**Authority**

- May touch: <paths, services>
- Merge: <agent after independent review | owner>
- Owner decides: <the judgment calls that come back to the owner as questions>
- Never: <prod data, secrets, merge rules, ...>

**Repair brief:** <the brief a fresh thread gets when the proof fails, written for a stranger as `board-queue` describes>

**Last check:** <date, result, what was done>
```

Write each field this way:

- **Outcome.** Write a state, not an action. "Keep the Android app at parity with iOS" is an outcome. "Build the Android app" is a task, and a task belongs in a board brief.
- **Proof.** A command, never prose. Exit 0 means the outcome holds. Give "the outcome is false" (red) a different exit code from "the check could not run" (unknown). An unknown is retried; it is never repaired. If the outcome has no proof command yet, writing one is the first repair.
- **Authority.** List what the repair may change and who merges. Then list the decisions that must stop and ask: those are the only things that should reach the owner. Project rules such as AGENTS.md still apply. Authority narrows them; it never widens them.
- **Cadence.** How often to check: daily, weekly, or before a named event. Pick it by how fast the outcome can break.
- **Repair brief.** Give one deliverable and end it with `Done when: <the proof> exits 0`.

## The loop, run by hand

Nothing runs outcomes automatically yet. Until something does, run the loop by hand:

1. When an outcome is due, run its proof.
2. **Green:** set `state`, `checked` and **Last check**, then stop.
3. **Red:** start the repair brief. Use `jass board add <key>` if the project has a board worker; otherwise start a T3 thread with the brief as its prompt. Set `state: red`.
4. **Unknown:** retry at the next check. If it is unknown twice in a row, the proof itself needs fixing, and that is a decision for the owner.
5. Record what the repair decided with `jass log`, not in the outcome note. The note always shows the current state.

Automate this as `jass outcome tick` only after a few outcomes have gone through several cycles and the format has stopped changing.
