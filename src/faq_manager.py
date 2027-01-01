"""FAQ CRUD management module.

Provides FAQManager class for creating, reading, updating, and deleting
FAQ items, with atomic file writes and SQLite-based change history tracking.
"""

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from src.faq_file import edit_faq_file, read_faq_file
from src.utils import load_json


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

VALID_CATEGORIES = [c["code"] for c in load_json("config/chatbot_config.json")["categories"]]

REQUIRED_FIELDS = ["category", "question", "answer"]


class FAQManager:
    """Manages FAQ items with CRUD operations, atomic persistence, and history."""

    def __init__(self, faq_path: str | None = None, history_db_path: str | None = None):
        self.faq_path = faq_path or os.path.join(BASE_DIR, "data", "faq.json")
        self.history_db_path = history_db_path or os.path.join(BASE_DIR, "logs", "faq_history.db")
        self._init_history_db()
        self._load()

    def _init_history_db(self):
        """Create the history table if it does not exist."""
        os.makedirs(os.path.dirname(self.history_db_path), exist_ok=True)
        conn = sqlite3.connect(self.history_db_path)
        try:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS faq_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    faq_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    old_data TEXT,
                    new_data TEXT,
                    timestamp TEXT NOT NULL,
                    user TEXT DEFAULT 'admin'
                )"""
            )
            conn.commit()
        finally:
            conn.close()

    def _load(self) -> list[dict]:
        """Read current items from the file; other server processes edit it too."""
        return read_faq_file(self.faq_path)["items"]

    @contextmanager
    def _editing(self):
        """Yield the latest items for modification and save them under a lock."""
        with edit_faq_file(self.faq_path) as data:
            yield data["items"]
            data["last_updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def list_all(self) -> list[dict]:
        """Return all FAQ items with metadata."""
        items = []
        for item in self._load():
            enriched = dict(item)
            enriched["keywords_count"] = len(item.get("keywords", []))
            enriched["last_modified"] = self._get_last_modified(item["id"])
            items.append(enriched)
        return items

    def get(self, faq_id: str) -> dict | None:
        """Return a single FAQ item by ID, or None."""
        for item in self._load():
            if item.get("id") == faq_id:
                enriched = dict(item)
                enriched["last_modified"] = self._get_last_modified(faq_id)
                return enriched
        return None

    def create(self, item: dict) -> dict:
        """Validate and add a new FAQ item. Returns the created item.

        Raises ValueError on validation failure or duplicate ID.
        """
        self._validate(item)
        with self._editing() as items:
            existing_ids = {it.get("id") for it in items}

            # Assign next ID if not provided
            faq_id = item.get("id")
            if not faq_id:
                faq_id = self._next_id(existing_ids)
                item["id"] = faq_id

            if faq_id in existing_ids:
                raise ValueError(f"FAQ ID '{faq_id}' already exists")

            new_item = self._normalize(item)
            items.append(new_item)
        self._log_change("create", faq_id, None, new_item)
        return dict(new_item)

    def update(self, faq_id: str, item: dict) -> dict:
        """Validate and update an existing FAQ item. Returns updated item.

        Raises ValueError on validation failure.
        Raises KeyError if faq_id not found.
        """
        self._validate(item)
        with self._editing() as items:
            idx = self._find_index(items, faq_id)
            old_item = items[idx]
            updated = self._normalize(item)
            updated["id"] = faq_id  # preserve original ID
            items[idx] = updated
        self._log_change("update", faq_id, old_item, updated)
        return dict(updated)

    def delete(self, faq_id: str) -> dict:
        """Remove a FAQ item. Returns the deleted item.

        Raises KeyError if faq_id not found.
        """
        with self._editing() as items:
            old_item = items.pop(self._find_index(items, faq_id))
        self._log_change("delete", faq_id, old_item, None)
        return dict(old_item)

    def replace_all(self, new_items: list[dict]) -> None:
        """Replace every FAQ item in one save, so nobody sees a half-restored list.

        Raises ValueError, without changing anything, if any item is invalid.
        """
        for item in new_items:
            self._validate(item)
        restored = [self._normalize(item) for item in new_items]
        with self._editing() as items:
            before = {it["id"]: it for it in items}
            items[:] = restored
        after = {it["id"]: it for it in restored}
        for faq_id in before.keys() - after.keys():
            self._log_change("delete", faq_id, before[faq_id], None)
        for faq_id, item in after.items():
            old = before.get(faq_id)
            if old != item:
                self._log_change("update" if old else "create", faq_id, old, item)

    def get_history(self, faq_id: str) -> list[dict]:
        """Return change history for a FAQ item."""
        conn = sqlite3.connect(self.history_db_path)
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                "SELECT * FROM faq_history WHERE faq_id = ? ORDER BY timestamp DESC",
                (faq_id,),
            ).fetchall()
            result = []
            for row in rows:
                entry = dict(row)
                if entry.get("old_data"):
                    entry["old_data"] = json.loads(entry["old_data"])
                if entry.get("new_data"):
                    entry["new_data"] = json.loads(entry["new_data"])
                result.append(entry)
            return result
        finally:
            conn.close()

    # --- internal helpers ---

    @staticmethod
    def _find_index(items: list[dict], faq_id: str) -> int:
        for i, item in enumerate(items):
            if item.get("id") == faq_id:
                return i
        raise KeyError(f"FAQ ID '{faq_id}' not found")

    @staticmethod
    def _next_id(existing: set) -> str:
        """Generate the next alphabetical ID (A, B, ... Z, AA, AB, ...)."""
        # Try single letters first, then double
        for length in range(1, 4):
            for i in range(26 ** length):
                candidate = ""
                val = i
                for _ in range(length):
                    candidate = chr(ord("A") + val % 26) + candidate
                    val //= 26
                if candidate not in existing:
                    return candidate
        raise ValueError("Cannot generate next ID")

    @staticmethod
    def _map_v4_fields(item: dict) -> dict:
        """Map v4.0 field names to legacy names for backward compatibility."""
        mapped = dict(item)
        if "canonical_question" in mapped and "question" not in mapped:
            mapped["question"] = mapped["canonical_question"]
        if "answer_long" in mapped and "answer" not in mapped:
            mapped["answer"] = mapped["answer_long"]
        return mapped

    def _validate(self, item: dict):
        """Validate required fields and category."""
        item = self._map_v4_fields(item)
        for field in REQUIRED_FIELDS:
            if not item.get(field):
                raise ValueError(f"Required field '{field}' is missing or empty")

        category = item.get("category", "")
        if category not in VALID_CATEGORIES:
            raise ValueError(
                f"Invalid category '{category}'. Must be one of: {', '.join(VALID_CATEGORIES)}"
            )

    def _normalize(self, item: dict) -> dict:
        """Return a cleaned FAQ item dict with all expected keys."""
        mapped = self._map_v4_fields(item)
        result = {
            "id": mapped.get("id", ""),
            "category": mapped["category"],
            "question": mapped["question"],
            "answer": mapped["answer"],
            "legal_basis": mapped.get("legal_basis", []),
            "notes": mapped.get("notes", ""),
            "keywords": mapped.get("keywords", []),
        }
        # Preserve v4.0 fields if present
        for key in ("canonical_question", "user_variants", "answer_short",
                     "answer_long", "intent_id", "related_faqs"):
            if key in item:
                result[key] = item[key]
        return result

    def _log_change(self, action: str, faq_id: str, old: dict | None, new: dict | None):
        """Record a change in the SQLite history database."""
        conn = sqlite3.connect(self.history_db_path)
        try:
            conn.execute(
                "INSERT INTO faq_history (faq_id, action, old_data, new_data, timestamp) VALUES (?, ?, ?, ?, ?)",
                (
                    faq_id,
                    action,
                    json.dumps(old, ensure_ascii=False) if old else None,
                    json.dumps(new, ensure_ascii=False) if new else None,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def _get_last_modified(self, faq_id: str) -> str | None:
        """Get the timestamp of the most recent change for a FAQ item."""
        conn = sqlite3.connect(self.history_db_path)
        try:
            row = conn.execute(
                "SELECT timestamp FROM faq_history WHERE faq_id = ? ORDER BY timestamp DESC LIMIT 1",
                (faq_id,),
            ).fetchone()
            return row[0] if row else None
        finally:
            conn.close()
