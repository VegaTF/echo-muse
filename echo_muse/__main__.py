import asyncio
import logging

from .bridge import Bridge
from .config import load_settings
from .muse import MuseLink


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = load_settings()
    # DEBUG adds what Muse says to the log: for checking its manners, not to keep (it may be personal)
    logging.getLogger("echo_muse").setLevel(settings.log_level)
    bridge = Bridge(settings, MuseLink(settings.muse_vm_id, settings.state_dir / "muse-chat"))
    asyncio.run(bridge.serve_forever())


if __name__ == "__main__":
    main()
