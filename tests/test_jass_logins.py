import contextlib
import datetime as dt
import io
import json
import unittest
from unittest import mock

import jasshelp  # noqa: F401  (puts the stack on sys.path)

from jass import board, cli, logins

NOW = 1_800_000_000.0
POOL = {"scale": {"pool": [{"id": "bx_1"}], "boat": "/opt/boat"}}


def iso(seconds):
    return dt.datetime.fromtimestamp(seconds, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def answers(claude="", boat=""):
    """`probe.run` with a fixed answer per tool; '' is what it returns for a missing, failing or hung command."""
    return mock.patch.object(logins.probe, "run", side_effect=lambda *argv, **_: claude if argv[0] == "claude" else boat)


def login(days, worst="fail", name="Claude login"):
    return {"name": name, "ends": NOW + days * 86400, "worst": worst, "fix": "sign in"}


class ReadTests(unittest.TestCase):
    def test_claude_login_date(self):
        with answers(json.dumps({"loggedIn": True, "loginExpiresAt": iso(NOW)})):
            self.assertEqual([(l["name"], l["ends"]) for l in logins.claude()], [("Claude login", NOW)])

    def test_no_answer_or_no_date_is_no_login(self):
        for text in ("", "not json", "[]", '{"loggedIn": false}', '{"loginExpiresAt": null}', '{"loginExpiresAt": "soon"}'):
            with self.subTest(text), answers(text, text):
                self.assertEqual(logins.collect(POOL), [])

    def test_boat_keys_are_read_only_on_a_box_with_a_pool(self):
        keys = {"apiKeys": [{"name": "scaler", "expiresAt": iso(NOW)}, {"name": "forever", "neverExpires": True, "expiresAt": None},
                            {"name": "undated"}, "odd"]}
        with answers(boat=json.dumps(keys)) as run:
            self.assertEqual([(l["name"], l["ends"]) for l in logins.collect(POOL)], [("Boat key scaler", NOW)])
            self.assertIn(mock.call("/opt/boat", "api-key", "list", "--json"), run.call_args_list)
        with answers(boat=json.dumps(keys)) as run:
            self.assertEqual(logins.collect({}), [])
            self.assertEqual([call.args[0] for call in run.call_args_list], ["claude"])

    def test_an_error_answer_from_boat_is_no_key(self):
        with answers(boat='{"code":"api_key_expired","error":"This API key has expired.","status":403}'):
            self.assertEqual(logins.boat(POOL), [])


class RowTests(unittest.TestCase):
    def status(self, item, hours=0):
        return [status for status, _, _ in logins.rows([item], hours, NOW)]

    def test_a_week_ahead_warns(self):
        self.assertEqual(self.status(login(7.1)), ["ok"])
        self.assertEqual(self.status(login(6.9)), ["warn"])
        self.assertEqual(self.status(login(-0.1)), ["fail"])
        self.assertIn("ends in 3 days", logins.rows([login(3)], now=NOW)[0][2])
        self.assertIn("ends in 24 h", logins.rows([login(1)], now=NOW)[0][2])

    def test_a_login_that_ends_during_the_night_fails(self):
        self.assertEqual(self.status(login(0.25), hours=8), ["fail"])
        self.assertEqual(self.status(login(0.5), hours=8), ["warn"])
        self.assertEqual(self.status(login(9), hours=240), ["fail"])  # a run longer than the warning window

    def test_a_boat_key_warns_at_worst_and_an_old_one_is_left_out(self):
        self.assertEqual(self.status(login(0.25, "warn"), hours=8), ["warn"])
        self.assertEqual(self.status(login(-2, "warn")), ["warn"])
        self.assertEqual(self.status(login(-8, "warn")), [])
        self.assertEqual(self.status(login(-8)), ["fail"])


class StatusTests(unittest.TestCase):
    def status(self, ends, *flags):
        out, err = io.StringIO(), io.StringIO()
        args = cli.parse(["board", "status", *flags])
        with mock.patch.object(board.Board, "tasks", return_value=[]), mock.patch.object(logins, "collect", return_value=ends), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(board.status({"board": {"channel": "build"}}, args), 0)
        return out.getvalue(), err.getvalue()

    def test_board_status_warns_beside_its_output(self):
        soon = [{"name": "Claude login", "ends": logins.time.time() + 3 * 86400 + 60, "worst": "fail", "fix": "claude auth login"}]
        out, err = self.status(soon)
        self.assertEqual(out, "No open tasks.\n")
        self.assertRegex(err, r"^warning: Claude login ends in 3 days \(.* UTC\); claude auth login\n$")
        out, err = self.status(soon, "--json")
        self.assertEqual(json.loads(out), [])
        self.assertIn("warning: Claude login", err)

    def test_board_status_is_quiet_with_time_left(self):
        self.assertEqual(self.status([{"name": "Claude login", "ends": logins.time.time() + 20 * 86400, "worst": "fail", "fix": ""}])[1], "")


if __name__ == "__main__":
    unittest.main()
