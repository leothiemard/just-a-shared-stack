"""`jass board`: work Vercel Board tasks as T3 Code threads.

The board is the queue and T3 Code is where the work runs and where the owner watches it. A worker on
each box claims a ready task from a `build/<project>` channel, starts one T3 thread for it (in a new git
worktree when the project is a repository), and holds the claim while the thread works. It settles the
task only when the thread is truly idle: no run going, no question waiting for an answer, no background
command or delegate still working, and that for `settle_seconds` in a row. `t3 thread start --wait`
alone is not enough: it returns as soon as a turn ends, background work included, and it exits 2 the
moment the thread asks a question.

While the thread works, the worker:

- renews the claim, so a crashed worker's task returns to the queue when its lease runs out;
- labels the task `t3.waiting=answer` and says so in the task's board thread while T3 waits for an
  answer, and blocks the task only after `answer_hours`;
- forwards replies that people (anyone but a `worker-` profile) post in the task's board thread into the
  T3 thread, so the owner can steer from either side.

The thread's id and box are labels on the task (`t3.thread`, `t3.box`). When the same box claims the
task again (after a crash, a release, an unblock or a reopen), the worker attaches to that thread instead
of starting a new one.

The agent in the thread never touches the board: its brief asks it to end with a one-line result, or a
first line starting `FAILED:`. The worker posts the final answer as a reply and completes or fails the
task with that line.

Two limits are off by default and meant for boxes that cost money while they run (cloud VMs):
`board.task_minutes` fails a task whose thread is still going after that long, and `jass board work
--idle-exit MINUTES` ends the worker once none of its workers has had a task for that long, so the box's
service manager can stop the machine.

`Job` holds every decision and touches nothing but the `Board`, `T3` and `Clock` it is given, so tests
drive it with fakes.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from jass import JassError, logins, paths

THREAD, BOX, SEEN, WAITING = "t3.thread", "t3.box", "t3.seen", "t3.waiting"
FINISHED = ("completed", "failed", "canceled")
# The model option that sets reasoning effort, per T3 provider instance id. `--effort` on another instance fails.
EFFORT_OPTION = {"claudeAgent": "effort", "codex": "reasoningEffort", "antigravity": "thought_level", "fx": "effort"}
WORKER_PREFIX = "worker-"
REPLY_MAX = 9000
RESULT_MAX = 240
TITLE_MAX = 72
PR_URL = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")

BRIEF = """You are working board task {task} (channel `{channel}`), as an ordinary T3 Code thread. A worker on this box (`jass board work`) started this thread and watches it; the owner follows it here in T3 Code.

## The task

{text}
{earlier}
## How this thread is handled

