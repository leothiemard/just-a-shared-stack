"""`jass heavy -- <command>`: run heavy commands a few at a time on this box (one on a small box), under a memory cap.

On a small box shared by several agents, a build or test suite that outgrows memory gets the whole agent
killed, with every background job it had. Wrapped here, the overrun kills only the command: on Linux
with a systemd user manager it runs in its own scope (its own cgroup) with `MemoryMax`, and everywhere a
box-wide lock per slot makes the next heavy command wait its turn.

The lock is held by this wrapper, not by the command: if the wrapper is killed, the lock is free even
when the command lives on. Handing the lock to the command would let one leftover server block every
later heavy command, which is worse.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from jass import paths
from jass.night import probe

MIN_CAP_MB = 2000
POLL_SECONDS = 0.5
INSIDE = "JASS_HEAVY"  # set for the command, so a nested `jass heavy` runs straight through


def cap_mb(cfg: dict, asked: int | None = None) -> int:
    """The cap in MB: `--mem`, else `night.heavy_mb` of the box config, else a quarter of memory. 0 is no cap."""
    if asked is not None:
        return asked
    configured = cfg.get("night", {}).get("heavy_mb")
    if configured is not None:
        return int(configured)
    total = probe.memory().get("total_mb", 0)
    return max(MIN_CAP_MB, total // 4) if total else 0  # the same default `jass night check` budgets for


def slots(cfg: dict, total_mb: int | None = None) -> int:
    """How many heavy commands may run together: `night.heavy_slots` of the box config, else one per 4 cores and 16 GB, at least one."""
    configured = cfg.get("night", {}).get("heavy_slots")
    if configured is not None:
        return max(1, int(configured))
    total = probe.memory().get("total_mb", 0) if total_mb is None else total_mb
    return max(1, min((os.cpu_count() or 1) // 4, total // 16000))


def lock_path(slot: int) -> Path:
    """Slot 0 keeps the name older versions lock, so both queue together on a box with one slot."""
    return paths.cache_dir() / ("heavy.lock" if slot == 0 else f"heavy-{slot}.lock")


def take_slot(count: int) -> paths.Lock:
    """A held lock on the first free slot. Polls when all are taken: flock cannot wait for whichever of several frees first."""
    waiting = False
    while True:
        for slot in range(count):
            lock = paths.Lock(lock_path(slot))
            if lock.__enter__():
                return lock
        if not waiting:
            running = "another heavy command is" if count == 1 else f"{count} heavy commands are"
            print(f"jass heavy: {running} running on this box; waiting for a turn.", file=sys.stderr, flush=True)
            waiting = True
        time.sleep(POLL_SECONDS)


def can_scope() -> bool:
    """Whether a systemd user manager can be asked for a scope from here."""
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    return (sys.platform.startswith("linux") and bool(shutil.which("systemd-run")) and bool(runtime)
            and any((Path(runtime) / name).exists() for name in ("bus", "systemd/private")))


def wrap(command: list[str], mb: int, unit: str) -> list[str]:
    """`command` inside the capped scope `unit`. Swap is denied to it, so an overrun ends the command instead of stalling the box."""
    if not unit or mb <= 0:
        return command
    return ["systemd-run", "--user", "--scope", "--quiet", f"--unit={unit}", "-p", f"MemoryMax={mb}M", "-p", "MemorySwapMax=0", "--", *command]


def hit_cap(unit: str, tries: int = 5) -> bool:
    """Whether the kernel killed a process of the scope at its cap. systemd keeps such a scope, as failed, until it is reset."""
    for attempt in range(tries):
        shown = probe.run("systemctl", "--user", "show", f"{unit}.scope", "-p", "Result", "-p", "ActiveState")
        if "Result=oom-kill" in shown:
            probe.run("systemctl", "--user", "reset-failed", f"{unit}.scope")
            return True
        if not shown or "ActiveState=inactive" in shown:
            return False
        if attempt + 1 < tries:
            time.sleep(0.2)  # the scope is still closing; its result may not be recorded yet
    return False


def run(cfg: dict, command: list[str], asked_mb: int | None = None) -> int:
    if not shutil.which(command[0]):
        print(f"jass heavy: cannot run {command[0]}: not found or not executable", file=sys.stderr)
        return 127
    if os.environ.get(INSIDE):  # a script under `jass heavy` that calls it again would wait on its own lock for ever
        return subprocess.call(command)
    mb = cap_mb(cfg, asked_mb)
    unit = f"jass-heavy-{os.getpid()}-{int(time.time())}" if can_scope() else ""
    argv = wrap(command, mb, unit)
    lock = take_slot(slots(cfg))
    try:
        try:
            child = subprocess.Popen(argv, env={**os.environ, INSIDE: "1"})
        except OSError as error:
            print(f"jass heavy: cannot run {command[0]}: {error}", file=sys.stderr)
            return 127
        previous = {sig: signal.signal(sig, lambda number, _frame: child.send_signal(number)) for sig in (signal.SIGTERM, signal.SIGINT)}
        try:
            code = child.wait()
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
    finally:
        lock.__exit__(None, None, None)
    code = code if code >= 0 else 128 - code
    if argv is not command and hit_cap(unit, 5 if code else 1):  # also after a success, so no failed scope is left behind
        print(f"jass heavy: a process of this command was killed at the {mb} MB memory cap (exit {code}), so "
              + ("a failure reported above may be only that. " if code else "its result may be incomplete. ")
              + "Lower the worker count or split the command; raise the cap with --mem only if the box has room.", file=sys.stderr)
    return code
