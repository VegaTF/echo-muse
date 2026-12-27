import tempfile
import unittest
from pathlib import Path

try:
    from echo_muse.muse import MuseLink, choose_vm
except ImportError as error:  # the Muse Gadget SDK is not public: not there in CI
    raise unittest.SkipTest(f"needs the Muse Gadget SDK ({error})")


class SpeakerChatTest(unittest.TestCase):
    def test_every_call_goes_to_the_same_chat_of_its_own(self):
        chat_file = Path(tempfile.mkdtemp()) / "state" / "muse-chat"
        first = MuseLink("vm", chat_file).chat()
        self.assertTrue(first)
        self.assertEqual(MuseLink("vm", chat_file).chat(), first)  # after a restart too

    def test_an_empty_or_broken_file_gets_a_new_chat(self):
        chat_file = Path(tempfile.mkdtemp()) / "muse-chat"
        for broken in ("", "  \n", "no-soy-un-uuid\nsegunda"):
            chat_file.write_text(broken)
            chat = MuseLink("vm", chat_file).chat()
            self.assertEqual(len(chat), 36)
            self.assertEqual(chat_file.read_text(), chat)

    def test_a_chat_it_cannot_keep_leaves_calls_in_the_main_chat(self):
        folder = Path(tempfile.mkdtemp())
        (folder / "muse-chat").mkdir()  # not a file: cannot be read or written
        self.assertIsNone(MuseLink("vm", folder / "muse-chat").chat())

    def test_refused_twice_running_it_falls_back_to_the_main_chat(self):
        chat_file = Path(tempfile.mkdtemp()) / "muse-chat"
        link = MuseLink("vm", chat_file)
        first = link.chat()
        link.chat_failed()
        link.chat_worked()  # a failure between successes is the network, not the chat
        link.chat_failed()
        self.assertEqual(link.chat(), first)
        link.chat_failed()
        self.assertIsNone(link.chat())
        self.assertNotEqual(MuseLink("vm", chat_file).chat(), first)  # next start: a new chat

    def test_without_a_place_to_keep_it_calls_go_to_the_main_chat(self):
        self.assertIsNone(MuseLink("vm").chat())


class ChooseVmTest(unittest.TestCase):
    """Which Muse the speaker calls: most accounts have one, so MUSE_VM_ID can stay empty."""

    def test_the_only_muse_needs_no_id(self):
        self.assertEqual(choose_vm([{"vm_id": "a1"}], ""), {"vm_id": "a1"})

    def test_the_id_picks_one_of_several(self):
        self.assertEqual(choose_vm([{"vm_id": "a1"}, {"vm_id": "b2"}], "b2"), {"vm_id": "b2"})

    def test_several_without_an_id_say_which_there_are(self):
        with self.assertRaises(ValueError) as caught:
            choose_vm([{"vm_id": "a1", "vm_auth_token": "secret"}, {"vm_id": "b2"}], "")
        self.assertIn("a1, b2", str(caught.exception))
        self.assertNotIn("secret", str(caught.exception))

    def test_an_id_that_is_not_there_says_which_there_are(self):
        with self.assertRaises(ValueError) as caught:
            choose_vm([{"vm_id": "a1"}], "zz")
        self.assertIn("a1", str(caught.exception))

    def test_no_muse_at_all(self):
        with self.assertRaises(ValueError):
            choose_vm([], "")

    def test_a_muse_without_an_id_cannot_be_called(self):
        with self.assertRaises(ValueError):
            choose_vm([{"vm_url": "nada"}], "")


if __name__ == "__main__":
    unittest.main()
