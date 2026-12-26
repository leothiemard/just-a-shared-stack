# Onboarding

How to adopt jass for yourself. [ARCHITECTURE.md](ARCHITECTURE.md) explains the design in more depth.

## The idea in five sentences

The **stack** (this public repository) holds how your agents work: skills, a short block of global rules, and the `jass` CLI. The **lore** (a private git repository of Markdown that you create) holds what your agents know: project notes and logs, and cross-project lessons. Every machine (**box**) links the stack's skills, carries the rules block in its global instruction file, and keeps a clone of the lore. Agents read the lore on demand with `jass recall`, record into it with the `lore` skill, and `jass sync` shares it between boxes. Work and personal knowledge live in separate lore repos (**zones**), and `jass` refuses to mix them.

## Requirements

Git, Python 3.9 or newer with SQLite FTS5 (macOS system Python, python.org and Homebrew builds have it), macOS or Linux. Nothing runs in the background; `jass night watch` runs only while you keep it running.

## Set up the first box

1. Fork or clone this repository. If you fork it, change the clone URL in `bootstrap.sh`.
2. Create an empty private repository for your lore on your git host, for example `lore-personal`.
3. Preview, then apply:

   ```sh
   git clone https://github.com/<owner>/just-a-shared-stack.git ~/Development/just-a-shared-stack
   ~/Development/just-a-shared-stack/bin/jass init --box mac --zone personal --lore <lore-git-url>
   ~/Development/just-a-shared-stack/bin/jass init --box mac --zone personal --lore <lore-git-url> --apply
   ```

   The preview prints one row per change (`add`, `update`, `keep`, `conflict`, `skip`) and changes nothing. `--apply` writes `~/.config/jass/box.json`, links the skills into `~/.agents/skills` and `~/.claude/skills`, links `~/.local/bin/jass`, writes the rules block into `~/.agents/AGENTS.md` (and links or updates `~/.claude/CLAUDE.md` and `~/.codex/AGENTS.md`), clones the lore and creates its skeleton, then runs `jass doctor`. It prints a restore manifest path.

4. If `jass doctor` says `~/.local/bin` is not on `PATH`, add the printed line to your shell profile.
5. Run `jass sync --first-push` to publish the lore skeleton to the empty repository. Plain `jass sync` never pushes to a repository that has no branches; it commits locally and prints this hint instead. `--first-push` runs once, at setup, and is refused as soon as the repository has a branch.

No git host yet? `jass init --new-lore` creates a local-only lore; add a remote later with `jass init --lore <url> --apply`.

Already have notes in the same `Projects/<project>/` shape (an Obsidian vault, say)? Add `--import-notes <vault-folder>`. It copies `Projects/` and loose top-level `.md` files into the lore, never overwrites a file, and never changes the source.

Existing skills or files with the same names are reported as conflicts. Inspect them, then rerun with `--apply --replace`; replaced content is backed up and listed in the manifest. Text you wrote in `~/.agents/AGENTS.md` or `~/.claude/CLAUDE.md` outside the markers is kept byte for byte.

## Add another box

On the new machine:

```sh
curl -fsSL https://raw.githubusercontent.com/<owner>/just-a-shared-stack/main/bootstrap.sh | sh -s -- --box linux-box --zone personal --lore <lore-git-url> --apply
```

`bootstrap.sh` checks for git and Python, clones the stack to `~/Development/just-a-shared-stack` (or `$JASS_STACK_DIR`), and runs `jass init` with your arguments. A folder already there is used only when it is the top of a git checkout whose `origin` is the same repository as the clone URL (`$JASS_STACK_URL`, in any https, ssh or `git@host:` form) and holds `bin/jass` and `jass/cli.py`; anything else stops bootstrap. Drop `--apply` to preview first. Then run `jass sync`.

## Keep a box current

```sh
jass update           # preview
jass update --apply   # pull the stack and layers, relink skills, refresh the rules block, run doctor
jass sync             # share the lore
```

## Daily use

You mostly do nothing. The rules block tells agents to:

- run `jass recall "<query>"` when they need history, an earlier decision, a project fact the code does not hold, something from another project or box, or when a tool keeps failing the same way;
- save decisions, root causes, gotchas and setup facts with the `lore` skill at the end of substantial work, then `jass sync`.

Things you can ask for:

- "What did we decide about the deploy hook last month?" or "Have we seen this error before?" (recall)
- "Remember that preview deploys ignore env vars added after the build starts." (a lesson)
- "Log what we did today." (a project log entry)
- "Lore review." (see below)

Run `jass sync` whenever you want the other boxes to see new knowledge; agents also run it after recording. `jass recall` syncs on its own when the lore is stale.

