import hashlib
import json

import t3fixture
from jasshelp import Sandbox

from jass.sessions import t3


class T3StoreTests(Sandbox):
    def setUp(self):
        super().setUp()
        self.store_path = self.base / "t3 data" / "statev2.sqlite"
        self.store_path.parent.mkdir()
        self.store = t3fixture.standard(self.store_path)
        self.lore = self.new_box()
        self.set_sessions(t3_store=str(self.store_path))

    def set_sessions(self, **values):
        path = self.home / ".config" / "jass" / "box.json"
        cfg = json.loads(path.read_text())
        cfg.setdefault("sessions", {}).update(values)
        path.write_text(json.dumps(cfg))

    def test_store_is_never_written(self):
        before = (hashlib.sha256(self.store_path.read_bytes()).hexdigest(), self.store_path.stat().st_mtime_ns)
        self.ok("sync")
        self.ok("sessions", "stats", "--by", "delegate-model")
        after = (hashlib.sha256(self.store_path.read_bytes()).hexdigest(), self.store_path.stat().st_mtime_ns)
        self.assertEqual(before, after)
        self.assertEqual(sorted(p.name for p in self.store_path.parent.iterdir()), ["environment-id", "statev2.sqlite"])

    def test_an_unreadable_store_leaves_the_box_card_without_projects(self):
        self.store.drop_column("projection_projects", "workspace_root")
        self.ok("sync")
        self.assertIn("_No T3 Code projects on this box yet._", (self.lore / "Boxes" / "mac.md").read_text())

    def test_missing_store_and_default_path(self):
        self.set_sessions(t3_store="")
        store = t3.T3Store()
        self.assertEqual(store.store, self.home / ".t3" / "userdata" / "statev2.sqlite")
        self.assertEqual(store.projects(), [])
        self.ok("sync")
        code, _, error = self.jass("sessions", "stats", "--by", "delegate-model")
        self.assertEqual(code, 1)
        self.assertIn("Cannot read T3 delegate stats from ~/.t3/userdata/statev2.sqlite", error)

    def test_projects_for_the_box_card(self):
        self.assertEqual(t3.T3Store(str(self.store_path)).projects(),
                         [("Example App", "/work/example-app"), ("No project", "/home/someone/.t3/scratch")])
        self.ok("sync")
        card = (self.lore / "Boxes" / "mac.md").read_text()
        self.assertIn("| Example App | /work/example-app |", card)
        self.assertNotIn("old-thing", card)

    def test_delegate_stats_read_t3_directly(self):
        # An old attempt and a native child are outside this report's scope.
        self.store.subagent("parent", "child", "app_owned", model="fast", started="2000-01-01T23:59:00Z")
        self.store.subagent("parent", "child", "provider_native", model="fast")
        start = "2000-01-02T00:00:00Z"
        for status, finish in [
            ("completed", "2000-01-02T00:01:00Z"),
            ("completed", "2000-01-02T00:02:00Z"),
            ("completed", None),
            ("completed", "2000-01-01T23:59:59Z"),
            ("failed", "2000-01-02T00:15:00Z"),
            ("running", None),
        ]:
            self.store.subagent("parent", "child", "app_owned", status, model="fast", started=start, completed=finish)
        self.store.subagent("parent", "child", "app_owned", "running", model="", started=start)

        args = ("sessions", "stats", "--by", "delegate-model", "--since", "2000-01-02")
        groups = json.loads(self.ok(*args, "--json"))
        self.assertEqual(groups[0], {"model": "fast", "delegates": 6, "completed": 4, "timed": 2, "avg_minutes": 1.5})
        self.assertIn({"model": "(unknown)", "delegates": 1, "completed": 0, "timed": 0, "avg_minutes": None}, groups)
        self.assertRegex(self.ok(*args), r"fast\s+6\s+[\d.]+%\s+4\s+2\s+1\.50")
        self.assertEqual(self.ok("sessions", "stats", "--by", "delegate-model", "--since", "9999-01-01").strip(),
                         "No T3 delegates in this period.")

    def test_delegate_stats_edge_rows(self):
        # Offsets compare in UTC; odd model values group as unknown or as text; no --since keeps unstarted rows.
        self.store.subagent("parent", "child", "app_owned", model="x", started="2000-01-02T00:30:00+02:00")
        self.store.subagent("parent", "child", "app_owned", model="x", started="2000-01-01T23:30:00-02:00")
        self.store.subagent("parent", "child", "app_owned", "running", model="   ", started="2000-01-02T00:00:00Z")
        with self.store.db() as conn:
            conn.execute(f"INSERT INTO {t3.T}subagents VALUES ('sa-null', 'parent', 'child', 'app_owned', 'running', NULL, NULL, ?)",
                         (json.dumps({"model": 123}),))
        since = json.loads(self.ok("sessions", "stats", "--by", "delegate-model", "--since", "2000-01-02", "--json"))
        counts = lambda groups: {g["model"]: g["delegates"] for g in groups if g["model"] != "model-b"}  # fixture rows
        self.assertEqual(counts(since), {"x": 1, "(unknown)": 1})
        every = json.loads(self.ok("sessions", "stats", "--by", "delegate-model", "--json"))
        self.assertEqual(counts(every), {"x": 2, "(unknown)": 1, "123": 1})
        self.assertIn("123", self.ok("sessions", "stats", "--by", "delegate-model"))

    def test_delegate_stats_report_schema_drift(self):
        self.store.drop_column(f"{t3.T}subagents", "completed_at")
        code, _, error = self.jass("sessions", "stats", "--by", "delegate-model")
        self.assertEqual(code, 1)
        self.assertIn("Cannot read T3 delegate stats", error)
        self.assertIn("completed_at", error)

    def test_a_config_with_the_old_export_keys_still_loads(self):
        path = self.home / ".config" / "jass" / "box.json"
        cfg = json.loads(path.read_text())
        cfg["sessions"].update({"export": True, "sources": ["t3", "claude"], "idle_minutes": 30, "exclude_projects": ["x"],
                                "exclude_title_patterns": ["^probe"], "exclude_prompt_prefixes": ["You are a worker"]})
        path.write_text(json.dumps(cfg))
        from jass import config

        self.assertEqual(config.load()["sessions"]["t3_store"], str(self.store_path))
        self.ok("sync")
        self.assertIn("| Example App | /work/example-app |", (self.lore / "Boxes" / "mac.md").read_text())
        self.ok("sessions", "stats", "--by", "delegate-model")
        self.assertNotIn("sessions", self.jass("doctor")[1].split("Context budget")[0])