- Do the task in this thread, inside this {where}. Commit on this branch when the task changes code; open a pull request only when the task asks for one.
- The worker marks the task done once this thread is idle: no run going, no question waiting and no background command or delegate still working. So finish background work before your final answer, or end your turn and let its completion wake you.
- When you need a decision from the owner, ask it with your multiple-choice question tool (never a secret or sign-in card) and wait. The task stays held while you wait.
- Your final answer is posted to the board. Make its first line the result in one sentence, then add the detail. Start that first line with `FAILED:` only when the task's goal was not reached in the end; trouble you got past along the way is not a failure.
- In the turn that gives your final answer, once nothing still works for this thread (no background command or delegate) and you wait for no answer, settle this thread with your thread-organize tool (`t3_thread_organize`, action `settle`, no thread id) so it leaves the owner's inbox; it takes effect when the turn ends. Settle a `FAILED:` result too. Never settle while you wait for the owner or for work still running.
- Do not post to the board yourself and do not run `vercel board` commands; the worker does that.
"""

CONTINUE = "Automatic message from the board worker: your last run did not finish. Continue the board task from where you stopped; check `git status` and redo nothing that is already saved."
FORWARD = "Message from {who} in the task's board thread, forwarded by the board worker:\n\n{text}"


class BoardError(JassError):
    pass


def settings(cfg: dict) -> dict:
    board = dict(cfg.get("board") or {})
    board.setdefault("worker", "")
    board["worker"] = board["worker"] or f"{WORKER_PREFIX}{cfg.get('box') or 'box'}"
    if not board["worker"].startswith(WORKER_PREFIX):
        raise BoardError(f"board.worker {board['worker']!r} must start with {WORKER_PREFIX!r}, so workers never forward each other's replies.")
    return board


def first_json(text: str):
    """The JSON object a CLI printed, skipping anything before it (a blank line, a banner)."""
    start = (text or "").find("{")
    if start < 0:
        return None
    try:
        return json.loads(text[start:])
    except ValueError:
        return None


def first_line(text: str, limit: int = RESULT_MAX) -> str:
    for line in (text or "").splitlines():
        line = re.sub(r"^[#>*\-\s]+|[*_`]+", "", line).strip()
        if line:
            return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"
    return ""


def clip(text: str, limit: int = REPLY_MAX) -> str:
    return text if len(text) <= limit else text[:limit].rstrip() + "\n\n[cut: the full answer is in the T3 thread]"


def is_worker(message: dict) -> bool:
    return str(((message.get("by") or {}).get("profile")) or "").startswith(WORKER_PREFIX)


def author(message: dict) -> str:
    who = message.get("author") or {}
    name = who.get("name") or (message.get("by") or {}).get("profile") or "someone"
    via = (who.get("via") or {}).get("name")
    return f"{name} via {via}" if via and via != name else name


# --- ports ---------------------------------------------------------------------------------------


class Clock:
    def now(self) -> float:
        return time.time()

    def sleep(self, seconds: float, stop: threading.Event | None = None) -> None:
        if stop:
            stop.wait(seconds)
        else:
            time.sleep(seconds)


class Board:
    """`vercel board`, always as one profile, always with `--json`."""

    def __init__(self, profile: str, timeout: int = 120):
        self.profile, self.timeout = profile, timeout

    def run(self, *args: str, timeout: int | None = None) -> tuple[int, dict | None, str]:
        command = ["vercel", "board", *args, "--as", self.profile, "--json"]
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=timeout or self.timeout)
        except subprocess.TimeoutExpired:
            return 124, None, "timed out"
        except OSError as error:
            raise BoardError(f"Cannot run the Vercel CLI: {error}. Install it with `npm install --global vercel@latest`.")
        data = first_json(done.stdout)
        return done.returncode, data, (done.stdout + done.stderr).strip()

    @staticmethod
    def reason(data: dict | None, raw: str) -> str:
        if isinstance(data, dict) and data.get("reason"):
            return str(data["reason"])
        return raw.splitlines()[-1][:200] if raw else "no output"

    def claim(self, channel: str, lease: str) -> dict | None:
        rc, data, raw = self.run("tasks", "claim", "--ready", channel, "--lease", lease)
        if rc == 0 and data and data.get("task"):
            return data["task"]
        if self.reason(data, raw) in ("nothing_ready", "task_claimed", "channel_not_found"):
            return None
        raise BoardError(f"claim in {channel} failed: {self.reason(data, raw)}")

    def read(self, task_id: str) -> dict:
        rc, data, raw = self.run("read", task_id)
        if rc != 0 or not data or "message" not in data:
            raise BoardError(f"read {task_id} failed: {self.reason(data, raw)}")
        return data

    def settle(self, action: str, task_id: str, *args: str) -> str:
        """Run a `tasks` action on a held task; '' when it worked, else the reason (such as claim_lost)."""
        rc, data, raw = self.run("tasks", action, task_id, *args)
        return "" if rc == 0 else self.reason(data, raw)

    def renew(self, task_id: str, lease: str) -> str:
        return self.settle("renew", task_id, "--lease", lease)

    def reply(self, task_id: str, text: str) -> str:
        rc, data, raw = self.run("reply", task_id, text)
        return "" if rc == 0 else self.reason(data, raw)

    def label(self, task_id: str, labels: dict | None = None, unset: tuple[str, ...] = ()) -> str:
        args = [f"{key}={value}" for key, value in (labels or {}).items()]
        for key in unset:
            args += ["--unset", key]
        rc, data, raw = self.run("label", task_id, *args)
        return "" if rc == 0 else self.reason(data, raw)

    def wait_ready(self, prefix: str, timeout_s: int, stop: threading.Event | None = None) -> str:
        """Block until a task under `prefix` turns ready, the timeout, or `stop`; '' when it woke or timed out normally.

        The wait runs as a child process that is ended as soon as `stop` is set, so a worker with nothing to do
        stops at once instead of after its whole wait."""
        command = ["vercel", "board", "wait", prefix, "--label", "board.task=ready", "--timeout", f"{timeout_s}s", "--as", self.profile, "--json"]
        try:
            proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        except OSError as error:
            raise BoardError(f"Cannot run the Vercel CLI: {error}. Install it with `npm install --global vercel@latest`.")
        deadline = time.monotonic() + timeout_s + 30
        while proc.poll() is None:
            if (stop and stop.is_set()) or time.monotonic() > deadline:
                proc.terminate()
                try:
                    proc.wait(10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                proc.communicate()
                return ""
            if stop:
                stop.wait(1)
            else:
                time.sleep(1)
        out, err = proc.communicate()
        data, raw = first_json(out), (out + err).strip()
        if proc.returncode == 0 or "Nothing matched" in raw or self.reason(data, raw) == "timeout":
            return ""
        return self.reason(data, raw)

    def ensure_channel(self, channel: str) -> str:
        rc, data, raw = self.run("channels", "create", channel)
        return "" if rc == 0 else self.reason(data, raw)

    def create(self, channel: str, text: str, labels: dict, needs: list[str], for_profile: str | None) -> dict:
        args = ["tasks", "create", channel, "-" if text == "-" else text]
        for key, value in labels.items():
            args += ["--label", f"{key}={value}"]
        for need in needs:
            args += ["--needs", need]
        if for_profile:
            args += ["--for", for_profile]
        rc, data, raw = self.run(*args)
        if rc != 0 or not data or not data.get("task"):
            raise BoardError(f"create in {channel} failed: {self.reason(data, raw)}")
        return data["task"]

    PAGE = 50

    def tasks(self, channel: str, state: str) -> list[dict]:
        """Every task, oldest first. The CLI lists one page at a time and prints a cursor even on the last page."""
        found: list[dict] = []
        after = None
        while True:
            args = ["tasks", channel, "--state", state, "--limit", str(self.PAGE)] + (["--after", after] if after else [])
            rc, data, raw = self.run(*args)
            if rc != 0 and self.reason(data, raw) == "channel_not_found":
                return found
            if rc != 0 or data is None:
                raise BoardError(f"listing tasks in {channel} failed: {self.reason(data, raw)}")
            page = data.get("tasks") or []
            found += page
            cursor = data.get("cursor")
            if len(page) < self.PAGE or not cursor or cursor == after:
                return found
            after = cursor


class T3:
    """The `t3` CLI of the T3 Code server running on this box."""

    def __init__(self, timeout: int = 120):
        self.timeout = timeout

    def run(self, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(["t3", *args], input=stdin, capture_output=True, text=True, timeout=self.timeout)
        except subprocess.TimeoutExpired:
            return subprocess.CompletedProcess(args, 124, "", "timed out")
        except OSError as error:
            raise BoardError(f"Cannot run t3: {error}. Is T3 Code installed on this box?")

    def start(self, project: str, title: str, brief: str, worktree: str = "", options: dict | None = None) -> str:
        args = ["thread", "start", "--title", title, "--json"]
        if worktree:
            args += ["--worktree", worktree]
        options = options or {}
        if options.get("provider") and options.get("model"):
            args += ["--provider", options["provider"], "--model", options["model"]]
            for option in options.get("options") or []:
                args += ["--option", option]
        done = self.run(*args, project, "-", stdin=brief)
        data = first_json(done.stdout) or {}
        thread = data.get("threadId") or (data.get("thread") or {}).get("threadId")
        if not thread:
            found = re.search(r"^Thread (\S+)", done.stdout + "\n" + done.stderr, re.M)
            thread = found.group(1) if found else ""
        if done.returncode != 0 or not thread:
            detail = (done.stderr or done.stdout).strip().splitlines()
            raise BoardError(f"t3 thread start failed (exit {done.returncode}): {detail[-1] if detail else 'no output'}")
        return thread

    def show(self, thread: str, messages: int = 0) -> dict | None:
        done = self.run("thread", "show", thread, "--messages", str(messages), "--json")
        data = first_json(done.stdout) if done.returncode == 0 else None
        return data if data and data.get("thread") else None

    def send(self, thread: str, text: str) -> bool:
        return self.run("thread", "send", thread, "-", stdin=text).returncode == 0


# --- one task ------------------------------------------------------------------------------------


def epoch(text) -> float | None:
    try:
        return dt.datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def thread_state(thread: dict, now: float | None = None, stall_s: float = 0) -> str:
    """`question`, `stalled`, `busy` or `idle`, from `t3 thread show --json`.

    `stalled` is a run that has not changed the thread for `stall_s`: a card T3 does not count as a
    question (a secret or sign-in request), an approval, or a hung tool. Background work and delegates
    can be quiet for long, so only an active run with no pending background work counts."""
    if thread.get("pendingRequestCount"):
        return "question"
    if thread.get("activeRunId") and not thread.get("pendingBackgroundTasks") and not thread.get("blockedOnThreadWait") and now and stall_s:
        changed = epoch(thread.get("updatedAt"))
        if changed and now - changed >= stall_s:
            return "stalled"
    if thread.get("activeRunId") or thread.get("pendingBackgroundTasks") or thread.get("blockedOnThreadWait"):
        return "busy"
    return "idle"


def git_base(project: Path, base: str) -> str:
    """The ref a task's worktree starts from: '' when the project is no git repository or the base is `none`."""
    if base == "none" or not (project / ".git").exists():
        return ""
    subprocess.run(["git", "-C", str(project), "fetch", "--quiet", "origin"], capture_output=True, timeout=120)
    if base:
        return base
    head = subprocess.run(["git", "-C", str(project), "symbolic-ref", "--short", "refs/remotes/origin/HEAD"], capture_output=True, text=True)
    return head.stdout.strip() if head.returncode == 0 and head.stdout.strip() else "HEAD"


