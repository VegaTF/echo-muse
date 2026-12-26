import unittest
from datetime import time

from echo_muse.policy import in_quiet_hours, parse_quiet_hours


class QuietHoursTest(unittest.TestCase):
    def test_overnight_range(self):
        quiet = parse_quiet_hours("23:00-08:00")
        self.assertTrue(in_quiet_hours(quiet, time(23, 30)))
        self.assertTrue(in_quiet_hours(quiet, time(3, 0)))
        self.assertFalse(in_quiet_hours(quiet, time(8, 0)))
        self.assertFalse(in_quiet_hours(quiet, time(15, 0)))

    def test_daytime_range_and_none(self):
        quiet = parse_quiet_hours("14:00-16:00")
        self.assertTrue(in_quiet_hours(quiet, time(15, 0)))
        self.assertFalse(in_quiet_hours(quiet, time(17, 0)))
        self.assertFalse(in_quiet_hours(parse_quiet_hours(""), time(3, 0)))

    def test_bad_value(self):
        with self.assertRaises(ValueError):
            parse_quiet_hours("23-8")


if __name__ == "__main__":
    unittest.main()
