"""A persistent link to the user's Muse, adapted from `musegadget voice-call` (musegadget/cli.py)."""
import asyncio
import logging
import uuid
from pathlib import Path

from musegadget import __version__, config, identity, muse_api, server_hosts, tls
from musegadget.link_client import DeviceDescription, LinkSession
from musegadget.voice_call import TRANSPORT_READY_TIMEOUT_S, VoiceCall

log = logging.getLogger(__name__)

# Same false-wake guard the SDK uses after its own Hey Muse detector.
WAKE_SPEECH_TIMEOUT = 5.0


CHAT_FAILURES_TO_GIVE_UP = 2


def choose_vm(vms: list[dict], wanted: str) -> dict:
    """The Muse to call: the one MUSE_VM_ID names, or the account's only one. Errors name the ids, never tokens."""
    ids = ", ".join(muse_api.vm_session_id(vm) for vm in vms)
    if wanted:
        matches = [vm for vm in vms if muse_api.vm_session_id(vm) == wanted]
        if len(matches) != 1:
            raise ValueError(f"MUSE_VM_ID is none of this account's Muse: {ids or 'it has none'}")
        return matches[0]
    if not vms:
        raise ValueError("this account has no Muse")
    if len(vms) > 1:
        raise ValueError(f"this account has {len(vms)} Muse: set MUSE_VM_ID to one of {ids}")
    if not muse_api.vm_session_id(vms[0]):
        raise ValueError("this account's Muse has no id to call it by")
    return vms[0]


class MuseLink:
    """Keeps one transport to the Muse VM open so a wake word only has to admit a call."""

    def __init__(self, vm_id: str, chat_file: Path | None = None) -> None:
        self.vm_id = vm_id
        self.chat_file = chat_file  # where the speaker's own chat with Muse is kept, apart from the main one
        self._chat_failures = 0
        self._main_chat_only = False  # Muse refused the speaker's chat: the main one until the next start
        self._session: LinkSession | None = None
        self._stop: asyncio.Event | None = None
        self._task: asyncio.Task | None = None
        self.node_id: str | None = None
        self._ensuring = asyncio.Lock()
        tls.client_context()
        # WebSocket debug logs include the Authorization header.
        logging.getLogger("websockets").setLevel(logging.WARNING)

    @property
    def connected(self) -> bool:
        return self._task is not None and not self._task.done()

    async def ensure(self) -> LinkSession:
        # Calls and the speaker's own phrases ask at once after a drop: one link, never two for the same node.
        async with self._ensuring:
            return await self._ensure()

    async def _ensure(self) -> LinkSession:
        if self.connected and self._session is not None:
            return self._session
        await self.close()
        state, pairing = config.pairing_state()
        if state not in (config.VALID, config.INVALID) or not pairing or not pairing.get("access_token"):
            raise ConnectionError("this host is not paired with Muse; run `musegadget pair`")
        ident = identity.load_or_create()
        self.node_id = ident.paired_node_id(pairing)
        if self.node_id is None:
            raise ConnectionError(config.NO_NODE_ID)
        vms, status = await asyncio.wait_for(asyncio.to_thread(
            muse_api.fetch_vms_with_status, pairing["access_token"],
            muse_api.api_root(pairing.get("api_url_v2", ""))), muse_api.FETCH_TIMEOUT_S)
        if status != 200:
            raise ConnectionError(f"Muse VM lookup failed with HTTP {status}")
        vm = choose_vm(vms, self.vm_id)
        owner = config.pairing_owner(pairing)
        session = LinkSession(
            noise_host=server_hosts.noise_host(pairing.get("noise_host")),
            vm_id=muse_api.vm_session_id(vm), vm_auth_token=vm["vm_auth_token"], app_id="hatch-web",
            register_device=False,
            device=DeviceDescription(self.node_id, "Echo Dot", __version__, {}),
            run_command=lambda *unused: {"ok": False, "error": "unsupported command"},
            owner_guard=lambda: config.pairing_is(owner),
        )
        self._stop = asyncio.Event()
        self._task = asyncio.create_task(session.run(self._stop))
        await session.wait_transport_ready(TRANSPORT_READY_TIMEOUT_S)
        self._session = session
        log.info("Muse transport ready")
        return session

    def new_call(self, session: LinkSession, *, on_event, follow_up_seconds: float,
                 max_call_seconds: float) -> VoiceCall:
        return VoiceCall(session, device_id=self.node_id, thread_id=self.chat(), half_duplex=True,
                         idle_timeout=follow_up_seconds, overall_timeout=max_call_seconds,
                         speech_timeout=WAKE_SPEECH_TIMEOUT, on_event=on_event)

    def chat(self) -> str | None:
        """The speaker's chat: made once, the same for every call. None (the main chat) only if it cannot be kept."""
        if self.chat_file is None or self._main_chat_only:
            return None
        try:
            chat = self.chat_file.read_text().strip()
            uuid.UUID(chat)
            return chat
        except FileNotFoundError:
            pass
        except ValueError:
            log.warning("speaker chat id unreadable: a new chat")
        except OSError as error:
            log.warning("speaker chat id cannot be read, the main chat instead: %s", error)
            return None
        chat = str(uuid.uuid4())
        try:
            self.chat_file.parent.mkdir(parents=True, exist_ok=True)
            part = self.chat_file.with_name(self.chat_file.name + ".part")
            part.write_text(chat)
            part.replace(self.chat_file)  # whole or not at all: a cut never leaves it empty
        except OSError as error:
            log.warning("speaker chat id cannot be kept, the main chat instead: %s", error)
            return None
        return chat

    def chat_failed(self) -> None:
        """A call in the speaker's chat failed before Muse took it. Twice running (deleted in the app?): a new chat
        next start, the main one meanwhile, so the speaker never stays without Muse."""
        self._chat_failures += 1
        if self._chat_failures >= CHAT_FAILURES_TO_GIVE_UP and self.chat_file is not None:
            log.warning("Muse refused the speaker's chat: the main chat until the next start")
            self.chat_file.unlink(missing_ok=True)
            self._main_chat_only = True

    def chat_worked(self) -> None:
        self._chat_failures = 0

    async def close(self) -> None:
        if self._stop is not None:
            self._stop.set()
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, 3)
            except Exception:
                self._task.cancel()
                await asyncio.gather(self._task, return_exceptions=True)
        self._session = self._task = self._stop = None