class Job:
    """One claimed task, from claim to settle. `run` returns how it ended."""

    def __init__(self, task: dict, cfg: dict, board: Board, t3: T3, clock: Clock, log, stop: threading.Event | None = None, base=git_base):
        self.task, self.cfg, self.board, self.t3, self.clock, self.log = task, cfg, board, t3, clock, log
        self.stop = stop or threading.Event()
        self.base = base
        self.s = settings(cfg)
        self.id = task["id"]
        self.labels = dict(task.get("labels") or {})
        self.lease = f"{int(self.s.get('lease_minutes', 10))}m"
        self.lease_s = int(self.s.get("lease_minutes", 10)) * 60
        self.thread = ""
        self.link = ""

    # helpers
    def note(self, text: str) -> None:
        problem = self.board.reply(self.id, text)
        if problem:
            self.log(f"{self.id}: reply failed: {problem}")

    def project(self) -> tuple[str, Path]:
        prefix = self.s.get("channel", "build").rstrip("/") + "/"
        channel = self.task.get("channel", "")
        key = channel[len(prefix):] if channel.startswith(prefix) else ""
        path = (self.s.get("projects") or {}).get(key)
        if not path:
            raise BoardError(f"no path for project {key!r} on box {self.cfg.get('box')}: add it to board.projects in the box config")
        return key, paths.expand(path)

    def options(self) -> dict:
        """The thread's provider, model and model options. A task on another provider than the box's takes none of the
        box's model or options, since option ids differ between providers; on the box's provider it keeps the box's
        options. `effort` uses the provider's option id. A model or effort that could not reach T3 fails the task."""
        box_provider = self.s.get("provider") or ""
        provider = self.labels.get("provider") or box_provider
        same = provider == box_provider
        model = self.labels.get("model") or (self.s.get("model") if same else "") or ""
        if self.labels.get("provider") and not model:
            raise BoardError(f"task sets provider {provider!r} but no model: queue it with --model")
        if (self.labels.get("model") or self.labels.get("effort")) and not (provider and model):
            raise BoardError("task sets a model or effort but this box has no board.provider and board.model: queue it with --provider and --model")
        options = list(self.s.get("options") or []) if same else []
        if self.labels.get("effort"):
            key = EFFORT_OPTION.get(provider)
            if not key:
                raise BoardError(f"jass does not know which option sets effort for provider {provider!r}: queue the task without --effort")
            options = [o for o in options if not o.startswith(key + "=")] + [f"{key}={self.labels['effort']}"]
        return {"provider": provider, "model": model, "options": options}

    def human_replies(self, data: dict) -> list[dict]:
        return [m for m in data.get("replies_list", []) if not is_worker(m) and not m.get("deleted")]

    def read(self) -> dict:
        data = self.board.read(self.id)
        replies = data.get("replies")
        data["replies_list"] = replies if isinstance(replies, list) else []
        return data

    # the two ways in
    def start(self, data: dict) -> str:
        key, project = self.project()
        text = (data.get("message") or self.task).get("text", "")
        earlier = self.human_replies(data)
        previous = ""
        if self.labels.get(THREAD) and self.labels.get(BOX) != self.cfg.get("box"):
            previous = f"\nAn earlier attempt ran in T3 thread {self.labels[THREAD]} on box {self.labels.get(BOX)}; its work may be on a branch there.\n"
        earlier_text = ""
        if earlier or previous:
            earlier_text = previous + "".join(f"\n### Reply from {author(m)}\n\n{m.get('text', '')}\n" for m in earlier)
        base = self.base(project, self.labels.get("base", self.s.get("base", "")))
        brief = BRIEF.format(task=self.id, channel=self.task.get("channel", ""), text=text, earlier=earlier_text,
                             where="git worktree" if base else "project folder")
        title = "[board] " + first_line(text, TITLE_MAX)
        thread = self.t3.start(str(project), title, brief, base, self.options())
        labels = {THREAD: thread, BOX: self.cfg.get("box", "")}
        if earlier:
            labels[SEEN] = earlier[-1]["id"]
        self.board.label(self.id, labels, unset=(WAITING,))
        self.labels.update(labels)
        return thread

    # main loop
    def run(self) -> str:
        try:
            data = self.read()
        except BoardError as error:
            self.log(f"{self.id}: {error}; releasing")
            self.board.settle("release", self.id)
            return "released"
        attach = self.labels.get(THREAD) and self.labels.get(BOX) == self.cfg.get("box") and self.t3.show(self.labels[THREAD]) is not None
        try:
            if attach:
                self.thread = self.labels[THREAD]
                self.log(f"{self.id}: attaching to T3 thread {self.thread}")
                if self.labels.get(WAITING):
                    # An earlier worker's flag; the watch sets it again if the thread still waits.
                    self.board.label(self.id, unset=(WAITING,))
            else:
                self.thread = self.start(data)
                self.log(f"{self.id}: started T3 thread {self.thread}")
        except BoardError as error:
            self.log(f"{self.id}: {error}")
            self.note(f"The worker on box {self.cfg.get('box')} could not start this task: {error}")
            problem = self.board.settle("fail", self.id, first_line(str(error)))
            return "failed" if not problem else f"lost ({problem})"
        shown = self.t3.show(self.thread) or {}
        self.link = (shown.get("thread") or {}).get("link", "")
        if not attach:
            self.note(f"Working in T3 thread `{self.thread}` on box {self.cfg.get('box')}.\n{self.link}".strip())
        elif (shown.get("thread") or {}).get("status") not in ("completed", "running") and thread_state(shown.get("thread") or {}) == "idle":
            self.t3.send(self.thread, CONTINUE)
        return self.watch()

    def watch(self) -> str:
        poll = float(self.s.get("poll_seconds", 15))
        settle_s = float(self.s.get("settle_seconds", 45))
        answer_s = float(self.s.get("answer_hours", 24)) * 3600
        board_every = float(self.s.get("board_poll_seconds", 60))
        stall_s = float(self.s.get("stall_minutes", 15)) * 60
        limit_s = float(self.s.get("task_minutes", 0) or 0) * 60
        renewed = last_board = started = self.clock.now()
        idle_since, idle_run, asked_since, asked_kind, misses = None, None, None, "", 0
        seen = self.labels.get(SEEN, "")
        while True:
            if self.stop.is_set():
                self.log(f"{self.id}: stopping; releasing the task, T3 thread {self.thread} keeps going")
                self.board.settle("release", self.id)
                return "released"
            now = self.clock.now()
            if now - renewed >= self.lease_s / 3:
                problem = self.board.renew(self.id, self.lease)
                if problem:
                    self.log(f"{self.id}: renew failed ({problem}); leaving T3 thread {self.thread} as it is")
                    return f"lost ({problem})"
                renewed = now
            if now - last_board >= board_every:
                last_board = now
                seen, _ = self.forward(seen)
            shown = self.t3.show(self.thread)
            if shown is None:
                misses += 1
                if misses >= int(self.s.get("max_misses", 8)):
                    self.log(f"{self.id}: cannot read T3 thread {self.thread}; releasing")
                    self.note(f"The worker could not read T3 thread `{self.thread}` and released the task.")
                    self.board.settle("release", self.id)
                    return "released"
                self.clock.sleep(poll, self.stop)
                continue
            misses = 0
            thread = shown["thread"]
            state = thread_state(thread, now, stall_s)
            where = f"T3 thread `{self.thread}`"
            if state == "busy":
                # A delegate that waits for the owner leaves its parent busy, so look at the delegates too.
                waiting, child = self.delegate_wait(thread, now, stall_s)
                if waiting:
                    state, where = waiting, f"T3 thread `{self.thread}` (its delegate `{child}`)"
            if limit_s and now - started >= limit_s and state != "idle":
                # An idle thread is settling and gets to finish; a question or a stall is cut off like work.
                return self.timebox(limit_s, state)
            if state in ("question", "stalled"):
                idle_since = None
                if asked_since is None or asked_kind != state:
                    asked_since = asked_since or now
                    asked_kind = state
                    if state == "question":
                        self.board.label(self.id, {WAITING: "answer"})
                        self.note(f"{where} is waiting for an answer from the owner. Answer it in T3 Code.\n{self.link}".strip())
                        self.log(f"{self.id}: waiting for an answer in T3")
                    else:
                        self.board.label(self.id, {WAITING: "check"})
                        self.note(f"{where} has shown no progress for {stall_s / 60:g} minutes while its run is open. "
                                  f"It may wait for something T3 does not report as a question (a secret, a sign-in, an approval). Check it in T3 Code.\n{self.link}".strip())
                        self.log(f"{self.id}: no progress for {stall_s / 60:g} min; flagged for a check in T3")
                elif now - asked_since >= answer_s:
                    what = "waits for an answer" if state == "question" else "has made no progress"
                    problem = self.board.settle("block", self.id, f"{where.replace('`', '')} {what}", "--kind", "needs_input")
                    self.log(f"{self.id}: blocked after {answer_s / 3600:g} h: thread {what}")
                    return "blocked" if not problem else f"lost ({problem})"
            else:
                if asked_since is not None:
                    asked_since, asked_kind = None, ""
                    self.board.label(self.id, unset=(WAITING,))
                if state == "busy":
                    idle_since = None
                else:
                    run = thread.get("latestRunId")
                    if idle_since is None or run != idle_run:
                        idle_since, idle_run = now, run
                    elif now - idle_since >= settle_s:
                        # A reply posted at the last moment gets its turn before the task is settled.
                        seen, sent = self.forward(seen)
                        if sent:
                            idle_since = None
                        else:
                            return self.finish(thread)
            self.clock.sleep(poll, self.stop)

    def delegate_wait(self, thread: dict, now: float, stall_s: float) -> tuple[str, str]:
        """`question` or `stalled` and the delegate's thread id when a delegated subthread waits for the owner, else
        ('', ''). A delegate's approval prompt (Codex asks before `rm -f` even with full access) keeps the parent's
        background task open, so without this the task would look busy until a timebox."""
        for task in thread.get("pendingBackgroundTasks") or []:
            child = task.get("childThreadId") if isinstance(task, dict) else None
            shown = self.t3.show(child) if child else None
            if shown:
                state = thread_state(shown["thread"], now, stall_s)
                if state in ("question", "stalled"):
                    return state, child
        return "", ""

    def timebox(self, limit_s: float, state: str) -> str:
        """Fail a task that outran `board.task_minutes`, a wait for an answer included: on a box that bills while it
        runs, waiting costs as much as working. T3 has no way to interrupt a thread, so the thread is left as it is;
        reopening the task on the same box attaches to it again."""
        minutes = f"{limit_s / 60:g}"
        doing = {"question": "waiting for an answer", "stalled": "showing no progress"}.get(state, "still working")
        if self.labels.get(WAITING) or state in ("question", "stalled"):
            self.board.label(self.id, unset=(WAITING,))
        self.note(f"T3 thread `{self.thread}` was {doing} after {minutes} minutes (board.task_minutes), so the worker failed the task. "
                  f"The thread keeps its work; reopen the task to continue it on box {self.cfg.get('box')}.\n{self.link}".strip())
        problem = self.board.settle("fail", self.id, f"timebox: {doing} after {minutes} minutes")
        self.log(f"{self.id}: failed: past the {minutes} minute timebox")
        return "failed" if not problem else f"lost ({problem})"

    def forward(self, seen: str) -> tuple[str, int]:
        """Send people's new board replies into the thread.

        `seen` is the id of the last reply already handled, in the brief or forwarded; '' means none
        existed when the thread started, so every reply is new. Returns the new `seen` and how many
        replies were sent."""
        try:
            data = self.read()
        except BoardError as error:
            self.log(f"{self.id}: {error}")
            return seen, 0
        replies = self.human_replies(data)
        ids = [m["id"] for m in replies]
        if not seen:
            new = replies
        elif seen in ids:
            new = replies[ids.index(seen) + 1:]
        else:
            new = []  # the reply we last handled is gone; never send the others twice
        sent = 0
        for message in new:
            if self.t3.send(self.thread, FORWARD.format(who=author(message), text=message.get("text", ""))):
                self.log(f"{self.id}: forwarded a board reply from {author(message)}")
                sent += 1
        if new:
            seen = new[-1]["id"]
            self.board.label(self.id, {SEEN: seen})
            self.labels[SEEN] = seen
        return seen, sent

    def finish(self, thread: dict) -> str:
        shown = self.t3.show(self.thread, messages=1) or {}
        answers = [m for m in shown.get("messages") or [] if m.get("role") == "assistant"]
        answer = answers[-1].get("text", "") if answers else ""
        status = thread.get("status", "")
        line = first_line(answer)
        failed = status != "completed" or not line or line.upper().startswith("FAILED")
        header = f"Result from T3 thread `{self.thread}` ({status}):"
        text = clip(f"{header}\n\n{answer}" if answer else f"{header} no final answer.")
        cut = [url for url in dict.fromkeys(PR_URL.findall(answer)) if url not in text]
        self.note(text + ("\n\nPull requests: " + " ".join(cut) if cut else ""))
        if failed:
            reason = line if line.upper().startswith("FAILED") else (f"T3 thread {status}" + (f": {line}" if line else ", no final answer"))
            problem = self.board.settle("fail", self.id, first_line(reason))
            self.log(f"{self.id}: failed: {reason}")
            return "failed" if not problem else f"lost ({problem})"
        problem = self.board.settle("complete", self.id, line)
        self.log(f"{self.id}: completed: {line}")
        return "completed" if not problem else f"lost ({problem})"


