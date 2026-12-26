import asyncio
import logging

from .bridge import Bridge
from .config import load_settings
from .muse import MuseLink


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = load_settings()
    bridge = Bridge(settings, MuseLink(settings.muse_vm_id))
    asyncio.run(bridge.serve_forever())


if __name__ == "__main__":
    main()
