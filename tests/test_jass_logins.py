import datetime as dt
import json
import unittest
from unittest import mock

import jasshelp  # noqa: F401  (puts the stack on sys.path)

from jass import logins

NOW = 1_800_000_000.0


def iso(seconds):
    return dt.datetime.fromtimestamp(seconds, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def answers(text):
    """`probe.run` answering `text`; '' is what it returns for a missing, failing or hung command."""
    return mock.patch.object(logins.probe, "run", return_value=text)


def login(days, name="Claude login"):
    return {"name": name, "ends": NOW + days * 86400, "fix": "sign in"}


class ReadTests(unittest.TestCase):
    def test_claude_login_date(self):
        with answers(json.dumps({"loggedIn": True, "loginExpiresAt": iso(NOW)})):
            self.assertEqual([(l["name"], l["ends"]) for l in logins.claude()], [("Claude login", NOW)])

    def test_no_answer_or_no_date_is_no_login(self):
        for text in ("", "not json", "[]", '{"loggedIn": false}', '{"loginExpiresAt": null}', '{"loginExpiresAt": "soon"}'):
            with self.subTest(text), answers(text):
                self.assertEqual(logins.collect(), [])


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


if __name__ == "__main__":
    unittest.main()
