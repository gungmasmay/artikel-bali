"""Modul manajemen koneksi database untuk MySQL (PyMySQL) dan MongoDB (PyMongo)."""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Iterator
from urllib.parse import quote_plus

import pymysql
from dotenv import load_dotenv
from pymongo import ASCENDING, DESCENDING, TEXT, MongoClient
from pymongo.database import Database

load_dotenv()

_mongo_client: MongoClient | None = None


def get_mysql_connection() -> pymysql.connections.Connection:
    """Membuat dan mengembalikan koneksi MySQL baru dengan dukungan penuh UTF-8 (utf8mb4)."""
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST", "localhost"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_USER", "root"),
        password=os.getenv("MYSQL_PASSWORD", ""),
        database=os.getenv("MYSQL_DATABASE", "db_artikel_bali"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
        connect_timeout=10,
    )


@contextmanager
def mysql_connection() -> Iterator[pymysql.connections.Connection]:
    """Context manager untuk memastikan koneksi MySQL selalu ditutup setelah digunakan."""
    conn = get_mysql_connection()
    try:
        yield conn
    finally:
        conn.close()


def _build_mongo_uri() -> str:
    """Mengambil MONGO_URI dari environment atau menyusunnya dari komponen host/port/kredensial."""
    explicit_uri = os.getenv("MONGO_URI", "").strip()
    if explicit_uri:
        return explicit_uri

    host = os.getenv("MONGO_HOST", "localhost")
    port = os.getenv("MONGO_PORT", "27017")
    user = os.getenv("MONGO_USER", "").strip()
    password = os.getenv("MONGO_PASSWORD", "").strip()
    auth_source = os.getenv("MONGO_AUTH_SOURCE", "admin").strip()

    if user and password:
        return (
            f"mongodb://{quote_plus(user)}:{quote_plus(password)}"
            f"@{host}:{port}/?authSource={quote_plus(auth_source)}"
        )
    return f"mongodb://{host}:{port}/"


def get_mongo_client() -> MongoClient:
    """Mengembalikan instance singleton MongoClient."""
    global _mongo_client
    if _mongo_client is None:
        _mongo_client = MongoClient(
            _build_mongo_uri(),
            serverSelectionTimeoutMS=5000,
        )
    return _mongo_client


def get_mongo_db() -> Database:
    """Mengembalikan objek database MongoDB target (default: nosql_artikel_bali)."""
    db_name = os.getenv("MONGO_DB", "nosql_artikel_bali")
    return get_mongo_client()[db_name]


def close_mongo_client() -> None:
    """Menutup koneksi singleton MongoClient jika sedang terbuka."""
    global _mongo_client
    if _mongo_client is not None:
        _mongo_client.close()
        _mongo_client = None


def ensure_mongo_indexes() -> None:
    """Memastikan seluruh index MongoDB sesuai spesifikasi telah dibuat."""
    db = get_mongo_db()

    db.article_contents.create_index([("article_id", ASCENDING)], unique=True)
    db.article_contents.create_index(
        [
            ("judul.latin", TEXT),
            ("konten.bali_latin", TEXT),
            ("konten.terjemahan_indonesia", TEXT),
            ("tags", TEXT),
        ],
        name="idx_article_contents_text",
    )

    db.activity_logs.create_index([("user_id", ASCENDING), ("timestamp", DESCENDING)])
    db.activity_logs.create_index([("article_id", ASCENDING), ("timestamp", DESCENDING)])


def test_connections() -> dict[str, dict[str, object]]:
    """Menguji konektivitas ke MySQL dan MongoDB sekaligus."""
    status: dict[str, dict[str, object]] = {
        "mysql": {"ok": False, "error": None},
        "mongodb": {"ok": False, "error": None},
    }

    try:
        with mysql_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT 1 AS ping")
                cursor.fetchone()
        status["mysql"]["ok"] = True
    except Exception as exc:
        status["mysql"]["error"] = str(exc)

    try:
        client = get_mongo_client()
        client.admin.command("ping")
        status["mongodb"]["ok"] = True
    except Exception as exc:
        status["mongodb"]["error"] = str(exc)

    return status