# --- the worker loop -----------------------------------------------------------------------------


class Logger:
    def __init__(self, path: Path | None):
        self.path, self.lock = path, threading.Lock()

    def __call__(self, text: str) -> None:
        line = f"{dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {text}"
        with self.lock:
            print(line, flush=True)
            if self.path:
                with self.path.open("a") as handle:
                    handle.write(line + "\n")


class Idle:
    """Shared by a box's workers for `--idle-exit`: once none of them has held a task for `seconds`, they all stop.

    A worker calls `take` before it looks for a task and `release` after, so a claim in progress counts as busy
    and no worker can claim a task after the box has decided to stop. `seconds` 0 turns it off."""

    def __init__(self, seconds: float, clock: Clock):
        self.seconds, self.clock = float(seconds or 0), clock
        self.lock = threading.Lock()
        self.busy, self.since, self.done = 0, clock.now(), False

    def take(self) -> bool:
        with self.lock:
            if self.done:
                return False
            self.busy += 1
            return True

    def release(self, worked: bool) -> None:
        with self.lock:
            self.busy -= 1
            if worked:
                self.since = self.clock.now()

    def expired(self) -> bool:
        with self.lock:
            if self.seconds and not self.done and not self.busy and self.clock.now() - self.since >= self.seconds:
                self.done = True
            return self.done

    def wait_for(self, wait_s: int) -> int:
        """How long a worker with nothing to do may wait before it checks again."""
        if not self.seconds:
            return wait_s
        with self.lock:
            if self.busy:
                # The worker that settles the busy task restarts the clock and does the timed wait itself.
                return wait_s
            left = self.seconds - (self.clock.now() - self.since)
        return int(max(5, min(wait_s, left + 1)))


