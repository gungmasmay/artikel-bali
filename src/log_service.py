"""Layanan pencatatan dan query log aktivitas pengguna (MongoDB activity_logs)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pymongo import DESCENDING

from src.db_connection import get_mongo_db


def _serialize_log(doc: dict[str, Any]) -> dict[str, Any]:
    """Mengubah ObjectId MongoDB menjadi string agar aman diserialisasi."""
    serialized = dict(doc)
    if "_id" in serialized:
        serialized["_id"] = str(serialized["_id"])
    return serialized


def log_activity(
    event_type: str,
    user_id: int | None,
    article_id: int | None = None,
    metadata: dict[str, Any] | None = None,
) -> str:
    """Menyisipkan dokumen log baru ke collection activity_logs dengan timestamp UTC saat ini."""
    if not event_type or not event_type.strip():
        raise ValueError("event_type tidak boleh kosong.")

    log_doc: dict[str, Any] = {
        "event_type": event_type.strip(),
        "user_id": user_id,
        "timestamp": datetime.now(timezone.utc),
    }
    if article_id is not None:
        log_doc["article_id"] = article_id
    if metadata is not None:
        log_doc["metadata"] = metadata

    db = get_mongo_db()
    result = db.activity_logs.insert_one(log_doc)
    return str(result.inserted_id)


def get_activity_logs(
    event_type: str | None = None,
    user_id: int | None = None,
    article_id: int | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Mengambil daftar log aktivitas terbaru dengan filter opsional."""
    query: dict[str, Any] = {}
    if event_type is not None:
        query["event_type"] = event_type
    if user_id is not None:
        query["user_id"] = user_id
    if article_id is not None:
        query["article_id"] = article_id

    db = get_mongo_db()
    cursor = (
        db.activity_logs.find(query)
        .sort("timestamp", DESCENDING)
        .limit(max(1, limit))
    )
    return [_serialize_log(doc) for doc in cursor]


def get_logs_by_user(user_id: int, limit: int = 50) -> list[dict[str, Any]]:
    """Mengambil riwayat aktivitas untuk seorang pengguna tertentu."""
    return get_activity_logs(user_id=user_id, limit=limit)


def get_logs_by_article(article_id: int, limit: int = 50) -> list[dict[str, Any]]:
    """Mengambil riwayat aktivitas terkait suatu artikel tertentu."""
    return get_activity_logs(article_id=article_id, limit=limit)
