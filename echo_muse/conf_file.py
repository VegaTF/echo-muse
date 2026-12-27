"""The service's configuration file (KEY=value lines), changed in place from the panel: comments and every other line
stay as the owner left them."""
import os
import re
from pathlib import Path

KEY_LINE = re.compile(r"^\s*(#\s*)?([A-Z_][A-Z0-9_]*)=(.*)$")


def read(path: Path) -> dict[str, str]:
    """The active values; a commented-out line is not one."""
    values = {}
    for line in path.read_text().splitlines():
        match = KEY_LINE.match(line)
        if match and not match.group(1):
            values[match.group(2)] = match.group(3).strip().strip('"')
    return values


def update(path: Path, changes: dict[str, str | None]) -> None:
    """Sets each key to its value, or comments it out with None (kept, to switch on again). A new key goes at the end."""
    lines, done = path.read_text().splitlines(), set()
    for index, line in enumerate(lines):
        match = KEY_LINE.match(line)
        if not match or match.group(2) not in changes:
            continue
        key, old = match.group(2), match.group(3)
        value = changes[key]
        if key in done:
            continue
        if value is None:
            lines[index] = f"#{key}={old}" if not match.group(1) else line
        else:
            lines[index] = f"{key}={value}"
        done.add(key)
    lines += [f"{key}={value}" for key, value in changes.items() if key not in done and value is not None]
    temporary = path.with_suffix(".tmp")
    temporary.write_text("\n".join(lines) + "\n")
    os.chmod(temporary, 0o600)
    temporary.replace(path)


def commented(path: Path) -> dict[str, str]:
    """The values of commented-out keys: what a switched-off setting goes back to."""
    values = {}
    for line in path.read_text().splitlines():
        match = KEY_LINE.match(line)
        if match and match.group(1):
            values[match.group(2)] = match.group(3).strip().strip('"')
    return values
