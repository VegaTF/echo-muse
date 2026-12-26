"""Timers and alarms that ring on the speaker, kept on disk so a restart does not lose them."""
import json
import re
import secrets
import unicodedata
from dataclasses import asdict, dataclass, replace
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


DAY_NAMES = {"lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3, "viernes": 4, "sabado": 5, "domingo": 6,
             "l": 0, "m": 1, "x": 2, "j": 3, "v": 4, "s": 5, "d": 6}
DAY_SETS = {"diario": "0123456", "todos los dias": "0123456", "cada dia": "0123456", "laborables": "01234",
            "entre semana": "01234", "l-v": "01234", "fin de semana": "56", "finde": "56"}


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.strip().lower())
    return "".join(char for char in text if not unicodedata.combining(char))


def parse_days(text: str) -> str:
    """Weekdays as digits, Monday 0: "laborables" -> "01234", "lunes,miércoles" -> "02"."""
    text = _plain(text)
    if text in DAY_SETS:
        return DAY_SETS[text]
    names = re.split(r"[,\s]+(?:y\s+)?", text)
    if not text or any(name not in DAY_NAMES for name in names):
        raise ValueError(f"not a set of days: {text!r}")
    return "".join(sorted({str(DAY_NAMES[name]) for name in names}))


def next_on_days(clock: str, days: str, now: datetime) -> datetime:
    """The next time the clock shows `clock` on one of `days`, after `now`."""
    when = parse_clock(clock, now)
    while str(when.weekday()) not in days:
        when += timedelta(days=1)
    return when


@dataclass
class Alarm:
    id: str
    due: float    # epoch seconds
    label: str
    kind: str     # "timer", "alarm", "reminder" (said, no ringing) or "action" (a smart home request, silent)
    clock: str = ""  # repeating alarms: the time of day...
    days: str = ""   # ...and the weekdays, Monday 0; empty for a one-off
    action: dict | None = None  # kind "action": the control request it runs


class Alarms:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._items: list[Alarm] = []
        try:
            self._items = [Alarm(**item) for item in json.loads(path.read_text())]
        except (OSError, ValueError, TypeError):
            pass

    def add(self, due: float, label: str, kind: str, clock: str = "", days: str = "",
            action: dict | None = None) -> Alarm:
        alarm = Alarm(secrets.token_hex(3), due, label.strip(), kind, clock, days, action)
        self._items.append(alarm)
        self._save()
        return alarm

    def pending(self) -> list[Alarm]:
        return sorted(self._items, key=lambda alarm: alarm.due)

    def due(self, now: float) -> list[Alarm]:
        ready = [alarm for alarm in self.pending() if alarm.due <= now]
        if ready:
            self._items = [alarm for alarm in self._items if alarm.due > now]
            for alarm in ready:
                if alarm.days:  # a repeating alarm comes back on its next day
                    after = datetime.fromtimestamp(max(now, alarm.due))
                    following = next_on_days(alarm.clock, alarm.days, after).timestamp()
                    self._items.append(replace(alarm, due=following))
            self._save()
        return ready

    def skip(self, which: str, now: datetime | None = None) -> int:
        """Skips the next ringing only: a repeating alarm moves to its following day, a one-off one goes."""
        which = which.strip().lower()
        skipped = 0
        for alarm in list(self._items):
            if alarm.id != which and alarm.label.lower() != which:
                continue
            skipped += 1
            if alarm.days:
                after = max(now or datetime.now(), datetime.fromtimestamp(alarm.due))
                alarm.due = next_on_days(alarm.clock, alarm.days, after).timestamp()
            else:
                self._items.remove(alarm)
        self._save()
        return skipped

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
