import asyncio
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from echo_muse.panel import LOGIN_TRIES, Panel, Sessions, music_base_url, when_text


class SessionsTest(unittest.TestCase):
    def test_a_cookie_is_good_until_it_expires_or_the_password_changes(self):
        sessions = Sessions("secreto", b"k" * 32)
        cookie = sessions.issue(now=1000)
        self.assertTrue(sessions.valid(cookie, now=2000))
        self.assertFalse(sessions.valid(cookie, now=1000 + 31 * 86400))
        self.assertFalse(Sessions("otra", b"k" * 32).valid(cookie, now=2000))
        self.assertFalse(sessions.valid(cookie[:-1] + "0", now=2000))
        self.assertFalse(sessions.valid(None, now=2000))

    def test_too_many_wrong_passwords_wait(self):
        sessions = Sessions("secreto", b"k" * 32)
        for _ in range(LOGIN_TRIES):
            self.assertFalse(sessions.check_password("10.0.0.9", "mal", now=100))
        self.assertTrue(sessions.blocked("10.0.0.9", now=110))
        self.assertFalse(sessions.blocked("10.0.0.8", now=110))
        self.assertFalse(sessions.blocked("10.0.0.9", now=100 + 301))


class SettingsTest(unittest.TestCase):
    def setUp(self):
        directory = Path(tempfile.mkdtemp())
        self.conf = directory / "echo-muse.conf"
        self.conf.write_text("ECHO_HOST=echo.lan\nQUIET_HOURS=23:00-08:00\n#WAKE_VERIFIER=/v.pkl\n")
        self.restarts = []
        bridge = SimpleNamespace(settings=SimpleNamespace(state_dir=directory, follow_up_seconds=5.0,
                                                       music_assistant_url="http://127.0.0.1:8095"),
                                 restart_when_idle=lambda: self.restarts.append(1))
        self.panel = Panel(bridge, self.conf, directory)

    def test_saves_checked_values_and_restarts(self):
        self.panel._save_settings({"QUIET_HOURS": "22:30-07:00", "FOLLOW_UP_SECONDS": "8"}, {"WAKE_VERIFIER": True})
        text = self.conf.read_text()
        self.assertIn("QUIET_HOURS=22:30-07:00", text)
        self.assertIn("\nWAKE_VERIFIER=/v.pkl", text)
        self.assertEqual(self.restarts, [1])

    def test_hey_muse_switches_off(self):
        self.panel._save_settings({"HEY_MUSE": "0"}, {})
        self.assertIn("HEY_MUSE=0", self.conf.read_text())
        self.assertEqual(self.restarts, [1])

    def test_the_same_values_change_nothing(self):
        result = self.panel._save_settings({"QUIET_HOURS": "23:00-08:00", "FOLLOW_UP_SECONDS": "5"}, {})
        self.assertEqual((result, self.restarts), ("nothing changed", []))
        self.assertNotIn("FOLLOW_UP_SECONDS", self.conf.read_text())

    def test_refuses_what_is_not_its_own_or_not_valid(self):
        for settings in ({"ECHO_HOST": "evil"}, {"QUIET_HOURS": "a las diez"}, {"FOLLOW_UP_SECONDS": "999"},
                         {"PRESENCE_HOSTS": "uno; rm -rf"}, {"WAKE_SENSITIVITY": "max"}, {"HEY_MUSE": "sí"}):
            with self.assertRaises(ValueError):
                self.panel._save_settings(settings, {})
        with self.assertRaises(ValueError):
            self.panel._save_settings({}, {"SECOND_WAKE_MODEL": True})  # nothing to switch on
        self.assertEqual(self.restarts, [])

    def test_a_value_with_a_line_break_cannot_add_a_setting(self):
        with self.assertRaises(ValueError):
            self.panel._save_settings({"QUIET_HOURS": "22:00-07:00\nECHO_ADB=evil:5555"}, {})


if __name__ == "__main__":
    unittest.main()


class WhenTextTest(unittest.TestCase):
    def test_says_today_tomorrow_or_the_day_in_spanish(self):
        now = datetime(2026, 12, 27, 9, 0).timestamp()
        self.assertEqual(when_text(datetime(2026, 12, 27, 13, 0).timestamp(), now), "hoy 13:00")
        self.assertEqual(when_text(datetime(2026, 12, 28, 7, 5).timestamp(), now), "mañana 07:05")
        self.assertEqual(when_text(datetime(2027, 1, 1, 7, 0).timestamp(), now), "vie 1/1 07:00")


class HomeActionTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        test = self

        class Home:
            async def power(self, name, on):
                test.calls.append(("power", name, on))
                return f"{name} encendida"

            async def color(self, name, color):
                test.calls.append(("color", name, color))
                return f"{name} en {color}"

        directory = Path(tempfile.mkdtemp())
        bridge = SimpleNamespace(settings=SimpleNamespace(state_dir=directory, music_assistant_url="http://127.0.0.1:8095"),
                                 home=Home())
        self.panel = Panel(bridge, directory / "echo-muse.conf", directory)

    def test_runs_a_control_of_a_card(self):
        result = asyncio.run(self.panel.do("home", {"request": {"action": "on", "name": "Techo"}}))
        self.assertEqual((result, self.calls), ("Techo encendida", [("power", "Techo", True)]))
        asyncio.run(self.panel.do("home", {"request": {"action": "color", "name": "Techo", "value": "azul"}}))
        self.assertEqual(self.calls[-1], ("color", "Techo", "azul"))

    def test_only_the_controls_the_cards_have(self):
        for request in ({"action": "list"}, {"action": "operate", "name": "Puerta", "value": "unlock"}, "on"):
            with self.assertRaises(ValueError):
                asyncio.run(self.panel.do("home", {"request": request}))
        self.assertEqual(self.calls, [])


class MusicBaseUrlTest(unittest.TestCase):
    def test_music_assistant_at_the_address_the_panel_is_reached_by(self):
        self.assertEqual(music_base_url("100.1.2.3:8780", "http://127.0.0.1:8095"), "http://100.1.2.3:8095")
        self.assertEqual(music_base_url("servidor.lan:8780", "http://127.0.0.1:9000"), "http://servidor.lan:9000")
        self.assertEqual(music_base_url("[fd00::1]:8780", "http://127.0.0.1:8095"), "http://[fd00::1]:8095")

    def test_the_port_comes_from_the_music_assistant_address(self):
        self.assertEqual(music_base_url("h:8780", "http://[::1]:9000"), "http://h:9000")
        self.assertEqual(music_base_url("h:8780", "http://ma.lan"), "http://h:80")
        self.assertEqual(music_base_url("h:8780", "http://127.0.0.1:8095/x"), "http://h:8095")
        self.assertEqual(music_base_url("h", "http://127.0.0.1:8095"), "http://h:8095")

    def test_a_forged_host_is_refused(self):
        for host in ("evil.com/x:8780", "a b:1", "@evil:1", "-evil.com:1", "...:1"):
            with self.assertRaises(ValueError):
                music_base_url(host, "http://127.0.0.1:8095")