Commands you may use yourself: `jass doctor` (health and context budget), `jass sessions stats --by delegate-model --since 2w` (this box's T3 delegates by model), `jass path project`, `jass show <n>` after a recall.


## Leave agents working unattended

Start unattended threads on a reachable Linux box that can stay awake, with the project's checkout, tools and provider sign-in ready there. Open that environment from your Mac to steer the work. To send a child from an active thread to another box, find the link with `t3 environment list` and name the destination in the brief. The orchestrator passes its ID as `target.environmentId` to `delegate_task`.

Before you leave agents working overnight or while you are away, on every box that hosts work:

```sh
jass night check --hours 8 --agents 4 --need 'gh auth status'    # exit 1 when something will stop the night
jass night watch --hours 8 --thread "Lane A" --thread "Lane B" --keep-going --awake
```

`check` reads this box and changes nothing: whether it will sleep, power, a login session that has been crashing (macOS), memory for that many agents, the network link, disk, provider sign-in and quota, a Claude Code login that ends within a week, and threads that wait for you. Each `fail` row names its fix. `watch` runs in the foreground until the hours pass, so start it in `tmux` or a similar terminal that outlives your session; it resumes T3 Code threads whose run failed and logs what needs you to `~/.cache/jass/night/`. Started again the same night, it repeats no alert and keeps its message counts. It reads T3 Code's store and sends through `t3 thread send`; without T3 Code, `check` and `heavy` still work.

`jass heavy -- <command>` queues heavy commands (one at a time, or one per 4 cores and 16 GB on a larger box; `night.heavy_slots` in `box.json` sets the number) and runs each under a memory cap (Linux with systemd; elsewhere only the queue), so a build that outgrows memory is killed alone instead of taking its agent and that agent's background jobs with it, and `jass heavy` says when a failure was a kill at the cap. The cap is a quarter of memory unless `night.heavy_mb` in `box.json` sets it (`0` for none); `night.agent_mb` and `night.reserve_mb` tune the sums `check` does.

The `overnight` skill walks an agent through the whole routine: plan, pre-flight, brief, watch, report.

## Add a skill

1. Create `skills/<name>/SKILL.md` with `name` and `description` frontmatter. Follow the `writing-for-agents` skill.
2. Add `<name>` to `skills.json`.
3. Commit and push, then `jass update --apply` on each box. Existing skills update through their links without any command.

## Add a rule

Edit `rules/global.md`. Keep it short: every byte loads in every session, and `jass doctor` warns past 2,000 bytes for the whole file. Commit, push, then `jass update --apply` on each box. Never edit the block between the `jass:begin` and `jass:end` markers by hand; `jass update` replaces it. A marker counts only on a line of its own at column zero outside code fences and indented code, so examples of the markers elsewhere in the file are left alone.

## Add a private layer

For a work machine with company skills and rules:

1. Create a private repository shaped like this one: `skills.json`, `skills/<name>/SKILL.md`, and optionally `rules/global.md`. Skill names must differ from the stack's.
2. Clone it on the work box and point the box at a separate work lore repo:

   ```sh
   jass init --box work-laptop --zone work --lore-path ~/lore-work --lore <work-lore-url> --layer ~/Development/company-layer --apply
   ```

The layer's skills are linked next to the stack's, and its rules are appended to the managed block. Personal boxes never list the layer, and the zone guard keeps the two lore repos apart.

## Run a review

Every week or two, say "lore review". The `lore` skill reads recent project logs, turns recurring friction into lessons, trims hubs over budget, writes `Reviews/<year>-W<week>.md` and lists proposed stack changes for you to accept or reject. It never edits the stack itself.

## Roll back

Every `jass init --apply` and `jass update --apply` that changed something prints a manifest path. To undo that one transaction:

```sh
jass restore ~/.config/jass/backups/<stamp>/manifest.json
```

It first checks that nothing it wrote has changed since; if something has, it restores nothing and tells you which file to look at. An `--apply` that failed midway prints the same command in its error; restore then undoes the steps that ran. The lore clone runs before any change outside the lore, so a clone that fails leaves the box as it was. The lore is never touched by a restore: undo lore changes with git in the lore folder (`jass path lore`).

The skills step keeps a manifest of its own next to each skill root: `~/.agents/skill-backups/<stamp>/manifest.json` and `~/.claude/skill-backups/<stamp>/manifest.json`, with the backups of any replaced skills. `jass restore` undoes it through the `jass` manifest once the step has finished. If the process was killed during the skills step, the `jass` manifest does not list it yet; undo the links it made with the newest of those manifests, the one whose `status` is still `installing`, then run `jass restore` for the rest:

```sh
python3 "$(jass path stack)/scripts/install.py" --restore ~/.agents/skill-backups/<stamp>/manifest.json
```
