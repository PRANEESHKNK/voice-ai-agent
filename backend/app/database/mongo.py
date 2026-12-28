"""MongoDB access for conversation data and agent logs.

PostgreSQL holds the facts that the business runs on. MongoDB holds the story of
how the agents got there. So a failed MongoDB write is logged and reported by the
health check, but it never undoes a booking.
"""

import logging
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.errors import PyMongoError

from app.config.settings import get_settings

logger = logging.getLogger(__name__)


class AgentLog:
    """The five collections written by the agents."""

    def __init__(self, url: str, database: str) -> None:
        self.client: MongoClient = MongoClient(url, serverSelectionTimeoutMS=3000, tz_aware=True)
        self.db = self.client[database]

    def prepare(self) -> None:
        try:
            self.db.call_transcripts.create_index([("call_id", ASCENDING)], unique=True)
            self.db.extracted_details.create_index([("call_id", ASCENDING)], unique=True)
            self.db.agent_decisions.create_index([("created_at", DESCENDING)])
            self.db.human_escalations.create_index([("status", ASCENDING), ("priority", ASCENDING)])
            self.db.execution_runs.create_index([("call_id", ASCENDING), ("created_at", ASCENDING)])
        except PyMongoError:
            logger.exception("MongoDB is not reachable; agent logs will be missing")

    def is_up(self) -> bool:
        try:
            self.client.admin.command("ping")
            return True
        except PyMongoError:
            return False

    def insert(self, collection: str, document: dict[str, Any]) -> bool:
        try:
            self.db[collection].insert_one({**document, "created_at": datetime.now(UTC)})
            return True
        except PyMongoError:
            logger.exception("Could not write to MongoDB collection %s", collection)
            return False

    def save_for_call(self, collection: str, call_id: str, fields: dict[str, Any]) -> bool:
        """Keep one document per call and update it as the call goes on."""
        now = datetime.now(UTC)
        try:
            self.db[collection].update_one(
                {"call_id": call_id},
                {"$set": {**fields, "updated_at": now}, "$setOnInsert": {"created_at": now}},
                upsert=True,
            )
            return True
        except PyMongoError:
            logger.exception("Could not write to MongoDB collection %s", collection)
            return False

    def clear(self) -> None:
        for name in ("call_transcripts", "extracted_details", "agent_decisions",
                     "human_escalations", "execution_runs"):
            self.db[name].delete_many({})


@lru_cache
def get_agent_log() -> AgentLog:
    settings = get_settings()
    return AgentLog(settings.mongo_url, settings.mongo_database)
