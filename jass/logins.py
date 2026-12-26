"""Claude Code's login on this box, when it is about to run out.

An expired login fails every thread that needs it. It prints its end date in advance, so `jass night check` says it a
week ahead. The reader returns [] when the tool is missing, does not answer or gives no date.
"""

from __future__ import annotations

import datetime as dt
import json
import time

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
    return [{"name": "Claude login", "ends": ends, "fix": "sign in again on this box: claude auth login"}] if ends else []


def collect() -> list[dict]:
    return claude()


def rows(logins: list[dict], hours: float = 0, now: float | None = None) -> list[tuple]:
    """(status, check, detail) for each login: `fail` when it ends within `hours` or has ended, `warn` within a week."""
    now = time.time() if now is None else now
    out = []
    for login in logins:
        left = (login["ends"] - now) / 3600
        when = dt.datetime.fromtimestamp(login["ends"], dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        if left <= 0:
            out.append(("fail", "login", f"{login['name']} ended {when}; {login['fix']}"))
        elif left <= max(hours, WARN_DAYS * 24):
            span = f"{left / 24:.0f} days" if left >= 48 else f"{left:.0f} h"
            out.append(("fail" if left <= hours else "warn", "login", f"{login['name']} ends in {span} ({when}); {login['fix']}"))
        else:
            out.append(("ok", "login", f"{login['name']} lasts until {when}"))
    return out
