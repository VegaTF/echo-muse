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
    quiet_hours: str = "23:00-08:00"
    presence_hosts: tuple[str, ...] = ()
    state_dir: Path = Path("/var/lib/echo-muse")
    echo_adb: str = ""
    control_socket: Path = Path("/run/echo-muse/control.sock")
    panel_port: int = 8780  # 0: no panel
    panel_host: str = "0.0.0.0"
    conf_file: Path = Path("/etc/echo-muse/echo-muse.conf")  # what the panel changes
    music_assistant_url: str = "http://127.0.0.1:8095"  # its music services, managed from the panel
    music_player: str = ""  # this Echo's name in Music Assistant; needed only when it sees more than one Echo
    log_level: str = "INFO"  # DEBUG also logs what Muse says
    alexa_login: Path | None = None  # one Amazon login for every Echo; STATE_DIR/alexa-login.json when unset
    save_false_wakes: bool = False
    notify_command: str = ""
    wake_model: Path | None = None  # an openWakeWord model in place of the SDK's "Hey Muse"
    wake_verifier: Path | None = None  # its speaker verifier, trained on the owner's recordings
    shadow_wake_model: Path | None = None  # a model that only logs where it would have woken the speaker
    second_wake_model: Path | None = None  # a model that wakes it too, beside "Hey Muse", and gathers its training
    hey_muse: bool = True  # off leaves the second model alone, if there is one


def load_settings() -> Settings:
    try:
        echo_host = os.environ["ECHO_HOST"]
    except KeyError as missing:
        raise SystemExit(f"Missing environment variable {missing}; see .env.example") from None
    return Settings(
        echo_host=echo_host,
        echo_port=int(os.environ.get("ECHO_PORT", "16700")),
        muse_vm_id=os.environ.get("MUSE_VM_ID", ""),  # empty: the account's only Muse
        wake_sensitivity=os.environ.get("WAKE_SENSITIVITY", "default"),
        wake_library=Path(os.environ.get(
            "WAKE_LIBRARY", PROJECT_ROOT / "build" / "wakeword" / "libmuse_wakeword.so")),
        wake_model=_optional_path("WAKE_MODEL"),
        wake_verifier=_optional_path("WAKE_VERIFIER"),
        shadow_wake_model=_optional_path("SHADOW_WAKE_MODEL"),
        second_wake_model=_optional_path("SECOND_WAKE_MODEL"),
        follow_up_seconds=float(os.environ.get("FOLLOW_UP_SECONDS", "5")),
        conversation_seconds=float(os.environ.get("CONVERSATION_SECONDS", "15")),
        max_call_seconds=float(os.environ.get("MAX_CALL_SECONDS", "1800")),
        quiet_hours=os.environ.get("QUIET_HOURS", "23:00-08:00"),
        presence_hosts=tuple(host for host in os.environ.get("PRESENCE_HOSTS", "").split(",") if host.strip()),
        state_dir=Path(os.environ.get("STATE_DIR", "/var/lib/echo-muse")),
        control_socket=Path(os.environ.get("CONTROL_SOCKET", "/run/echo-muse/control.sock")),
        alexa_login=_optional_path("ALEXA_LOGIN"),
        panel_port=int(os.environ.get("PANEL_PORT") or 8780),
        panel_host=os.environ.get("PANEL_HOST") or "0.0.0.0",
        conf_file=Path(os.environ.get("CONF_FILE") or "/etc/echo-muse/echo-muse.conf"),
        music_assistant_url=os.environ.get("MUSIC_ASSISTANT_URL") or "http://127.0.0.1:8095",
        music_player=os.environ.get("MUSIC_PLAYER", ""),
        log_level=log_level(os.environ.get("LOG_LEVEL", "")),
        echo_adb=os.environ.get("ECHO_ADB") or f"{echo_host}:5555",
        notify_command=os.environ.get("NOTIFY_COMMAND", ""),
        save_false_wakes=os.environ.get("SAVE_FALSE_WAKES", "0").lower() in ("1", "true", "yes"),
        hey_muse=os.environ.get("HEY_MUSE", "1").lower() not in ("0", "false", "no"),
    )


def _optional_path(name: str) -> Path | None:
    return Path(os.environ[name]) if os.environ.get(name) else None


def log_level(value: str) -> str:
    """A level logging knows, else INFO: a typo in the settings must not stop the speaker."""
    value = value.strip().upper()
    return value if value in ("DEBUG", "INFO", "WARNING", "ERROR") else "INFO"
