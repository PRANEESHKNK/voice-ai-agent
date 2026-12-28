"""PostgreSQL engine and sessions."""

from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config.settings import get_settings


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        # Makes CURRENT_DATE in SQL agree with "today" in the application.
        connect_args={"options": f"-c timezone={settings.timezone}", "connect_timeout": 5},
    )


def new_session() -> Session:
    return sessionmaker(get_engine(), expire_on_commit=False)()