def channels(s: dict, only: list[str] | None) -> list[str]:
    prefix = s.get("channel", "build").rstrip("/")
    keys = list((s.get("projects") or {}).keys())
    if only:
        unknown = [k for k in only if k not in keys]
        if unknown:
            raise BoardError(f"no path on this box for {', '.join(unknown)}: add it to board.projects in the box config")
        keys = only
    if not keys:
        raise BoardError("board.projects is empty in the box config: map each project key to its folder on this box")
    return [f"{prefix}/{key}" for key in keys]


def worker_loop(cfg: dict, profile: str, chans: list[str], once: bool, stop: threading.Event, log, wait_s: int,
                idle: Idle | None = None, board: Board | None = None, t3: T3 | None = None, clock: Clock | None = None) -> int:
    s = settings(cfg)
    board, t3, clock = board or Board(profile), t3 or T3(), clock or Clock()
    idle = idle or Idle(0, clock)
    lease = f"{int(s.get('lease_minutes', 10))}m"
    prefix = s.get("channel", "build").rstrip("/") + "/"
    done = 0
    while not stop.is_set():
        if not idle.take():
            return 0
        task, worked, retry = None, False, False
        try:
            try:
                for channel in chans:
                    task = board.claim(channel, lease)
                    if task:
                        break
            except BoardError as error:
                log(f"[{profile}] {error}; retrying in a minute")
                retry = True
            if task:
                worked = True
                log(f"[{profile}] claimed {task['id']} in {task.get('channel')}: {first_line(task.get('text', ''), 80)}")
                try:
                    outcome = Job(task, cfg, board, t3, clock, lambda text: log(f"[{profile}] {text}"), stop).run()
                except BoardError as error:
                    log(f"[{profile}] {task['id']}: {error}")
                    outcome = "error"
        finally:
            # Always, so an unexpected error in this worker cannot keep the whole box from going idle.
            idle.release(worked)
        if retry:
            # Outside the busy count, so a board that stays unreachable lets the box go idle too.
            if idle.expired():
                log(f"[{profile}] no task for {idle.seconds / 60:g} minutes on this box; stopping (--idle-exit)")
                stop.set()
                return 0
            clock.sleep(60, stop)
            continue
        if not task:
            if once:
                log(f"[{profile}] nothing ready")
                return 0 if done else 1
            if idle.expired():
                log(f"[{profile}] no task for {idle.seconds / 60:g} minutes on this box; stopping (--idle-exit)")
                stop.set()
                return 0
            problem = board.wait_ready(prefix, idle.wait_for(wait_s), stop)
            if problem:
                log(f"[{profile}] waiting for tasks failed ({problem}); checking again in a minute")
                clock.sleep(60, stop)
            continue
        log(f"[{profile}] {task['id']}: {outcome}")
        done += 1
        if once:
            return 0 if outcome == "completed" else 1
    return 0


