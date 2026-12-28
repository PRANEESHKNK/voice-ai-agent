"""Application settings. Every secret comes from the environment or the .env file."""

from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = PROJECT_ROOT / "data"

# LangSmith reads os.environ directly, so .env has to be loaded into the process
# and not only into the Settings object below.
load_dotenv(PROJECT_ROOT / ".env")

# Visits always use one of these fixed two-hour slots. Because the slots never
# overlap, "one job per technician per slot" also means "no overlapping jobs".
TIME_SLOTS = ("10:00-12:00", "12:00-14:00", "14:00-16:00", "16:00-18:00")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    database_url: str = "postgresql+psycopg://voice:voice@localhost:5432/voice_agent"
    mongo_url: str = "mongodb://localhost:27017"
    mongo_database: str = "voice_agent"

    # auto = Gemini when a key is present, otherwise the offline rules.
    llm_mode: Literal["auto", "gemini", "offline"] = "auto"
    google_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    gemini_embedding_model: str = "gemini-embedding-2"

    langsmith_tracing: bool = False
    langsmith_api_key: str = ""
    langsmith_project: str = "voice-ai-agent"

    timezone: str = "Asia/Kolkata"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Call policy
    max_call_attempts: int = 3
    retry_after_minutes: int = 30
    max_invalid_inputs: int = 3
    max_failed_clarifications: int = 2
    max_slot_offers: int = 2

    @property
    def use_gemini(self) -> bool:
        return self.llm_mode != "offline" and bool(self.google_api_key)

    @property
    def tracing_ready(self) -> bool:
        return self.langsmith_tracing and bool(self.langsmith_api_key)

    def now(self) -> datetime:
        return datetime.now(ZoneInfo(self.timezone))

    def tomorrow(self) -> date:
        return self.now().date() + timedelta(days=1)


@lru_cache
def get_settings() -> Settings:
    return Settings()
