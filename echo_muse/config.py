import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    echo_host: str
    echo_port: int
    muse_vm_id: str
    wake_sensitivity: str
    wake_library: Path
    follow_up_seconds: float
    conversation_seconds: float
    max_call_seconds: float


def load_settings() -> Settings:
    try:
        echo_host = os.environ["ECHO_HOST"]
        muse_vm_id = os.environ["MUSE_VM_ID"]
    except KeyError as missing:
        raise SystemExit(f"Missing environment variable {missing}; see .env.example") from None
    return Settings(
        echo_host=echo_host,
        echo_port=int(os.environ.get("ECHO_PORT", "16700")),
        muse_vm_id=muse_vm_id,
        wake_sensitivity=os.environ.get("WAKE_SENSITIVITY", "default"),
        wake_library=Path(os.environ.get(
            "WAKE_LIBRARY", PROJECT_ROOT / "build" / "wakeword" / "libmuse_wakeword.so")),
        follow_up_seconds=float(os.environ.get("FOLLOW_UP_SECONDS", "5")),
        conversation_seconds=float(os.environ.get("CONVERSATION_SECONDS", "15")),
        max_call_seconds=float(os.environ.get("MAX_CALL_SECONDS", "1800")),
    )
