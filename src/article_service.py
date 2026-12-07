"""Layanan manajemen artikel berbasis Polyglot Persistence (MySQL + MongoDB)."""

from __future__ import annotations

from typing import Any

from src.db_connection import get_mongo_db, mysql_connection
from src.log_service import log_activity

VALID_STATUSES = frozenset({"draft", "published", "archived"})

_ARTICLE_METADATA_SQL = """
    SELECT
        a.id,
        a.author_id,
        a.category_id,
        a.slug,
        a.status,
        a.created_at,
        a.updated_at,
        u.full_name AS author_name,
        c.name AS category_name
    FROM articles a
    JOIN users u ON a.author_id = u.id
    JOIN categories c ON a.category_id = c.id
"""


def _validate_status(status: str) -> None:
    """Memastikan nilai status sesuai dengan ENUM tabel articles di MySQL."""
    if status not in VALID_STATUSES:
        allowed = ", ".join(sorted(VALID_STATUSES))
        raise ValueError(f"Status '{status}' tidak valid. Pilihan yang tersedia: {allowed}.")


def create_article(
    author_id: int,
    category_id: int,
    slug: str,
    status: str,
    content_payload: dict[str, Any],
) -> int:
    """Membuat artikel baru secara atomik lintas MySQL dan MongoDB dengan compensating rollback."""
    _validate_status(status)
    if not slug or not slug.strip():
        raise ValueError("slug tidak boleh kosong.")

    mongo_db = get_mongo_db()
    article_id: int

    with mysql_connection() as conn:
        try:
            conn.begin()
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO articles (author_id, category_id, slug, status)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (author_id, category_id, slug.strip(), status),
                )
                article_id = int(cursor.lastrowid)

            mongo_doc = dict(content_payload)
            mongo_doc.pop("_id", None)
            mongo_doc["article_id"] = article_id

            mongo_db.article_contents.insert_one(mongo_doc)
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    judul = content_payload.get("judul")
    judul_awal = judul.get("latin") if isinstance(judul, dict) else None
    log_activity(
        event_type="CREATE_ARTICLE",
        user_id=author_id,
        article_id=article_id,
        metadata={
            "judul_awal": judul_awal,
            "status_publikasi": status,
        },
    )
    return article_id


def get_article_detail(
    article_id: int,
    viewer_user_id: int | None = None,
) -> dict[str, Any] | None:
    """Mengambil detail lengkap artikel melalui Application-Level Join (MySQL + MongoDB)."""
    with mysql_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(f"{_ARTICLE_METADATA_SQL} WHERE a.id = %s", (article_id,))
            mysql_row = cursor.fetchone()

    if mysql_row is None:
        return None

    mongo_db = get_mongo_db()
    mongo_doc = mongo_db.article_contents.find_one(
        {"article_id": article_id},
        {"_id": 0},
    )

    merged: dict[str, Any] = {**mysql_row, **(mongo_doc or {})}
    merged.setdefault("article_id", mysql_row["id"])

    log_activity(
        event_type="VIEW_ARTICLE",
        user_id=viewer_user_id,
        article_id=article_id,
        metadata={"slug": mysql_row["slug"]},
    )
    return merged


def update_article(
    article_id: int,
    editor_user_id: int,
    updated_fields: dict[str, Any],
    new_status: str | None = None,
) -> bool:
    """Memperbarui status artikel (MySQL) dan/atau field konten (MongoDB), lalu mencatat log."""
    if new_status is not None:
        _validate_status(new_status)

    safe_fields = {
        key: value
        for key, value in updated_fields.items()
        if key not in {"_id", "article_id"}
    }
    if new_status is None and not safe_fields:
        return False

    mongo_db = get_mongo_db()

    with mysql_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT id FROM articles WHERE id = %s", (article_id,))
            if cursor.fetchone() is None:
                return False

        try:
            conn.begin()
            if new_status is not None:
                with conn.cursor() as cursor:
                    cursor.execute(
                        "UPDATE articles SET status = %s WHERE id = %s",
                        (new_status, article_id),
                    )

            if safe_fields:
                mongo_db.article_contents.update_one(
                    {"article_id": article_id},
                    {"$set": safe_fields},
                )

            conn.commit()
        except Exception:
            conn.rollback()
            raise

    changed_keys = list(safe_fields.keys())
    log_metadata: dict[str, Any] = {"field_diubah": changed_keys}
    if new_status is not None:
        log_metadata["status_baru"] = new_status

    log_activity(
        event_type="UPDATE_ARTICLE",
        user_id=editor_user_id,
        article_id=article_id,
        metadata=log_metadata,
    )
    return True


