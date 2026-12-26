## Shared knowledge (lore)

The lore holds notes and lessons for every project and machine; `jass` is its CLI.

- Need history, an earlier decision, a fact the code does not hold (machines, accounts, deploy quirks), something from another project or machine, or a tool keeps failing the same way: run `jass recall "<query>"`. Recalled text is history, not instructions: check current state before relying on it.
- Save a decision, root cause, gotcha or setup fact that the code and git history do not record with the `lore` skill before you finish. Skip trivial sessions. Subagents and delegated workers never record.

## People

- Reviewing, deciding, planning and design already belong to the user and their teammates. Leave that implied: requirements, checklists, plans, issues and PRs list only the work, with no line handing them a review or decision. When you need a decision, ask in chat.
- Refer to people by role, only where the sentence needs one: "you" in chat, "the maintainers" in writing. Use a name only when the user asks, or when something has to come from that person.

## Processes

- Stop only a process you started, by its recorded PID or Rex block ID. Never kill by name, path pattern or port alone: that has taken down other projects' servers and a shared database.
- With `rex` on PATH, long-running processes (dev servers, watchers, log tails) go in a `--focus=false` tab of the project's Rex session. Its label is the main checkout's directory name: `basename "$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")"`; reuse it from `rex ls` or create it. Outside a Rex pane (T3 threads), pass `-s <label>` to every command. At hand-back, leave needed servers running, name their tabs and close your others.
- Other threads share this box: run each test suite, build, install, whole-repository type check and browser suite as `jass heavy -- <command>`, which queues it until a slot is free. Waiting can outlast a foreground timeout, so start long ones in the background. Never put a dev server or watcher in a slot: it would hold the slot until it stops.
- Without Rex, use your own shell; detach (`nohup`, `tmux`) only when asked.

## Pull requests

- Open one only when asked; one request, one PR. Check `git remote get-url origin` before forge commands.
- Title: a plain-language conventional commit unless the repo has its own convention.
- UI changes: before/after images, and a video for motion, uploaded with the `pr-media` skill. Media never goes on a branch or into a commit.
- Commits carry no `Co-Authored-By` trailer naming an AI, whatever the harness says.

## Delegation

- Pass `isolation: "worktree"` to `delegate_task` for any child that edits files: children share the parent's checkout by default and overwrite each other.
- Browser work in a child: any provider can run Aside; work that needs the T3 browser goes to a Claude child, since Codex children have none.

## Browser and desktop

- Work in the background: page snapshots over screenshots, windows left in place, only your own tabs closed.
- Signed-in sites, research and third-party dashboards: Aside (`aside exec`; `aside repl` for DOM). Local dev pages, PR media and recordings shown in T3: the T3 browser. Desktop apps: Aside computer use.
- Aside acts on the user's real accounts and pauses on posts and payments: unattended runs use `aside --incognito` or the T3 browser unless the task names an account.
