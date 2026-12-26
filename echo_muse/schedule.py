"""Timers and alarms that ring on the speaker, kept on disk so a restart does not lose them."""
import json
import re
import secrets
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path

DURATION = re.compile(r"^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$")
MAX_DURATION_SECONDS = 7 * 24 * 3600


def parse_duration(text: str) -> int:
    """"10m", "1h30m", "90s"; a bare number is minutes."""
    text = text.strip().lower()
    if text.isdigit():
        seconds = int(text) * 60
    else:
        match = DURATION.match(text)
        if not text or not match:
            raise ValueError(f"not a duration: {text!r}")
        hours, minutes, secs = (int(part or 0) for part in match.groups())
        seconds = hours * 3600 + minutes * 60 + secs
    if not 0 < seconds <= MAX_DURATION_SECONDS:
        raise ValueError(f"duration out of range: {text!r}")
    return seconds


def parse_clock(text: str, now: datetime) -> datetime:
    """"07:30" or "7": the next time the clock shows it."""
    match = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?", text.strip())
    if not match:
        raise ValueError(f"not a time: {text!r}")
    hour, minute = int(match.group(1)), int(match.group(2) or 0)
    if hour > 23 or minute > 59:
        raise ValueError(f"not a time: {text!r}")
    when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return when if when > now else when + timedelta(days=1)


@dataclass
class Alarm:
    id: str
    due: float    # epoch seconds
    label: str
    kind: str     # "timer" or "alarm"


class Alarms:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._items: list[Alarm] = []
        try:
            self._items = [Alarm(**item) for item in json.loads(path.read_text())]
        except (OSError, ValueError, TypeError):
            pass

    def add(self, due: float, label: str, kind: str) -> Alarm:
        alarm = Alarm(secrets.token_hex(3), due, label.strip(), kind)
        self._items.append(alarm)
        self._save()
        return alarm

    def pending(self) -> list[Alarm]:
        return sorted(self._items, key=lambda alarm: alarm.due)

    def due(self, now: float) -> list[Alarm]:
        ready = [alarm for alarm in self.pending() if alarm.due <= now]
        if ready:
            self._items = [alarm for alarm in self._items if alarm.due > now]
            self._save()
        return ready

    def cancel(self, which: str) -> int:
        """By id, by label (any case) or "all"; returns how many went."""
        which = which.strip().lower()
        keep = [alarm for alarm in self._items
                if not (which == "all" or alarm.id == which or (which and alarm.label.lower() == which))]
        removed = len(self._items) - len(keep)
        self._items = keep
        self._save()
        return removed

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps([asdict(alarm) for alarm in self._items]))
        temporary.replace(self.path)
