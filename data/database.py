"""MongoDB and SQLite persistence (port of Data/Database.go)."""

from __future__ import annotations

import json
import logging
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger(__name__)

_client: Any = None
_session: Any = None
db: Any = None
users_collection: Any = None
players_collection: Any = None
_object_id_process = secrets.token_bytes(5)
_object_id_counter = secrets.randbits(24)
_object_id_lock = threading.Lock()


class SQLiteDatabase:
    """Small document-store adapter for the server's existing Mongo-style model calls."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path, check_same_thread=False)
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS documents "
            "(collection TEXT NOT NULL, id TEXT NOT NULL, data TEXT NOT NULL, "
            "PRIMARY KEY (collection, id))"
        )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS unique_values "
            "(collection TEXT NOT NULL, field TEXT NOT NULL, value TEXT NOT NULL, "
            "document_id TEXT NOT NULL, UNIQUE (collection, field, value))"
        )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS unique_indexes "
            "(collection TEXT NOT NULL, field TEXT NOT NULL, PRIMARY KEY (collection, field))"
        )
        self.lock = threading.RLock()

    def __getitem__(self, name: str) -> "SQLiteCollection":
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise ValueError("Invalid collection name")
        return SQLiteCollection(self, name)

    def close(self) -> None:
        with self.lock:
            self.connection.close()


class SQLiteCollection:
    def __init__(self, database: SQLiteDatabase, name: str) -> None:
        self.database = database
        self.name = name

    def _documents(self) -> list[tuple[str, dict[str, Any]]]:
        rows = self.database.connection.execute(
            "SELECT id, data FROM documents WHERE collection = ?", (self.name,)
        )
        return [(key, json.loads(value)) for key, value in rows]

    @staticmethod
    def _matches(document: dict[str, Any], query: dict[str, Any]) -> bool:
        return all(document.get(key) == value for key, value in query.items())

    def count_documents(self, query: dict[str, Any]) -> int:
        with self.database.lock:
            return sum(self._matches(document, query) for _, document in self._documents())

    def find_one(self, query: dict[str, Any]) -> Optional[dict[str, Any]]:
        with self.database.lock:
            for _, document in self._documents():
                if self._matches(document, query):
                    return document
        return None

    def create_index(self, field: str, unique: bool = False, **_: Any) -> None:
        if not unique:
            return
        with self.database.lock, self.database.connection:
            docs = self._documents()
            values = [(doc[field], key) for key, doc in docs if field in doc]
            if len({str(value) for value, _ in values}) != len(values):
                raise ValueError(f"Duplicate values prevent unique index on {field}")
            self.database.connection.execute(
                "INSERT OR IGNORE INTO unique_indexes (collection, field) VALUES (?, ?)",
                (self.name, field),
            )
            self.database.connection.executemany(
                "INSERT OR IGNORE INTO unique_values "
                "(collection, field, value, document_id) VALUES (?, ?, ?, ?)",
                [(self.name, field, str(value), key) for value, key in values],
            )

    def _insert(self, document: dict[str, Any]) -> None:
        key = str(document["_id"])
        data = json.dumps(document, separators=(",", ":"))
        self.database.connection.execute(
            "INSERT INTO documents (collection, id, data) VALUES (?, ?, ?)",
            (self.name, key, data),
        )
        for (field,) in self.database.connection.execute(
            "SELECT field FROM unique_indexes WHERE collection = ?", (self.name,)
        ):
            if field in document:
                self.database.connection.execute(
                    "INSERT INTO unique_values "
                    "(collection, field, value, document_id) VALUES (?, ?, ?, ?)",
                    (self.name, field, str(document[field]), key),
                )

    def insert_one(self, document: dict[str, Any]) -> None:
        if "_id" not in document:
            raise ValueError("Document requires an _id")
        with self.database.lock, self.database.connection:
            self._insert(document)

    def replace_one(
        self, query: dict[str, Any], document: dict[str, Any], upsert: bool = False
    ) -> None:
        with self.database.lock, self.database.connection:
            current = next(
                (key for key, existing in self._documents() if self._matches(existing, query)),
                None,
            )
            if current is None and not upsert:
                return
            if current is not None:
                self.database.connection.execute(
                    "DELETE FROM unique_values WHERE collection = ? AND document_id = ?",
                    (self.name, current),
                )
                self.database.connection.execute(
                    "DELETE FROM documents WHERE collection = ? AND id = ?",
                    (self.name, current),
                )
            self._insert(document)

    def delete_many(self, query: dict[str, Any]) -> None:
        with self.database.lock, self.database.connection:
            for key, document in self._documents():
                if self._matches(document, query):
                    self.database.connection.execute(
                        "DELETE FROM unique_values WHERE collection = ? AND document_id = ?",
                        (self.name, key),
                    )
                    self.database.connection.execute(
                        "DELETE FROM documents WHERE collection = ? AND id = ?",
                        (self.name, key),
                    )

    def find_one_and_update(
        self,
        query: dict[str, Any],
        update: dict[str, Any],
        upsert: bool = False,
        return_document: Any = False,
    ) -> Optional[dict[str, Any]]:
        with self.database.lock, self.database.connection:
            document = self.find_one(query)
            if document is None:
                if not upsert:
                    return None
                document = dict(query)
                document.setdefault("_id", new_id())
            else:
                document = dict(document)
            for key, value in update.get("$inc", {}).items():
                document[key] = document.get(key, 0) + value
            self.replace_one(query, document, upsert=True)
            return document if return_document else None


def initialize_database(uri: str = "mongodb://localhost:27017/") -> None:
    global _client, _session, db
    from pymongo import MongoClient

    log.info("Connecting to MongoDB...")
    _client = MongoClient(uri, serverSelectionTimeoutMS=5000)
    _client.admin.command("ping")
    _session = _client
    db = _client["SGEmu"]
    log.info("Connected!")


def initialize_sqlite_database(path: str | Path) -> None:
    global _client, _session, db
    close_database()
    db = SQLiteDatabase(path)
    _client = None
    _session = None


def create_database() -> None:
    global users_collection, players_collection
    if db is None:
        raise RuntimeError("initialize_database first")
    users_collection = db["Users"]
    players_collection = db["Players"]
    users_collection.create_index("user", unique=True, background=True)
    users_collection.create_index("email", unique=True, background=True)
    players_collection.create_index("userid", unique=True, background=True)
    n = users_collection.count_documents({})
    log.info("%d Users found!", n)


def close_database() -> None:
    global _client, _session, db, users_collection, players_collection
    if isinstance(db, SQLiteDatabase):
        db.close()
    if _client is not None:
        _client.close()
    _client = None
    _session = None
    db = None
    users_collection = None
    players_collection = None


def clear_database() -> None:
    if users_collection is not None:
        users_collection.delete_many({})
    if players_collection is not None:
        players_collection.delete_many({})


def new_id() -> str:
    """Generate a 24-digit hex id with the timestamp layout used by ObjectId."""
    global _object_id_counter
    with _object_id_lock:
        _object_id_counter = (_object_id_counter + 1) & 0xFFFFFF
        counter = _object_id_counter
    timestamp = int(time.time()).to_bytes(4, "big")
    return (timestamp + _object_id_process + counter.to_bytes(3, "big")).hex()


def new_iid(collection: Any) -> int:
    """Auto-increment counter in collection (matches Go NewIID intent)."""
    doc = collection.find_one_and_update(
        {"_id": "users"},
        {"$inc": {"seq": 1}},
        upsert=True,
        return_document=True,
    )
    if doc is None:
        return 0
    return int(doc.get("seq", 0))


def add_auto_incrementing_field(collection: Any) -> None:
    if collection.count_documents({"_id": "users"}) > 0:
        return
    collection.insert_one({"_id": "users", "seq": 0})
