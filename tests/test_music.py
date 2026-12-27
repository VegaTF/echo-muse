import asyncio
import time
import json
import stat
import tempfile
import unittest
from pathlib import Path

from echo_muse.music import EchoPlayer, MusicAssistant, MusicError, pick


class FakeHttp:
    """Music Assistant's HTTP side as the client sees it: answers by path and, for /api, by command."""

    def __init__(self, onboarded=True, reachable=True, has_user=None, slow=(), expired=False):
        self.onboarded, self.reachable = onboarded, reachable
        self.has_user = onboarded if has_user is None else has_user
        self.slow, self.expired = set(slow), expired  # commands that time out; long-lived token revoked
        self.sent = []
        self.queue = []  # what was asked of the players
        self.players = [{"player_id": "echo1", "name": "Echo Dot 4 cocina", "provider": "sendspin", "available": True,
                         "playback_state": "playing", "device_info": {"model": "Echo Dot 4 (hassmic)"}}]
        self.search = {"artists": [], "albums": [], "tracks": [], "playlists": [], "radio": []}

    async def __call__(self, method, path, body=None, token=None, timeout=None):
        if not self.reachable:
            raise OSError("connection refused")
        self.sent.append((method, path, body, token))
        if getattr(self, "hangs", False):
            await asyncio.sleep(30)  # Music Assistant stuck: no answer at all
        if path == "/info":
            return 200, {"server_version": "2.11.2", "onboard_done": self.onboarded}
        if path == "/setup":
            if self.has_user:
                return 409, {"success": False, "error": "Setup already completed"}
            return 200, {"success": True, "token": "short"}
        if path == "/auth/login":
            ok = body["credentials"] == {"username": "ana", "password": "secreto123"}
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
            if command == "players/all":
                return 200, self.players
            if command == "players/get":
                return 200, next(p for p in self.players if p["player_id"] == body["args"]["player_id"])
            if command == "music/search":
                return 200, self.search
            if command.startswith("player_queues/"):
                self.queue.append((command, body["args"]))
                return 200, None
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
        run(self.client(http).create_account("ana", "secreto123", "http://100.1.2.3:8095"))
        self.assertEqual(self.token_file.read_text(), "long-lived")
        self.assertEqual(stat.S_IMODE(self.token_file.stat().st_mode), 0o600)
        commands = [body["command"] for _, path, body, _ in http.sent if path == "/api"]
        self.assertEqual(commands, ["config/onboard_complete", "config/core/save", "auth/token/create"])
        save = next(body for _, path, body, _ in http.sent if path == "/api" and body["command"] == "config/core/save")
        self.assertEqual(save["args"], {"domain": "webserver", "values": {"base_url": "http://100.1.2.3:8095"}})
        self.assertNotIn("secreto123", json.dumps([body for _, path, body, _ in http.sent if path == "/api"]))

    def test_a_wrong_password_says_so(self):
        with self.assertRaises(MusicError):
            run(self.client(FakeHttp()).sign_in("ana", "otra", "http://h:8095"))
        self.assertFalse(self.token_file.exists())

    def test_status_lists_music_services_connected_and_to_connect(self):
        music = self.client(FakeHttp())
        run(music.sign_in("ana", "secreto123", "http://h:8095"))
        status = run(music.status())
        self.assertEqual((status["installed"], status["onboarded"], status["linked"]), (True, True, True))
        self.assertEqual(status["services"], [{"domain": "apple_music", "name": "Apple Music", "error": None}])
        self.assertEqual(status["available"], [{"domain": "spotify", "name": "Spotify"}])

    def test_a_setup_flow_goes_through_with_the_token(self):
        http = FakeHttp()
        music = self.client(http)
        run(music.sign_in("ana", "secreto123", "http://h:8095"))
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
        run(self.client(http).create_account("ana", "secreto123", "http://100.1.2.3:8095"))
        self.assertEqual(self.token_file.read_text(), "long-lived")
        commands = [body["command"] for _, path, body, _ in http.sent if path == "/api"]
        self.assertEqual(commands, ["config/onboard_complete", "config/core/save", "auth/token/create"])

    def test_signing_in_points_music_assistant_at_the_panel_address(self):
        http = FakeHttp()
        run(self.client(http).sign_in("ana", "secreto123", "http://100.1.2.3:8095"))
        commands = [body["command"] for _, path, body, _ in http.sent if path == "/api"]
        self.assertEqual(commands, ["config/core/save", "auth/token/create"])

    def test_a_slow_music_assistant_is_a_plain_message(self):
        music = self.client(FakeHttp(slow={"config/providers/setup"}))
        run(music.sign_in("ana", "secreto123", "http://h:8095"))
        with self.assertRaisesRegex(MusicError, "no responde"):
            run(music.start("spotify"))

    def test_a_revoked_link_asks_to_sign_in_again(self):
        http = FakeHttp()
        music = self.client(http)
        run(music.sign_in("ana", "secreto123", "http://h:8095"))
        http.expired = True
        status = run(music.status())
        self.assertFalse(status["linked"])
        self.assertIn("vuelve a entrar", status["error"])
        self.assertFalse(self.token_file.exists())

    def test_the_token_file_is_private_even_if_it_was_not(self):
        self.token_file.write_text("old")
        self.token_file.chmod(0o644)
        run(self.client(FakeHttp()).sign_in("ana", "secreto123", "http://h:8095"))
        self.assertEqual(stat.S_IMODE(self.token_file.stat().st_mode), 0o600)


