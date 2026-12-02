import os
from dataclasses import dataclass
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


@dataclass(frozen=True)
class Settings:
    db_path: str
    beeper_base_url: str
    beeper_token: str
    telegram_token: str
    telegram_chat_id: str
    ticktick_token: str
    ticktick_project_id: str
    ticktick_client_id: str
    ticktick_client_secret: str
    typesafe_api_key: str
    jev_model: str
    jev_threshold: float
    anthropic_api_key: str     # empty = no drafts
    claude_model: str


def load_env(path=ENV_FILE):
    """Reads .env without overriding variables that are already set."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        name, sep, value = line.partition("=")
        if sep and not name.lstrip().startswith("#"):
            os.environ.setdefault(name.strip(), value.strip().strip("'\""))


def save_env(name, value, path=ENV_FILE):
    """Sets one variable in .env and leaves the other lines alone."""
    lines = path.read_text().splitlines() if path.exists() else []
    kept = [line for line in lines if line.partition("=")[0].strip() != name]
    at = next((i for i, line in enumerate(lines) if line.partition("=")[0].strip() == name), len(kept))
    kept.insert(at, f"{name}={value}")
    path.touch(mode=0o600)
    path.write_text("\n".join(kept) + "\n")


def load_settings() -> Settings:
    load_env()

    def get(name, default=""):
        return os.getenv(name) or default

    return Settings(
        db_path=get("DB_PATH", "tasks.db"),
        beeper_base_url=get("BEEPER_BASE_URL", "http://localhost:23373"),
        beeper_token=get("BEEPER_TOKEN"),
        telegram_token=get("TELEGRAM_BOT_TOKEN"),
        telegram_chat_id=get("TELEGRAM_CHAT_ID"),
        ticktick_token=get("TICKTICK_ACCESS_TOKEN"),
        ticktick_project_id=get("TICKTICK_PROJECT_ID"),
        ticktick_client_id=get("TICKTICK_CLIENT_ID"),
        ticktick_client_secret=get("TICKTICK_CLIENT_SECRET"),
        typesafe_api_key=get("TYPESAFE_API_KEY"),
        jev_model=get("JEV_MODEL", "jev-latest"),
        jev_threshold=float(get("JEV_TASK_THRESHOLD", "0.5")),
        anthropic_api_key=get("ANTHROPIC_API_KEY"),
        claude_model=get("CLAUDE_MODEL", "claude-haiku-5-5"),
    )
