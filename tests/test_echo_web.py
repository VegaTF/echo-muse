import unittest

from echo_muse.echo_web import LEDS, notice_design, public_key, request_mac, shared_key


class SigningTest(unittest.TestCase):
    def test_matches_the_settings_page_own_crypto(self):
        # Worked out with the Echo's crypto.js (hmcrypto) for the same keys and request
        ours, echo = bytes.fromhex("11" * 32), bytes.fromhex("22" * 32)
        echo_public = public_key(echo)
        self.assertEqual(echo_public.hex(), "0faa684ed28867b97f4a6a2dee5df8ce974e76b7018e3f22a1c4cf2678570f20")
        key = shared_key(ours, echo_public)
        self.assertEqual(request_mac(key, "POST", "/api/ring/live", "123", b"hola"), "e8d2ae3dfa541d15c30e009d7817ec11")


class NoticeDesignTest(unittest.TestCase):
    def test_is_a_looping_design_for_the_whole_ring(self):
        lines = notice_design().splitlines()
        self.assertEqual(lines[:3], ["name echo-muse aviso", f"leds {LEDS}", "loop 0"])
        frame = lines[3].split(":")
        self.assertEqual(len(frame[1].split(",")), LEDS)

    def test_breathes_in_steps_too_small_to_see(self):
        reds = [int(line.split(":")[1][:2], 16) for line in notice_design().splitlines()[3:]]
        self.assertGreater(len(reds), 30)
        self.assertLess(max(abs(a - b) for a, b in zip(reds, reds[1:])), 20)
        self.assertGreater(min(reds), 0)



class FakeWeb:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    async def show_notice(self):
        if self.fail:
            raise OSError("no route")
        self.calls.append("on")

    async def clear_ring(self):
        self.calls.append("off")


class NoticeRingTest(unittest.IsolatedAsyncioTestCase):
    async def test_changes_the_ring_only_when_the_state_changes(self):
        from echo_muse.echo_web import NoticeRing
        web = FakeWeb()
        ring = NoticeRing(web)
        for waiting in (True, True, False, False):
            await ring.show(waiting)
        self.assertEqual(web.calls, ["on", "off"])

    async def test_tries_again_after_a_failure_or_a_reconnect(self):
        from echo_muse.echo_web import NoticeRing
        web = FakeWeb(fail=True)
        ring = NoticeRing(web)
        await ring.show(True)
        web.fail = False
        await ring.show(True)
        ring.forget()
        await ring.show(True)
        self.assertEqual(web.calls, ["on", "on"])