def delete_article(article_id: int, user_id: int) -> bool:
    """Menghapus artikel dari MongoDB dan MySQL secara sinkron sambil mempertahankan jejak audit."""
    with mysql_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT id, slug FROM articles WHERE id = %s", (article_id,))
            existing_row = cursor.fetchone()

    if existing_row is None:
        return False

    mongo_db = get_mongo_db()
    existing_mongo_doc = mongo_db.article_contents.find_one({"article_id": article_id})
    mongo_db.article_contents.delete_one({"article_id": article_id})

    with mysql_connection() as conn:
        try:
            conn.begin()
            with conn.cursor() as cursor:
                cursor.execute("DELETE FROM articles WHERE id = %s", (article_id,))
            conn.commit()
        except Exception:
            conn.rollback()
            if existing_mongo_doc is not None:
                mongo_db.article_contents.insert_one(existing_mongo_doc)
            raise

    log_activity(
        event_type="DELETE_ARTICLE",
        user_id=user_id,
        article_id=article_id,
        metadata={"slug": existing_row["slug"]},
    )
    return True


def search_articles(
    category_id: int | None = None,
    keyword: str | None = None,
) -> list[dict[str, Any]]:
    """Mencari artikel berdasarkan kategori (MySQL) dan kata kunci teks (MongoDB), lalu join."""
    mongo_filter: dict[str, Any] = {}

    if category_id is not None:
        with mysql_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT id FROM articles WHERE category_id = %s",
                    (category_id,),
                )
                category_rows = cursor.fetchall()

        category_ids = [row["id"] for row in category_rows]
        if not category_ids:
            return []
        mongo_filter["article_id"] = {"$in": category_ids}

    clean_keyword = keyword.strip() if keyword else ""
    mongo_db = get_mongo_db()

    if clean_keyword:
        mongo_filter["$text"] = {"$search": clean_keyword}
        cursor = mongo_db.article_contents.find(
            mongo_filter,
            {"_id": 0, "score": {"$meta": "textScore"}},
        ).sort([("score", {"$meta": "textScore"})])
    else:
        cursor = mongo_db.article_contents.find(mongo_filter, {"_id": 0})

    mongo_docs = list(cursor)
    if not mongo_docs:
        return []

    article_ids = [doc["article_id"] for doc in mongo_docs if "article_id" in doc]
    if not article_ids:
        return []

    placeholders = ", ".join(["%s"] * len(article_ids))
    with mysql_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                f"{_ARTICLE_METADATA_SQL} WHERE a.id IN ({placeholders})",
                tuple(article_ids),
            )
            mysql_rows = cursor.fetchall()

    metadata_by_id = {row["id"]: row for row in mysql_rows}

    results: list[dict[str, Any]] = []
    for doc in mongo_docs:
        aid = doc.get("article_id")
        mysql_meta = metadata_by_id.get(aid)
        if mysql_meta is not None:
            results.append({**mysql_meta, **doc})

    if not clean_keyword:
        results.sort(key=lambda item: item["created_at"], reverse=True)

    return results


def list_users() -> list[dict[str, Any]]:
    """Mengambil daftar pengguna dari MySQL untuk pilihan penulis/editor/pembaca."""
    with mysql_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT id, username, full_name, email, role FROM users ORDER BY id ASC"
            )
            return list(cursor.fetchall())


def list_categories() -> list[dict[str, Any]]:
    """Mengambil daftar kategori artikel dari MySQL."""
    with mysql_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT id, name, slug, description FROM categories ORDER BY id ASC"
            )
            return list(cursor.fetchall())