def preflight() -> None:
    """Fail early, with the fix, when this box's CLIs cannot run the worker."""
    for command, fix in ((["vercel", "board", "tasks", "claim", "--help"], "update the Vercel CLI: npm install --global vercel@latest (board tasks arrived in 66)"),
                         (["t3", "thread", "show", "--help"], "install or update T3 Code: t3 update")):
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise BoardError(f"`{' '.join(command[:2])}` is not usable ({error}); {fix}")
        if done.returncode != 0 or "unknown_command" in done.stdout or "Unknown command" in done.stderr:
            raise BoardError(f"`{' '.join(command[:-1])}` is missing on this box; {fix}")


def work(cfg: dict, args) -> int:
    s = settings(cfg)
    chans = channels(s, args.project)
    count = max(1, int(args.workers or s.get("workers", 1)))
    log_dir = paths.private_dir(paths.cache_dir() / "board")
    log = Logger(Path(args.log) if args.log else log_dir / f"work-{dt.date.today().isoformat()}.log")
    stop = threading.Event()

    def halt(signum, frame):
        log(f"signal {signum}: finishing up")
        stop.set()

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, halt)
    preflight()
    profiles = [s["worker"]] if count == 1 else [f"{s['worker']}-{n}" for n in range(1, count + 1)]
    for channel in chans:
        problem = Board(profiles[0]).ensure_channel(channel)
        if problem:
            raise BoardError(f"cannot create channel {channel}: {problem}. Check `vercel board whoami`.")
    idle = Idle((getattr(args, "idle_exit", None) or 0) * 60, Clock())
    log(f"board worker on {cfg.get('box')}: {', '.join(profiles)} on {', '.join(chans)}"
        + (f"; exits after {idle.seconds / 60:g} idle minutes" if idle.seconds else ""))
    results: list[int] = []
    threads = [threading.Thread(target=lambda p=p: results.append(worker_loop(cfg, p, chans, args.once, stop, log, int(args.wait_minutes * 60), idle)), daemon=True)
               for p in profiles]
    for thread in threads:
        thread.start()
    while any(t.is_alive() for t in threads):
        for thread in threads:
            thread.join(0.5)
    log("board worker stopped")
    return max(results or [0])


