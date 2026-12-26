import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from echo_muse.schedule import Alarms, parse_clock, parse_duration


class ParseTest(unittest.TestCase):
    def test_durations(self):
        self.assertEqual(parse_duration("10m"), 600)
        self.assertEqual(parse_duration("1h30m"), 5400)
        self.assertEqual(parse_duration("90s"), 90)
        self.assertEqual(parse_duration("2h"), 7200)
        self.assertEqual(parse_duration("45"), 45 * 60)  # a bare number is minutes, as people say it
        for bad in ("", "abc", "0m", "-5m", "30d"):
            with self.assertRaises(ValueError, msg=bad):
                parse_duration(bad)

    def test_clock_is_the_next_time_it_comes(self):
        now = datetime(2026, 12, 26, 22, 0)
        self.assertEqual(parse_clock("07:30", now), datetime(2026, 12, 27, 7, 30))
        self.assertEqual(parse_clock("23:15", now), datetime(2026, 12, 26, 23, 15))
        self.assertEqual(parse_clock("7", now), datetime(2026, 12, 27, 7, 0))
        for bad in ("25:00", "7:61", "mañana"):
            with self.assertRaises(ValueError, msg=bad):
                parse_clock(bad, now)


class AlarmsTest(unittest.TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "alarms.json"

    def test_due_ones_come_out_once(self):
        alarms = Alarms(self.path)
        pasta = alarms.add(1000.0, "pasta", "timer")
        alarms.add(2000.0, "levantarse", "alarm")
        self.assertEqual([a.label for a in alarms.due(1500.0)], ["pasta"])
        self.assertEqual(alarms.due(1500.0), [])
        self.assertEqual([a.label for a in alarms.pending()], ["levantarse"])
        self.assertNotEqual(pasta.id, "")

    def test_cancel_by_id_label_or_all(self):
        alarms = Alarms(self.path)
        first = alarms.add(1000.0, "pasta", "timer")
        alarms.add(1100.0, "huevos", "timer")
        alarms.add(1200.0, "", "alarm")
        self.assertEqual(alarms.cancel(first.id), 1)
        self.assertEqual(alarms.cancel("HUEVOS"), 1)
        self.assertEqual(alarms.cancel("nothing"), 0)
        alarms.add(1300.0, "x", "timer")
        self.assertEqual(alarms.cancel("all"), 2)
        self.assertEqual(alarms.pending(), [])

    def test_survive_a_restart(self):
        Alarms(self.path).add(5000.0, "pasta", "timer")
        self.assertEqual([a.label for a in Alarms(self.path).pending()], ["pasta"])

    def test_a_corrupt_file_starts_empty(self):
        self.path.write_text("{not json")
        self.assertEqual(Alarms(self.path).pending(), [])


if __name__ == "__main__":
    unittest.main()
