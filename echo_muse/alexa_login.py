"""Logs in to the owner's Amazon account once, for the smart home devices (`altavoz casa`). The password is typed
here and never stored: only Amazon's login token is kept, readable by root alone.

    sudo echo-muse-alexa-login
"""
import asyncio
import getpass
import json
import os
import sys

from pathlib import Path

CONF = Path("/etc/echo-muse/echo-muse.conf")


def state_dir() -> Path:
    """STATE_DIR as the service sees it (its configuration file), without the rest of the settings."""
    value = os.environ.get("STATE_DIR")
    if not value and CONF.exists():
        for line in CONF.read_text().splitlines():
            key, sep, rest = line.partition("=")
            if sep and key.strip() == "STATE_DIR":
                value = rest.strip()
    return Path(value or "/var/lib/echo-muse")


async def login(path, email: str, password: str, code: str) -> None:
    """Also what the panel runs: the password goes to Amazon and nowhere else."""
    from aiohttp import ClientSession
    from aioamazondevices.api import AmazonEchoApi
    from aioamazondevices.structures import AmazonSaveDataConfig
    work = path.parent / "alexa-cache"
    work.mkdir(mode=0o700, parents=True, exist_ok=True)
    async with ClientSession() as session:
        api = AmazonEchoApi(session, email, password, save_data=AmazonSaveDataConfig(work))
        data = await api.login.login_mode_interactive(code)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"email": email, "login": data}))
    os.chmod(temporary, 0o600)
    temporary.replace(path)


def main() -> None:
    if os.geteuid() != 0:
        sys.exit("Ejecútalo con sudo: la sesión se guarda donde solo la lee el servicio.")
    email = input("Email de Amazon: ").strip()
    password = getpass.getpass("Contraseña de Amazon (no se muestra): ")
    code = input("Código de 6 cifras (app de autenticación o SMS): ").strip()
    path = state_dir() / "alexa-login.json"
    asyncio.run(login(path, email, password, code))
    print(f"Sesión guardada en {path}. El puente la usa en la siguiente orden de casa.")


if __name__ == "__main__":
    main()
