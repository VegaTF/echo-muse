import tempfile
import unittest
from pathlib import Path

from echo_muse import conf_file
from echo_muse.config import log_level


class ConfFileTest(unittest.TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "echo-muse.conf"
        self.path.write_text("# the speaker\nECHO_HOST=echo.lan\nQUIET_HOURS=23:00-08:00\n#WAKE_VERIFIER=/v.pkl\n")

    def test_changes_only_what_it_is_told(self):
        conf_file.update(self.path, {"QUIET_HOURS": "22:00-07:00", "FOLLOW_UP_SECONDS": "8"})
        self.assertEqual(self.path.read_text(), "# the speaker\nECHO_HOST=echo.lan\nQUIET_HOURS=22:00-07:00\n"
                                                "#WAKE_VERIFIER=/v.pkl\nFOLLOW_UP_SECONDS=8\n")

    def test_a_setting_switched_off_keeps_its_value_to_come_back(self):
        conf_file.update(self.path, {"WAKE_VERIFIER": conf_file.commented(self.path)["WAKE_VERIFIER"]})
        self.assertEqual(conf_file.read(self.path)["WAKE_VERIFIER"], "/v.pkl")
        conf_file.update(self.path, {"WAKE_VERIFIER": None})
        self.assertNotIn("WAKE_VERIFIER", conf_file.read(self.path))
        self.assertEqual(conf_file.commented(self.path)["WAKE_VERIFIER"], "/v.pkl")



class LogLevelTest(unittest.TestCase):
    def test_a_typo_falls_back_to_info_instead_of_stopping_the_speaker(self):
        self.assertEqual(log_level(" debug "), "DEBUG")
        self.assertEqual(log_level("verbose"), "INFO")
        self.assertEqual(log_level(""), "INFO")


if __name__ == "__main__":
    unittest.main()
