"""Pairing a phone by voice. The Echo opens Bluetooth pairing only on its ESPHome protocol, not on the Wyoming one
the bridge uses: so for a couple of minutes it switches to ESPHome, turns on its "Bluetooth pairing" switch, and
goes back to Muse once a phone pairs or the time is up. Phones paired once connect later on Wyoming too."""
import asyncio
import logging
import re
import time

log = logging.getLogger(__name__)

PAIRING_SECONDS = 120   # what the Echo itself gives a phone
CONNECT_SECONDS = 30    # for the Echo to come up on ESPHome
POLL_SECONDS = 2
ESPHOME_PORT = 26053
PHONE_JOINED = re.compile(r"a2dp: (paired with [0-9a-f]{12}|[0-9a-f]{12} connected)")


class Pairing:
    def __init__(self, shell, switch, timeout_seconds: float = PAIRING_SECONDS,
                 connect_seconds: float = CONNECT_SECONDS, poll_seconds: float = POLL_SECONDS) -> None:
        self.shell = shell
        self.switch = switch
        self.timeout = timeout_seconds
        self.connect_seconds = connect_seconds
        self.poll = poll_seconds

    async def run(self) -> str:
        """"paired", "timeout" or "failed"; the Echo is always back on its normal protocol afterwards."""
        try:
            await self.shell.use_esphome()
            if not await self._open_switch():
                return "failed"
            mark = await self.shell.log_lines()
            await self.switch.set(True)
            log.info("Bluetooth pairing open")
            return await self._wait_for_phone(mark)
        except (OSError, asyncio.TimeoutError) as error:
            log.warning("Bluetooth pairing failed: %s", error)
            return "failed"
        finally:
            await self._close()

    async def _open_switch(self) -> bool:
        deadline = time.monotonic() + self.connect_seconds
        while True:
            try:
                await self.switch.open()
                return True
            except (OSError, asyncio.TimeoutError) as error:
                if time.monotonic() >= deadline:
                    log.warning("the Echo did not come up on ESPHome: %s", error)
                    return False
            await asyncio.sleep(self.poll)

    async def _wait_for_phone(self, mark: int) -> str:
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            await asyncio.sleep(self.poll)
            if PHONE_JOINED.search(await self.shell.log_since(mark)):
                log.info("a phone paired")
                return "paired"
            if not await self.switch.is_on():
                break  # the Echo closed pairing itself
        return "timeout"

    async def _close(self) -> None:
        for step in (lambda: self.switch.set(False), self.switch.close):
            try:
                await step()
            except Exception as error:  # going back to Muse matters more than a clean goodbye
                log.debug("closing the pairing switch: %s", error)
        try:
            await self.shell.restore_protocol()
        except (OSError, asyncio.TimeoutError) as error:
            log.error("could not put the Echo back on its normal protocol: %s", error)


class EsphomeSwitch:
    """The Echo's "Bluetooth pairing" switch over the ESPHome API (aioesphomeapi), with no Home Assistant."""

    OBJECT_ID = "bluetooth_pairing"

    def __init__(self, host: str, port: int = ESPHOME_PORT) -> None:
        self.host, self.port = host, port
        self._client = None
        self._key = None
        self._state = False

    async def open(self) -> None:
        from aioesphomeapi import APIClient, APIConnectionError
        client = APIClient(self.host, self.port, None)
        try:
            await asyncio.wait_for(client.connect(login=True), 10)
            entities, _ = await client.list_entities_services()
        except (APIConnectionError, asyncio.TimeoutError) as error:
            await client.disconnect(force=True)
            raise OSError(str(error)) from error
        self._key = next((entity.key for entity in entities if entity.object_id == self.OBJECT_ID), None)
        if self._key is None:
            await client.disconnect()
            raise OSError("no Bluetooth pairing switch: is 'Bluetooth audio from phones' on?")
        client.subscribe_states(self._on_state)
        self._client = client

    def _on_state(self, state) -> None:
        if getattr(state, "key", None) == self._key:
            self._state = bool(state.state)

    async def set(self, on: bool) -> None:
        if self._client is not None:
            self._client.switch_command(self._key, on)
            self._state = on

    async def is_on(self) -> bool:
        return self._state

    async def close(self) -> None:
        if self._client is not None:
            await self._client.disconnect()
            self._client = None
