"""Minimal asyncio client for the Wyoming protocol (JSON header line, optional data and payload)."""
import asyncio
import json
from dataclasses import dataclass, field


@dataclass
class Event:
    type: str
    data: dict = field(default_factory=dict)
    payload: bytes = b""


async def read_event(reader: asyncio.StreamReader) -> Event:
    line = await reader.readline()
    if not line:
        raise ConnectionError("Wyoming peer closed the connection")
    header = json.loads(line)
    data = header.get("data") or {}
    if header.get("data_length"):
        data = json.loads(await reader.readexactly(header["data_length"]))
    payload = await reader.readexactly(header["payload_length"]) if header.get("payload_length") else b""
    return Event(header["type"], data, payload)


def encode_event(event_type: str, data: dict | None = None, payload: bytes = b"") -> bytes:
    body = json.dumps(data or {}).encode()
    header = {"type": event_type, "data_length": len(body)}
    if payload:
        header["payload_length"] = len(payload)
    return (json.dumps(header) + "\n").encode() + body + payload