def item(name, uri, artist=None):
    return {"name": name, "uri": uri, "artists": [{"name": artist}] if artist else []}


class PickTest(unittest.TestCase):
    """What "pon X" plays, from Music Assistant's search across the connected services."""

    def setUp(self):
        self.found = {"artists": [item("Pablo Alborán", "am://artist/1")],
                      "albums": [item("Terral", "am://album/2", "Pablo Alborán")],
                      "tracks": [item("Solamente Tú", "am://track/3", "Pablo Alborán")],
                      "playlists": [item("Relax", "am://playlist/4")], "radio": []}

    def test_an_artist_by_name_plays_the_artist(self):
        self.assertEqual(pick(self.found, "pablo alborán")["uri"], "am://artist/1")

    def test_anything_else_plays_the_best_song(self):
        self.assertEqual(pick(self.found, "solamente tú de pablo alborán")["uri"], "am://track/3")

    def test_the_kind_asked_for_wins(self):
        self.assertEqual(pick(self.found, "terral", "disco")["uri"], "am://album/2")
        self.assertEqual(pick(self.found, "relax", "lista")["uri"], "am://playlist/4")

    def test_nothing_found_says_so(self):
        with self.assertRaisesRegex(MusicError, "No encuentro"):
            pick({"tracks": []}, "zzz")


class EchoPlayerTest(unittest.TestCase):
    def setUp(self):
        self.http = FakeHttp()
        token_file = Path(tempfile.mkdtemp()) / "t"
        token_file.write_text("long-lived")
        self.music = MusicAssistant("http://ma:8095", token_file, http=self.http)

    def test_the_only_echo_is_this_one(self):
        self.assertEqual(run(EchoPlayer(self.music).find()), "echo1")

    def test_with_several_the_setting_names_it(self):
        self.http.players.append({**self.http.players[0], "player_id": "echo2", "name": "Echo Dot 4 salón"})
        with self.assertRaisesRegex(MusicError, "MUSIC_PLAYER"):
            run(EchoPlayer(self.music).find())
        self.assertEqual(run(EchoPlayer(self.music, "salón").find()), "echo2")

    def test_plays_what_was_asked_on_the_echo(self):
        self.http.search["tracks"] = [item("Solamente Tú", "am://track/3", "Pablo Alborán")]
        said = run(EchoPlayer(self.music).play("solamente tú"))
        self.assertEqual(self.http.queue, [("player_queues/play_media", {"queue_id": "echo1", "media": "am://track/3"})])
        self.assertEqual(said, "Solamente Tú, de Pablo Alborán")

    def test_its_state_and_buttons(self):
        player = EchoPlayer(self.music)
        self.assertEqual(run(player.state()), "playing")
        run(player.pause())
        run(player.next())
        self.assertEqual([command for command, _ in self.http.queue], ["player_queues/pause", "player_queues/next"])
        self.http.players[0]["playback_state"] = "idle"
        self.assertEqual(run(player.state()), "none")

    def test_a_stuck_music_assistant_does_not_hold_up_para(self):
        player = EchoPlayer(self.music)
        run(player.find())
        self.http.hangs = True
        started = time.monotonic()
        self.assertEqual(run(player.state()), "none")
        self.assertLess(time.monotonic() - started, 2)

    def test_without_music_assistant_nothing_plays_here(self):
        player = EchoPlayer(MusicAssistant("http://ma:8095", Path(tempfile.mkdtemp()) / "none", http=FakeHttp()))
        self.assertEqual(run(player.state()), "none")


if __name__ == "__main__":
    unittest.main()
