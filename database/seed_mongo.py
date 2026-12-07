"""Skrip inisialisasi index dan seed data awal MongoDB yang tersinkron dengan MySQL."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

# Pastikan root proyek berada di sys.path saat dijalankan langsung (python database/seed_mongo.py)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.db_connection import (
    close_mongo_client,
    ensure_mongo_indexes,
    get_mongo_db,
    mysql_connection,
)
from src.log_service import log_activity

SEED_ARTICLES: list[dict[str, Any]] = [
    {
        "slug": "subak-pinaka-tetamian-budaya-bali",
        "author_username": "gungmas",
        "category_slug": "budaya-tradisi",
        "status": "published",
        "content": {
            "judul": {
                "latin": "Subak Pinaka Tetamian Budaya Bali",
            },
            "ringkasan": (
                "Pariindikan sistem irigasi tradisional Subak ring Bali sane sampun kaakuin olih UNESCO."
            ),
            "konten": {
                "bali_latin": (
                    "Subak inggih punika organisasi kemasyarakatan sane khusus ngatur sistem "
                    "irigasi sawah ring Bali sane kalaksanayang madasar antuk konsep Tri Hita Karana."
                ),
            },
            "metadata_linguistik": {
                "anggah_ungguhing_basa": "alus_madia",
            },
            "tags": ["subak", "budaya", "pertanian"],
        },
    },
    {
        "slug": "satua-i-siap-selem",
        "author_username": "gungmas",
        "category_slug": "satua-bali",
        "status": "published",
        "content": {
            "judul": {
                "latin": "Satua I Siap Selem",
                "aksara": "ᬲᬢᬸᬯᬇᬲᬶᬬᬧ᭄ᬲᭂᬍᬫ᭄",
            },
            "ringkasan": (
                "Satua Bali indik I Siap Selem sane ngraksa pianakne saking baya I Meng Kuuk."
            ),
            "konten": {
                "bali_latin": (
                    "Ada katuturan satua I Siap Selem ngelah pianak pitik pepitu. "
                    "Ane paling cerika tusing ngelah bulu madan I Doglagan."
                ),
                "bali_aksara": (
                    "ᬳᬤᬓᬢᬸᬢᬸᬭᬦ᭄ᬲᬢᬸᬯᬇᬲᬶᬬᬧ᭄ᬲᭂᬍᬫ᭄ᬗᭂᬮᬄᬧᬶᬬᬦᬓ᭄ᬧᬶᬢᬶᬓ᭄ᬧᭂᬧᬶᬢᬸ"
                ),
                "terjemahan_indonesia": (
                    "Diceritakan kisah Ayam Hitam yang memiliki tujuh ekor anak ayam. "
                    "Yang paling kecil tidak memiliki bulu bernama I Doglagan."
                ),
            },
            "metadata_linguistik": {
                "anggah_ungguhing_basa": "andap",
                "dialek": "Bali Dataran",
                "glosarium": [
                    {
                        "kruna": "katuturan",
                        "sor_singgih": "andap",
                        "arti_id": "diceritakan",
                    },
                    {
                        "kruna": "pepitu",
                        "sor_singgih": "andap",
                        "arti_id": "tujuh",
                    },
                ],
            },
            "tags": ["satua", "aksara bali", "basa andap"],
        },
    },
]


def _resolve_reference_maps(conn: Any) -> tuple[dict[str, int], dict[str, int]]:
    """Mengambil pemetaan username -> user_id dan slug -> category_id dari MySQL."""
    with conn.cursor() as cursor:
        cursor.execute("SELECT id, username FROM users ORDER BY id ASC")
        users = cursor.fetchall()
        cursor.execute("SELECT id, slug FROM categories ORDER BY id ASC")
        categories = cursor.fetchall()

    if not users or not categories:
        raise RuntimeError(
            "Tabel 'users' atau 'categories' masih kosong. "
            "Jalankan database/schema.sql pada MySQL terlebih dahulu."
        )

    user_map = {row["username"]: int(row["id"]) for row in users}
    category_map = {row["slug"]: int(row["id"]) for row in categories}
    return user_map, category_map


def seed_initial_data() -> None:
    """Membuat index MongoDB dan menyinkronkan data artikel awal MySQL + MongoDB."""
    print("[1/3] Menjalankan ensure_mongo_indexes()...")
    ensure_mongo_indexes()
    print("      Index MongoDB untuk article_contents & activity_logs siap.")

    mongo_db = get_mongo_db()

    print("[2/3] Menyinkronkan artikel awal ke MySQL dan MongoDB...")
    with mysql_connection() as conn:
        user_map, category_map = _resolve_reference_maps(conn)
        default_user_id = next(iter(user_map.values()))
        default_category_id = next(iter(category_map.values()))

        for item in SEED_ARTICLES:
            slug = item["slug"]
            author_id = user_map.get(item["author_username"], default_user_id)
            category_id = category_map.get(item["category_slug"], default_category_id)
            status = item["status"]

            with conn.cursor() as cursor:
                cursor.execute("SELECT id FROM articles WHERE slug = %s", (slug,))
                existing_mysql = cursor.fetchone()

            created_mysql = False
            if existing_mysql is not None:
                article_id = int(existing_mysql["id"])
            else:
                conn.begin()
                try:
                    with conn.cursor() as cursor:
                        cursor.execute(
                            """
                            INSERT INTO articles (author_id, category_id, slug, status)
                            VALUES (%s, %s, %s, %s)
                            """,
                            (author_id, category_id, slug, status),
                        )
                        article_id = int(cursor.lastrowid)
                    conn.commit()
                    created_mysql = True
                except Exception:
                    conn.rollback()
                    raise

            existing_mongo = mongo_db.article_contents.find_one({"article_id": article_id})
            if existing_mongo is None:
                mongo_doc = dict(item["content"])
                mongo_doc["article_id"] = article_id
                try:
                    mongo_db.article_contents.insert_one(mongo_doc)
                except Exception:
                    # Jika insert MongoDB gagal setelah baru membuat baris MySQL, hapus baris MySQL
                    if created_mysql:
                        with conn.cursor() as cursor:
                            cursor.execute("DELETE FROM articles WHERE id = %s", (article_id,))
                        conn.commit()
                    raise

                judul_awal = item["content"].get("judul", {}).get("latin")
                log_activity(
                    event_type="CREATE_ARTICLE",
                    user_id=author_id,
                    article_id=article_id,
                    metadata={
                        "judul_awal": judul_awal,
                        "status_publikasi": status,
                        "sumber": "seed_mongo.py",
                    },
                )
                print(f"      + Seeded article_id={article_id} ({slug})")
            else:
                print(f"      = Sudah ada article_id={article_id} ({slug}), dilewati.")

    print("[3/3] Selesai. Database MySQL dan MongoDB siap digunakan.")


if __name__ == "__main__":
    try:
        seed_initial_data()
    finally:
        close_mongo_client()
