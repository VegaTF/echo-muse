"""The Echo's settings page API (hassmic web.c), used for what Wyoming does not carry: a design on the light ring.

The page's own scheme: an X25519 key pair of ours, approved once on the Echo with its action button; every request
signed with BLAKE2b-128 keyed with K = BLAKE2b-256(X25519(ours, the Echo's), "hassmic web 1" + Echo key + our key)
over "METHOD\\nPATH\\nCOUNTER\\nBODY", and every answer signed back over "RESP\\nCOUNTER\\nBODY"."""
import hashlib
import json
import math
import logging
import os
import secrets
import time
from pathlib import Path

log = logging.getLogger(__name__)

WEB_PORT = 28931
TIMEOUT_SECONDS = 15
LEDS = 12  # the Echo Dot 4's ring
# A soft amber breath, as a stock Echo's "you have a notification": up and down over about two seconds, repeating.
NOTICE_COLOUR = (255, 176, 0)
NOTICE_FRAMES = 48
NOTICE_STEP_MS = 50
NOTICE_FLOOR = 0.06  # never fully dark, so it reads as one breath and not as blinking


class EchoWebError(Exception):
    pass


def notice_design() -> str:
    """The ring design format of the settings page (ring.js designText): name, leds, loop, then ms:px,px,... lines."""
    lines = ["name echo-muse aviso", f"leds {LEDS}", "loop 0"]
    for frame in range(NOTICE_FRAMES):
        # Cosine from dim to full and back: many small steps so the eye sees a fade, not jumps
        level = NOTICE_FLOOR + (1 - NOTICE_FLOOR) * (1 - math.cos(2 * math.pi * frame / NOTICE_FRAMES)) / 2
        pixel = "".join(f"{round(channel * level):02x}" for channel in NOTICE_COLOUR)
        lines.append(f"{NOTICE_STEP_MS}:" + ",".join([pixel] * LEDS))
    return "\n".join(lines) + "\n"


def shared_key(our_secret: bytes, echo_public: bytes) -> bytes:
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
    ours = X25519PrivateKey.from_private_bytes(our_secret)
    shared = ours.exchange(X25519PublicKey.from_public_bytes(echo_public))
    message = b"hassmic web 1" + echo_public + public_key(our_secret)
    return hashlib.blake2b(message, digest_size=32, key=shared).digest()


def public_key(our_secret: bytes) -> bytes:
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    return X25519PrivateKey.from_private_bytes(our_secret).public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


def request_mac(key: bytes, method: str, path: str, counter: str, body: bytes) -> str:
    return hashlib.blake2b(f"{method}\n{path}\n{counter}\n".encode() + body, digest_size=16, key=key).hexdigest()


def answer_mac(key: bytes, counter: str, body: bytes) -> str:
    return hashlib.blake2b(f"RESP\n{counter}\n".encode() + body, digest_size=16, key=key).hexdigest()


class EchoWeb:
    def __init__(self, host: str, key_file: Path, port: int = WEB_PORT) -> None:
        self.base = f"http://{host}:{port}"
        self.key_file = key_file
        self._secret: bytes | None = None
        self._key: bytes | None = None
        self._last_counter = 0
        self.approved: bool | None = None  # unknown until the first signed request

    def _our_secret(self) -> bytes:
        if self._secret is None:
            try:
                self._secret = bytes.fromhex(self.key_file.read_text().strip())
            except (OSError, ValueError):
                self._secret = secrets.token_bytes(32)
                self.key_file.parent.mkdir(parents=True, exist_ok=True)
                fd = os.open(self.key_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w") as file:
                    file.write(self._secret.hex())
        return self._secret

    async def _fetch(self, method: str, path: str, body: bytes = b"", headers: dict | None = None):
        import aiohttp
        timeout = aiohttp.ClientTimeout(total=TIMEOUT_SECONDS)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.request(method, self.base + path, data=body if method == "POST" else None,
                                       headers=headers or {}) as response:
                return response.status, dict(response.headers), await response.read()

    async def _shared(self) -> bytes:
        if self._key is None:
            status, _, body = await self._fetch("GET", "/api/hello")
            if status != 200:
                raise EchoWebError(f"the Echo's page answered {status}")
            self._key = shared_key(self._our_secret(), bytes.fromhex(json.loads(body)["pub"]))
        return self._key

    async def login(self) -> str:
        """'approved', 'waiting' (press the Echo's action button now) or 'refused'."""
        status, _, body = await self._fetch("POST", "/api/login", f"{public_key(self._our_secret()).hex()} echo-muse".encode())
        if status != 200:
            raise EchoWebError(f"login answered {status}")
        return json.loads(body).get("login", "refused")

    async def call(self, method: str, path: str, text: str = "") -> bytes:
        key = await self._shared()
        # The Echo takes each counter once, and only above the last it saw: microseconds since the epoch, as the page
        self._last_counter = max(int(time.time() * 1_000_000), self._last_counter + 1)
        counter, body = str(self._last_counter), text.encode()
        status, headers, answer = await self._fetch(method, path, body, {
            "X-HM-Pub": public_key(self._our_secret()).hex(), "X-HM-Ctr": counter,
            "X-HM-Mac": request_mac(key, method, path, counter, body)})
        self.approved = status != 401
        if status == 401:
            raise EchoWebError("not approved on the Echo: run `altavoz anillo` and press its action button")
        if status != 200:
            raise EchoWebError(f"{path} answered {status}: {answer[:120]!r}")
        if headers.get("X-HM-Mac") != answer_mac(key, counter, answer):
            raise EchoWebError("the Echo's answer is not signed as expected")
        return answer

    async def show_notice(self) -> None:
        await self.call("POST", "/api/set", "ring_live=on\n")
        await self.call("POST", "/api/ring/live", notice_design())

    async def clear_ring(self) -> None:
        await self.call("POST", "/api/ring/live", "")


class NoticeRing:
    """Keeps the ring's amber breath in step with whether notices are waiting. Only a light, so a failure is logged and
    never said: the notices themselves still play at the next call."""

    def __init__(self, web: EchoWeb) -> None:
        self.web = web
        self._shown: bool | None = None  # unknown at start and after the Echo reconnects

    def forget(self) -> None:
        self._shown = None

    async def show(self, waiting: bool) -> None:
        if waiting == self._shown:
            return
        try:
            await (self.web.show_notice() if waiting else self.web.clear_ring())
        except Exception as error:
            log.info("notice ring not changed: %s", str(error) or type(error).__name__)
            return
        self._shown = waiting
        log.info("notice ring %s", "on" if waiting else "off")
