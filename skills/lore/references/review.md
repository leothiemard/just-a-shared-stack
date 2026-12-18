# Lore review

A periodic pass that turns raw project logs into lessons, trims hubs and proposes stack changes. One report per ISO week.

1. Find the last review: the newest file in `Reviews/` (`jass show Reviews/<file>`), or none. `<since>` is a date, `YYYY-MM-DD`: the `date:` in that review's frontmatter, or for an older review without one, the day it was committed (`git -C "$(jass path lore)" log -1 --format=%cs -- Reviews/<file>`). `--since` does not accept an ISO week such as `2026-W45`. With no earlier review, use the date four weeks ago.
2. List the material: the logs and notes that changed since then, `git -C "$(jass path lore)" log --since <since> --name-only --format= -- Projects Lessons | sort -u`. Read the new entries at the top of each `Log.md` with `jass show`. To follow one theme across projects, use `jass recall "<theme>" --kind log --since <since>`.
3. Note the delegate picture on this box: `jass sessions stats --by delegate-model --since <since>`. It counts delegates per requested model, how many completed and their average minutes. Note a model whose delegates often fail to complete.
4. Cluster the entries by project and by theme (a tool, a failure, a workflow). Read at most about 30 entries in total, the most informative of each cluster. When subagents are available, hand each cluster to one with the paths to read and ask for recurring friction, wins and candidate lessons, each with the log paths and entry dates as evidence.
5. Extract what recurs: friction seen in two or more entries, a fix that worked, a tool that keeps failing the same way, a manual step done again and again.
6. For each candidate lesson, `jass recall "<claim>" --kind lesson` first. Extend or correct an existing lesson instead of adding a near-copy; otherwise `jass lesson <topic> "<claim>"`.
7. Run `jass doctor` and trim every hub it lists as over budget, keeping it under 3,000 bytes. Text the human wrote is never deleted or rewritten without asking: move detail into a topic note and link it from the hub. When you are unsure whether something may move, leave it and list it under open questions instead of cutting it.
8. List proposed stack changes (a new or changed skill, a global rule, a script) with the evidence for each. Leave them for the human; never edit the stack from a review.
9. Write `Reviews/<YYYY>-W<ww>.md` with frontmatter `date: <today, YYYY-MM-DD>`, one page: period covered, the delegate table, the entries read, lessons added or changed, hubs trimmed, proposed stack changes, open questions.
10. `jass sync`, then give the user the report path and the proposed stack changes.

Done when the report exists, every lesson in it is in `Lessons/`, and the sync succeeded.
