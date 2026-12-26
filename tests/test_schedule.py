import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from echo_muse.announcer import missed_alarm_text
from echo_muse.schedule import Alarm, Alarms, next_on_days, parse_clock, parse_days, parse_duration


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



class RepeatTest(unittest.TestCase):
    def test_day_sets(self):
        self.assertEqual(parse_days("diario"), "0123456")
        self.assertEqual(parse_days("laborables"), "01234")
        self.assertEqual(parse_days("entre semana"), "01234")
        self.assertEqual(parse_days("fin de semana"), "56")
        self.assertEqual(parse_days("lunes,miércoles,viernes"), "024")
        self.assertEqual(parse_days("l,x,v"), "024")
        self.assertEqual(parse_days("sábado domingo"), "56")
        for bad in ("", "nunca", "lunes,festivo"):
            with self.assertRaises(ValueError, msg=bad):
                parse_days(bad)

    def test_next_working_day(self):
        friday_night = datetime(2027, 1, 1, 22, 0)  # a Friday
        self.assertEqual(next_on_days("07:00", "01234", friday_night), datetime(2027, 1, 4, 7, 0))
        monday_early = datetime(2027, 1, 4, 6, 0)
        self.assertEqual(next_on_days("07:00", "01234", monday_early), datetime(2027, 1, 4, 7, 0))

    def test_a_repeating_alarm_comes_back_after_ringing(self):
        with tempfile.TemporaryDirectory() as folder:
            alarms = Alarms(Path(folder) / "alarms.json")
            first = datetime(2027, 1, 4, 7, 0)
            alarms.add(first.timestamp(), "trabajo", "alarm", clock="07:00", days="01234")
            rung = alarms.due(first.timestamp() + 1)
            self.assertEqual([a.label for a in rung], ["trabajo"])
            (again,) = alarms.pending()
            self.assertEqual(datetime.fromtimestamp(again.due), datetime(2027, 1, 5, 7, 0))
            reloaded = Alarms(Path(folder) / "alarms.json").pending()
            self.assertEqual(reloaded[0].days, "01234")

    def test_skip_moves_only_the_next_one(self):
        with tempfile.TemporaryDirectory() as folder:
            alarms = Alarms(Path(folder) / "alarms.json")
            monday = datetime(2027, 1, 4, 7, 0)
            alarm = alarms.add(monday.timestamp(), "", "alarm", clock="07:00", days="01234")
            self.assertEqual(alarms.skip(alarm.id, now=datetime(2027, 1, 3, 23, 0)), 1)
            self.assertEqual(datetime.fromtimestamp(alarms.pending()[0].due), datetime(2027, 1, 5, 7, 0))

    def test_skipping_a_one_off_alarm_cancels_it(self):
        with tempfile.TemporaryDirectory() as folder:
            alarms = Alarms(Path(folder) / "alarms.json")
            alarm = alarms.add(datetime(2027, 1, 4, 7, 0).timestamp(), "", "alarm")
            self.assertEqual(alarms.skip(alarm.id, now=datetime(2027, 1, 3, 23, 0)), 1)
            self.assertEqual(alarms.pending(), [])

    def test_alarms_saved_before_repeats_still_load(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "alarms.json"
            path.write_text('[{"id": "a1", "due": 1.0, "label": "", "kind": "timer"}]')
            self.assertEqual(Alarms(path).pending()[0].days, "")


class MissedAlarmTest(unittest.TestCase):
    def test_names_what_was_missed_and_when(self):
        due = datetime(2026, 12, 27, 7, 30).timestamp()
        self.assertEqual(missed_alarm_text(Alarm("a1", due, "", "alarm", "07:30")),
                         "No pude sonar la alarma de las 07:30: el altavoz no estaba funcionando.")
        self.assertEqual(missed_alarm_text(Alarm("t1", due, "pasta", "timer")),
                         "No pude sonar el temporizador pasta de las 07:30: el altavoz no estaba funcionando.")


if __name__ == "__main__":
    unittest.main()
