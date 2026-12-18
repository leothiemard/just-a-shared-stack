"""T3 Code's store, `~/.t3/userdata/statev2.sqlite`, read strictly read-only.

The tables are internal to T3 Code and change often. Readers open the store through a
`mode=ro` URI and never checkpoint or write. `sessions.t3_store` in the box config
overrides the path. `jass night` reads thread states through `connect` (see
`jass.night.t3state`); this module reads the projects for the box card and the
delegate counts for `jass sessions stats --by delegate-model`.
"""

from __future__ import annotations

import contextlib
import sqlite3
from pathlib import Path

from jass import JassError, paths

T = "orchestration_v2_projection_"


def default_store() -> Path:
    return paths.home() / ".t3" / "userdata" / "statev2.sqlite"


def project_key(workspace_root: str) -> str:
    """The lore project for a T3 workspace: its basename; anything under a `scratch` folder is `scratch`."""
    root = Path(workspace_root or "")
    if "scratch" in root.parts:
        return "scratch"
    return root.name or "no-project"


def connect(store: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"{store.resolve().as_uri()}?mode=ro", uri=True)
    conn.execute("PRAGMA query_only = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


class T3Store:
    def __init__(self, store: str = "") -> None:
        self.store = paths.expand(store) if store else default_store()

    def projects(self) -> list[tuple[str, str]]:
        """`(name, path)` of each live T3 project, for the box card; empty when the store is missing or unreadable."""
        if not self.store.is_file():
            return []
        try:
            with contextlib.closing(connect(self.store)) as conn:
                rows = conn.execute("SELECT title, workspace_root FROM projection_projects WHERE deleted_at IS NULL ORDER BY title").fetchall()
        except sqlite3.Error:
            return []
        return [(title or project_key(root), root) for title, root in rows if root]

    def delegate_stats(self, since: str = "") -> list[dict]:
        """Count app-owned starts and average elapsed minutes for timed completions.
        A missing table or column fails as a `JassError`."""
        try:
            with contextlib.closing(connect(self.store)) as conn:
                rows = conn.execute(
                    "WITH delegates AS ("
                    " SELECT coalesce(nullif(trim(CAST(json_extract(payload_json, '$.model') AS TEXT)), ''), '(unknown)') AS model,"
                    " status, CASE WHEN status = 'completed'"
                    " THEN (julianday(completed_at) - julianday(started_at)) * 1440 END AS minutes"
                    f" FROM {T}subagents WHERE origin = 'app_owned'"
                    " AND (? = '' OR julianday(started_at) >= julianday(?))"
                    ") SELECT model, count(*), count(CASE WHEN status = 'completed' THEN 1 END),"
                    " count(CASE WHEN minutes >= 0 THEN 1 END), round(avg(CASE WHEN minutes >= 0 THEN minutes END), 2)"
                    " FROM delegates GROUP BY model ORDER BY count(*) DESC, model",
                    (since, since),
                ).fetchall()
        except sqlite3.Error as error:
            raise JassError(f"Cannot read T3 delegate stats from {paths.tilde(self.store)}: {error}") from error
        return [
            {"model": model, "delegates": count, "completed": completed, "timed": timed, "avg_minutes": avg_minutes}
            for model, count, completed, timed, avg_minutes in rows
        ]


def delegate_stats_table(groups: list[dict]) -> str:
    if not groups:
        return "No T3 delegates in this period."
    width = max(5, max(len(g["model"]) for g in groups))
    lines = [f"{'model':<{width}} {'delegates':>9} {'share':>6} {'completed':>9} {'timed':>6} {'avg min':>7}"]
    total = sum(g["delegates"] for g in groups)
    for g in groups:
        minutes = "-" if g["avg_minutes"] is None else f"{g['avg_minutes']:.2f}"
        lines.append(f"{g['model']:<{width}} {g['delegates']:>9} {g['delegates'] / total:>6.1%}"
                     f" {g['completed']:>9} {g['timed']:>6} {minutes:>7}")
    return "\n".join(lines)
