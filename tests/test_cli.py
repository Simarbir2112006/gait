import unittest
from unittest import mock

import gait
from tests.test_privacy import run


class Cli(unittest.TestCase):
    def test_version_and_help(self):
        self.assertEqual(run("--version")[0], 0)
        code, text = run("--help")
        self.assertEqual(code, 0)
        self.assertIn("--compare", text)

    def test_demo_is_labelled_and_fits_a_narrow_terminal(self):
        with mock.patch.object(gait, "width", return_value=40):
            for argv in (["--demo"], ["--demo", "--compare"]):
                code, text = run(*argv)
                self.assertEqual(code, 0)
                self.assertIn("DEMO", text)
                self.assertTrue(text.isascii())
                body = text.split("PRIVACY")[0]
                self.assertLessEqual(max(map(len, body.splitlines())), 44)

    def test_date_ranges(self):
        nowhere = ["--config-dir", "no-such-dir"]
        good = run(*nowhere, "--periods", "2026-01-01:2026-01-07", "2026-01-08:2026-01-14")
        self.assertEqual(good[0], 1)
        for bad in (["2026-01-01:2026-01-09", "2026-01-08:2026-01-14"],
                    ["2026-01-09:2026-01-01", "2026-02-01:2026-02-02"],
                    ["2026-01-08:2026-01-14", "2026-01-01:2026-01-07"]):
            self.assertEqual(run("--periods", *bad)[0], 2)

    def test_errors_name_the_option_not_the_value(self):
        self.assertIn("invalid value for --days", run("--days", "secretvalue")[1])
        self.assertNotIn("secretvalue", run("--days", "secretvalue")[1])
        self.assertEqual(run("--demo", "--days", "1")[0], 2)

    def test_old_python_is_refused(self):
        with mock.patch.object(gait.sys, "version_info", (3, 10, 0)):
            self.assertEqual(run("--demo")[0], 2)

    def test_periods_reject_other_date_options(self):
        periods = ["--periods", "2026-01-01:2026-01-07", "2026-01-08:2026-01-14"]
        for extra in (["--days", "3"], ["--compare"], ["--until", "2026-02-01"]):
            code, text = run(*periods, *extra)
            self.assertEqual(code, 2)
            self.assertIn("cannot be combined", text)

    def test_bad_numbers(self):
        for argv in (["--days", "0"], ["--days", "x"], ["--until", "5000-01-01"]):
            self.assertEqual(run(*argv)[0], 2)


if __name__ == "__main__":
    unittest.main()