def add(cfg: dict, args) -> int:
    s = settings(cfg)
    prefix = s.get("channel", "build").rstrip("/")
    text = sys.stdin.read() if args.text in (None, "-") else args.text
    if not text.strip():
        raise BoardError("Give the task's brief as an argument or on stdin.")
    labels = {}
    for item in args.label or []:
        key, sep, value = item.partition("=")
        if not sep:
            raise BoardError(f"label {item!r} must be key=value")
        labels[key] = value
    for key in ("base", "model", "provider", "effort"):
        if getattr(args, key, None):
            labels[key] = getattr(args, key)
    if labels.get("provider") and not labels.get("model"):
        raise BoardError("--provider needs --model.")
    task = Board(args.as_profile).create(f"{prefix}/{args.project}", text, labels, args.needs or [], args.for_profile)
    print(task["id"])
    return 0


def status(cfg: dict, args) -> int:
    s = settings(cfg)
    prefix = s.get("channel", "build").rstrip("/")
    channel = f"{prefix}/{args.project}" if args.project else f"{prefix}/"
    tasks = Board(args.as_profile).tasks(channel, "all")
    rows = []
    for item in tasks:
        message = item.get("message", item)
        task = message.get("task") or {}
        state = task.get("state", "")
        if not args.all and state in FINISHED:
            continue
        labels = message.get("labels") or {}
        if labels.get(WAITING) == "answer":
            state += " (waiting for an answer in T3)"
        elif labels.get(WAITING):
            state += " (no progress: check its T3 thread)"
        detail = task.get("result") or task.get("reason") or (task.get("blocked") or {}).get("reason") or ""
        thread = f"{labels.get(THREAD)} on {labels.get(BOX)}" if labels.get(THREAD) else ""
        rows.append({"id": message.get("id"), "channel": message.get("channel"), "state": state, "task": first_line(message.get("text", ""), 70),
                     "thread": thread, "detail": first_line(str(detail), 100)})
    for line in logins.warnings(cfg):  # on stderr, so --json stays one document
        print(line, file=sys.stderr)
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    if not rows:
        print("No open tasks." if not args.all else "No tasks.")
        return 0
    for row in rows:
        print(f"{row['state']:<12} {row['channel']:<20} {row['task']}")
        print(f"{'':12} {row['id']}" + (f"  · T3 {row['thread']}" if row["thread"] else ""))
        if row["detail"]:
            print(f"{'':12} {row['detail']}")
    return 0


RESULT_HEADER = "Result from T3 thread"
OPEN = ("waiting", "ready", "claimed", "blocked")
LEASE_GRACE_S = 120
SPAN = {"min": 60, "h": 3600, "d": 86400, "w": 7 * 86400}


def parse_time(text: str, now: float) -> float:
    """`--since` as an epoch: a span back from now (`90min`, `6h`, `2d`, `1w`) or an ISO date or time (UTC when it has
    no offset). No bare `m`: `jass recall --since` reads it as months."""
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(min|h|d|w)", text.strip())
    if match:
        return now - float(match.group(1)) * SPAN[match.group(2)]
    try:
        when = dt.datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        raise BoardError(f"Cannot read --since {text!r}. Use a span like 90min, 6h, 2d, 1w or a time like 2026-11-25T06:00Z.")
    return (when if when.tzinfo else when.replace(tzinfo=dt.timezone.utc)).timestamp()


def last_activity(item: dict) -> float:
    """When the task last changed as far as the listing shows: its newest reply, its edit or its creation."""
    message = item.get("message", item)
    stamps = [message.get("createdAt"), message.get("editedAt"), (item.get("last") or {}).get("createdAt")]
    return max([e for e in (epoch(s) for s in stamps if s) if e is not None] or [0.0])


def settled(item: dict, read) -> tuple[float, str]:
    """When a completed or failed task settled, and the worker's result reply ('' when there is none).

    The listing has no settle time. The worker posts a reply (the result, a timebox or a start failure) right before it
    completes or fails a task, so its newest reply dates the settle; a later reply from someone else does not. A task
    settled by hand, with no worker reply, falls back to its newest activity."""
    last = item.get("last") or {}
    if is_worker(last):
        replies = [last]
    else:
        try:
            replies = read(item.get("message", item)["id"]).get("replies")
        except BoardError:
            replies = []
        replies = [m for m in replies if is_worker(m) and not m.get("deleted")] if isinstance(replies, list) else []
    results = [m for m in replies if str(m.get("text", "")).startswith(RESULT_HEADER)]
    when = epoch(replies[-1].get("createdAt")) if replies else None
    return (when if when is not None else last_activity(item)), (results[-1]["text"] if results else "")


