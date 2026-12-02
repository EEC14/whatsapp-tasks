import os
from dataclasses import dataclass
from pathlib import Path

ENV_FILE = Path(__file__).parent / ".env"


@dataclass(frozen=True)
class Settings:
    db_path: str
    beeper_base_url: str
    beeper_token: str
    beeper_messages_path: str
    telegram_token: str
    telegram_chat_id: str
    ticktick_token: str
    ticktick_project_id: str
    verifier_adapter: str      # "package.module:factory", empty = human-only routing
    worker_adapter: str        # "package.module:factory", empty = no drafts
    extractor_adapter: str     # "package.module:factory", empty = keyword matching
    agent_threshold: float


def load_env(path=ENV_FILE):
    """Reads .env without overriding variables that are already set."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        name, sep, value = line.partition("=")
        if sep and not name.lstrip().startswith("#"):
            os.environ.setdefault(name.strip(), value.strip().strip("'\""))


def load_settings() -> Settings:
    return Settings(
        db_path=os.getenv("DB_PATH", "tasks.db"),
        beeper_base_url=os.getenv("BEEPER_BASE_URL", "http://localhost:23373"),
        beeper_token=os.getenv("BEEPER_TOKEN", ""),
        beeper_messages_path=os.getenv("BEEPER_MESSAGES_PATH", "/v1/messages/search"),
        telegram_token=os.getenv("TELEGRAM_BOT_TOKEN", ""),
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", ""),
        ticktick_token=os.getenv("TICKTICK_ACCESS_TOKEN", ""),
        ticktick_project_id=os.getenv("TICKTICK_PROJECT_ID", ""),
        verifier_adapter=os.getenv("VERIFIER_ADAPTER", ""),
        worker_adapter=os.getenv("WORKER_ADAPTER", ""),
        extractor_adapter=os.getenv("EXTRACTOR_ADAPTER", ""),
        agent_threshold=float(os.getenv("AGENT_CONFIDENCE_THRESHOLD", "0.8")),
    )
