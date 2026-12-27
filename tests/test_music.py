import asyncio
import json
import stat
import tempfile
import unittest
from pathlib import Path

from echo_muse.music import MusicAssistant, MusicError


class FakeHttp:
    """Music Assistant's HTTP side as the client sees it: answers by path and, for /api, by command."""

    def __init__(self, onboarded=True, reachable=True, has_user=None, slow=(), expired=False):
        self.onboarded, self.reachable = onboarded, reachable
        self.has_user = onboarded if has_user is None else has_user
        self.slow, self.expired = set(slow), expired  # commands that time out; long-lived token revoked
        self.sent = []

    async def __call__(self, method, path, body=None, token=None):
        if not self.reachable:
            raise OSError("connection refused")
        self.sent.append((method, path, body, token))
        if path == "/info":
            return 200, {"server_version": "2.11.2", "onboard_done": self.onboarded}
        if path == "/setup":
            if self.has_user:
                return 409, {"success": False, "error": "Setup already completed"}
            return 200, {"success": True, "token": "short"}
        if path == "/auth/login":
            ok = body["credentials"] == {"username": "jorge", "password": "secreto123"}
            return (200, {"success": True, "token": "short"}) if ok else (401, {"success": False, "error": "Invalid credentials"})
        if path == "/api":
            command = body["command"]
            if command in self.slow:
                raise TimeoutError()
            if self.expired and token == "long-lived":
                return 401, {"details": "Invalid token"}
            if command == "config/onboard_complete":
                self.onboarded = True
            if command == "auth/token/create":
                return 200, "long-lived"
            if command == "config/providers":
                return 200, [{"domain": "apple_music", "name": "Apple Music", "type": "music", "enabled": True,
                              "last_error": None, "instance_id": "apple_music--1"},
                             {"domain": "sendspin", "name": "Sendspin", "type": "player", "enabled": True,
                              "last_error": None, "instance_id": "sendspin"}]
            if command == "providers/manifests":
                return 200, [{"domain": "apple_music", "name": "Apple Music", "type": "music"},
                             {"domain": "spotify", "name": "Spotify", "type": "music"},
                             {"domain": "builtin", "name": "Music Assistant", "type": "music"},
                             {"domain": "sendspin", "name": "Sendspin", "type": "player"}]
            if command == "config/providers/setup":
                return 200, {"flow_id": "f1", "step_id": "user", "type": "form", "entries": []}
            return 200, None
        return 404, {}


def run(coroutine):
    return asyncio.run(coroutine)


class MusicAssistantTest(unittest.TestCase):
    def setUp(self):
        self.token_file = Path(tempfile.mkdtemp()) / "music-assistant.token"

    def client(self, http):
        return MusicAssistant("http://ma:8095", self.token_file, http=http)

    def test_not_installed_is_a_status_not_an_error(self):
        status = run(self.client(FakeHttp(reachable=False)).status())
        self.assertEqual(status, {"installed": False})

    def test_creating_the_account_keeps_a_long_lived_token_only(self):
        http = FakeHttp(onboarded=False)
        run(self.client(http).create_account("jorge", "secreto123", "http://100.1.2.3:8095"))
        self.assertEqual(self.token_file.read_text(), "long-lived")
        self.assertEqual(stat.S_IMODE(self.token_file.stat().st_mode), 0o600)
        commands = [body["command"] for _, path, body, _ in http.sent if path == "/api"]
        self.assertEqual(commands, ["config/onboard_complete", "config/core/save", "auth/token/create"])
        save = next(body for _, path, body, _ in http.sent if path == "/api" and body["command"] == "config/core/save")
        self.assertEqual(save["args"], {"domain": "webserver", "values": {"base_url": "http://100.1.2.3:8095"}})
        self.assertNotIn("secreto123", json.dumps([body for _, path, body, _ in http.sent if path == "/api"]))

    def test_a_wrong_password_says_so(self):
        with self.assertRaises(MusicError):
            run(self.client(FakeHttp()).sign_in("jorge", "otra", "http://h:8095"))
        self.assertFalse(self.token_file.exists())

    def test_status_lists_music_services_connected_and_to_connect(self):
        music = self.client(FakeHttp())
        run(music.sign_in("jorge", "secreto123", "http://h:8095"))
        status = run(music.status())
        self.assertEqual((status["installed"], status["onboarded"], status["linked"]), (True, True, True))
        self.assertEqual(status["services"], [{"domain": "apple_music", "name": "Apple Music", "error": None}])
        self.assertEqual(status["available"], [{"domain": "spotify", "name": "Spotify"}])

    def test_a_setup_flow_goes_through_with_the_token(self):
        http = FakeHttp()
        music = self.client(http)
        run(music.sign_in("jorge", "secreto123", "http://h:8095"))
        step = run(music.start("spotify"))
        self.assertEqual(step["flow_id"], "f1")
        self.assertEqual(http.sent[-1][2], {"command": "config/providers/setup", "args": {"provider_domain": "spotify"},
                                             "message_id": "echo-muse"})
        self.assertEqual(http.sent[-1][3], "long-lived")
        with self.assertRaises(MusicError):
            run(music.start("../config"))


    def test_an_account_made_elsewhere_is_signed_in_and_its_setup_finished(self):
        # The account exists but its first-run setup never finished: made in Music Assistant's own page, or cut off
        http = FakeHttp(onboarded=False, has_user=True)
        run(self.client(http).create_account("jorge", "secreto123", "http://100.1.2.3:8095"))
        self.assertEqual(self.token_file.read_text(), "long-lived")
        commands = [body["command"] for _, path, body, _ in http.sent if path == "/api"]
        self.assertEqual(commands, ["config/onboard_complete", "config/core/save", "auth/token/create"])

    def test_signing_in_points_music_assistant_at_the_panel_address(self):
        http = FakeHttp()
        run(self.client(http).sign_in("jorge", "secreto123", "http://100.1.2.3:8095"))
        commands = [body["command"] for _, path, body, _ in http.sent if path == "/api"]
        self.assertEqual(commands, ["config/core/save", "auth/token/create"])

    def test_a_slow_music_assistant_is_a_plain_message(self):
        music = self.client(FakeHttp(slow={"config/providers/setup"}))
        run(music.sign_in("jorge", "secreto123", "http://h:8095"))
        with self.assertRaisesRegex(MusicError, "no responde"):
            run(music.start("spotify"))

    def test_a_revoked_link_asks_to_sign_in_again(self):
        http = FakeHttp()
        music = self.client(http)
        run(music.sign_in("jorge", "secreto123", "http://h:8095"))
        http.expired = True
        status = run(music.status())
        self.assertFalse(status["linked"])
        self.assertIn("vuelve a entrar", status["error"])
        self.assertFalse(self.token_file.exists())

    def test_the_token_file_is_private_even_if_it_was_not(self):
        self.token_file.write_text("old")
        self.token_file.chmod(0o644)
        run(self.client(FakeHttp()).sign_in("jorge", "secreto123", "http://h:8095"))
        self.assertEqual(stat.S_IMODE(self.token_file.stat().st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()