def report_rows(items: list[dict], since: float, now: float, stale_s: float, read, channel: str = "") -> list[dict]:
    """Tasks settled since `since` (`done`, `failed`) and open tasks that wait for a person now (`stuck`), whenever they
    started: blocked, waiting for an answer or a check in T3, claimed past the end of a lease nobody renewed (its worker
    or VM is gone), ready with no worker for `stale_s`, or waiting for a task that failed or was canceled (a failed need
    never completes until someone reopens it). `items` must hold every channel's tasks, since a need can be in another
    project; `channel` limits the rows."""
    states = {(i.get("message", i)).get("id"): ((i.get("message", i)).get("task") or {}).get("state", "") for i in items}
    changed = {(i.get("message", i)).get("id"): last_activity(i) for i in items}
    rows = []
    for item in items:
        message = item.get("message", item)
        if channel and message.get("channel") != channel:
            continue
        task = message.get("task") or {}
        labels = message.get("labels") or {}
        state, when = task.get("state", ""), last_activity(item)
        kind, why, result = "", "", ""
        if state in ("completed", "failed") and when >= since:  # a task settles no later than its newest activity
            when, result = settled(item, read)
            if when >= since:
                kind, why = ("done", task.get("result")) if state == "completed" else ("failed", task.get("reason"))
        elif state in OPEN:
            dead = [n for n in task.get("needs") or [] if states.get(n) in ("failed", "canceled")]
            until = epoch((task.get("claim") or {}).get("until") or "")
            if state == "blocked":
                kind, why = "stuck", "blocked: " + str((task.get("blocked") or {}).get("reason") or "no reason given")
            elif labels.get(WAITING) == "answer":
                kind, why = "stuck", "waiting for an answer in T3"
            elif labels.get(WAITING):
                kind, why = "stuck", "no progress: check its T3 thread"
            elif state == "claimed" and until and now - until >= LEASE_GRACE_S:
                # The worker renews every third of a lease, so a lease that ran out means its worker or VM stopped.
                kind, why = "stuck", f"claimed, but its lease ran out {int((now - until) // 60)} min ago: its worker is gone"
            elif state == "waiting" and dead:
                kind, why = "stuck", f"waits for {', '.join(dead)}, which {'failed or was canceled' if len(dead) == 1 else 'failed or were canceled'}"
            elif state == "ready":
                # A task becomes ready when its last need completes, which leaves no trace on the task itself.
                ready = max([when] + [changed.get(n, 0.0) for n in task.get("needs") or []])
                if now - ready >= stale_s:
                    kind, why = "stuck", f"ready for {int((now - ready) // 60)} min; no worker took it"
        if not kind:
            continue
        rows.append({"kind": kind, "id": message.get("id"), "channel": message.get("channel"), "task": first_line(message.get("text", ""), 70),
                     "detail": first_line(str(why or ""), 160), "box": labels.get(BOX, ""), "thread": labels.get(THREAD, ""),
                     "prs": list(dict.fromkeys(PR_URL.findall(result))),
                     "when": dt.datetime.fromtimestamp(when, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if when else ""})
    order = {"failed": 0, "stuck": 1, "done": 2}
    return sorted(rows, key=lambda r: (order[r["kind"]], r["when"]))


def report(cfg: dict, args, board: Board | None = None, now: float | None = None) -> int:
    """Board tasks settled since a time and those stuck now, each with its box, T3 thread and PRs: the summary an
    owner (or a scheduled watch thread) reads instead of every box's T3 sidebar."""
    s = settings(cfg)
    prefix = s.get("channel", "build").rstrip("/")
    board = board or Board(args.as_profile)
    now = time.time() if now is None else now
    since = parse_time(args.since, now)
    items = board.tasks(f"{prefix}/", "all")  # every channel: a task's needs can be in another project
    rows = report_rows(items, since, now, float(args.stale_minutes) * 60, board.read, f"{prefix}/{args.project}" if args.project else "")
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    counts = {kind: sum(r["kind"] == kind for r in rows) for kind in ("done", "failed", "stuck")}
    stamp = dt.datetime.fromtimestamp(since, dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    print(f"Board since {stamp}: {counts['done']} done, {counts['failed']} failed, {counts['stuck']} stuck now")
    for row in rows:
        print(f"\n{row['kind']:<7} {row['channel']}  {row['task']}")
        print(f"{'':7} {row['id']}" + (f"  · {row['box']} {row['thread']}" if row["thread"] else "") + (f"  · {row['when']}" if row["when"] else ""))
        if row["detail"]:
            print(f"{'':7} {row['detail']}")
        for url in row["prs"]:
            print(f"{'':7} {url}")
    return 0


# `@vercel/board inspect` is the only visual view of a board: a local server that acts as the signed-in user.
# Pinned, because npx runs whatever it downloads; bump it after checking the new version's `inspect --help`.
INSPECT_PACKAGE = "@vercel/board@0.53.0"
INSPECT_PORT = 4747


def board_url(profile: str = "lead") -> str:
    """The board `vercel board` uses, so `inspect` needs no team name."""
    rc, data, raw = Board(profile).run("whoami", timeout=60)
    url = data.get("board") if isinstance(data, dict) else None
    url = url.strip() if isinstance(url, str) else ""
    if rc != 0 or not url.startswith(("https://", "http://")):
        raise BoardError(f"`vercel board whoami` gave no board ({Board.reason(data, raw)}). Run `vercel login`, then check `vercel board whoami`.")
    return url


def open_board(cfg: dict, args, env: dict | None = None) -> int:
    """Run `@vercel/board inspect` in the foreground, against this box's board, until Ctrl-C.
    It listens on 127.0.0.1 only. Over SSH it opens no browser and prints the tunnel to use instead:
    `--allow-host` would let anyone who reaches that host act as the owner."""
    env = os.environ if env is None else env
    url = board_url()
    remote = bool(env.get("SSH_CONNECTION"))
    port = args.port or (INSPECT_PORT if remote else None)
    command = ["npx", "--yes", INSPECT_PACKAGE, "inspect", "--url", url]
    if port:
        command += ["--port", str(port)]
    if args.no_open or remote:
        command.append("--no-open")
    if remote:
        print(f"Over SSH: no browser here. On your computer run `ssh -N -L {port}:127.0.0.1:{port} <this box>`, "
              f"then open http://127.0.0.1:{port}", file=sys.stderr)
    try:
        return subprocess.call(command)
    except OSError as error:
        raise BoardError(f"Cannot run npx ({error}). Install Node.js, which brings npx.")
    except KeyboardInterrupt:
        return 0
