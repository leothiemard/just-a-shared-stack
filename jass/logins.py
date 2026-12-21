"""Sign-ins that are about to run out on this box: Claude Code's login and the Boat keys that wake cloud VMs.

An expired login fails every board task and thread that needs it, and an expired Boat key leaves `-boat` tasks waiting
with no VM to take them. Both print their end date in advance, so `jass board status` and `jass night check` say it a
week ahead. Each reader returns [] when its tool is missing, does not answer or gives no date.
"""

from __future__ import annotations

import datetime as dt
import json
import time
from concurrent.futures import ThreadPoolExecutor

from jass.night import probe

WARN_DAYS = 7


def epoch(text) -> float | None:
    try:
        return dt.datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def parse(text: str) -> dict:
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def claude() -> list[dict]:
    """Claude Code's own login. A box that runs on a token instead has no `loginExpiresAt`."""
    ends = epoch(parse(probe.run("claude", "auth", "status")).get("loginExpiresAt"))
    return [{"name": "Claude login", "ends": ends, "worst": "fail", "fix": "sign in again on this box: claude auth login"}] if ends else []


def boat(cfg: dict) -> list[dict]:
    """The account's Boat keys, on a box with a VM pool. A key restricted to its VMs may not list them, so the answer can
    be empty on the box that uses the key; a box with a browser sign-in sees every key, the other boxes' included."""
    scale = cfg.get("scale") or {}
    if not scale.get("pool"):
        return []
    keys = parse(probe.run(scale.get("boat") or "boat", "api-key", "list", "--json")).get("apiKeys")
    return [{"name": f"Boat key {key.get('name') or key.get('id')}", "ends": epoch(key.get("expiresAt")), "worst": "warn",
             "fix": "make a new key from a browser sign-in (boat login), then sign in with it on the box that uses this one"}
            for key in keys or [] if isinstance(key, dict) and not key.get("neverExpires") and epoch(key.get("expiresAt"))]


def collect(cfg: dict) -> list[dict]:
    with ThreadPoolExecutor(2) as pool:
        parts = [pool.submit(claude), pool.submit(boat, cfg)]
        return [login for part in parts for login in part.result()]


def rows(logins: list[dict], hours: float = 0, now: float | None = None) -> list[tuple]:
    """(status, check, detail) for each login: its `worst` status when it ends within `hours` or has ended, `warn` within
    a week. A Boat key is a `warn` at worst: without it no VM wakes, but the threads on this box go on. One that ended
    more than a week ago is a key nobody uses any more, so it is left out."""
    now = time.time() if now is None else now
    out = []
    for login in logins:
        left = (login["ends"] - now) / 3600
        if left < -WARN_DAYS * 24 and login["worst"] == "warn":
            continue
        when = dt.datetime.fromtimestamp(login["ends"], dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        if left <= 0:
            out.append((login["worst"], "login", f"{login['name']} ended {when}; {login['fix']}"))
        elif left <= max(hours, WARN_DAYS * 24):
            span = f"{left / 24:.0f} days" if left >= 48 else f"{left:.0f} h"
            out.append((login["worst"] if left <= hours else "warn", "login", f"{login['name']} ends in {span} ({when}); {login['fix']}"))
        else:
            out.append(("ok", "login", f"{login['name']} lasts until {when}"))
    return out


def warnings(cfg: dict, now: float | None = None) -> list[str]:
    """The lines `jass board status` adds: nothing while every login has more than a week left."""
    return [f"warning: {detail}" for status, _, detail in rows(collect(cfg), now=now) if status != "ok"]
