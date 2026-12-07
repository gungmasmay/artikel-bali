# Spesifikasi Teknis Proyek: Sistem Manajemen Artikel Bahasa Bali (Polyglot Persistence)

## 1. Gambaran Umum & Arsitektur Sistem
Proyek ini merupakan implementasi mata kuliah **Basis Data Lanjut** yang menerapkan arsitektur **Polyglot Persistence** dengan menggabungkan **MySQL (SQL)** dan **MongoDB (NoSQL)** dalam satu sistem pengelolaan artikel berbahasa Bali.

### Pembagian Tanggung Jawab Database
1. **MySQL (Relasional / ACID):**
   - Menyimpan entitas utama yang terstruktur dan memiliki relasi ketat: `users`, `categories`, dan `articles` (sebagai tabel jangkar metadata).
   - Menjamin integritas referensial (*Foreign Key*) dan konsistensi transaksi.
   - Menggunakan *charset* `utf8mb4` agar mendukung penuh karakter Unicode standar maupun Aksara Bali (`U+1B00–U+1B7F`).
2. **MongoDB (Document Store / Schemaless):**
   - **Collection `article_contents`:** Menyimpan isi artikel yang strukturnya dinamis dan bervariasi antar-artikel (teks Latin bahasa Bali, Aksara Bali, terjemahan bahasa Indonesia, glosarium kosakata/*kruna*, serta metadata linguistik seperti *anggah-ungguhing basa*).
   - **Collection `activity_logs`:** Menyimpan log aktivitas pengguna (*user log* & *access log*) yang bersifat *append-only* dengan atribut fleksibel sesuai jenis kejadian (`LOGIN`, `CREATE_ARTICLE`, `UPDATE_ARTICLE`, `DELETE_ARTICLE`, `VIEW_ARTICLE`).
3. **Lapisan Aplikasi (Python 3.10+):**
   - Menghubungkan MySQL (`pymysql`) dan MongoDB (`pymongo`) secara bersamaan.
   - Menangani **Application-Level Join** (menggabungkan metadata relasional dari MySQL dengan dokumen konten dari MongoDB).
   - Menjaga sinkronisasi transaksi lintas database (*compensating rollback* jika operasi simpan ke salah satu database gagal) serta mencatat setiap aktivitas ke `activity_logs`.

---

## 2. Skema Database Relasional (MySQL — DDL & Seed DML)

Simpan skrip berikut pada `database/schema.sql`. Struktur tabel ini telah melalui proses normalisasi hingga **3NF (Third Normal Form)**.

```sql
CREATE DATABASE IF NOT EXISTS db_artikel_bali
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE db_artikel_bali;

-- 1. Tabel Pengguna (Penulis, Editor, Admin, Pembaca)
CREATE TABLE users (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    username VARCHAR(50) NOT NULL UNIQUE,
    full_name VARCHAR(100) NOT NULL,
    email VARCHAR(150) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('admin', 'editor', 'author', 'reader') NOT NULL DEFAULT 'reader',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 2. Tabel Kategori Artikel Bahasa Bali
CREATE TABLE categories (
    id INT PRIMARY KEY AUTO_INCREMENT,
    name VARCHAR(80) NOT NULL UNIQUE,
    slug VARCHAR(100) NOT NULL UNIQUE,
    description TEXT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 3. Tabel Jangkar Artikel (Penghubung Logis ke MongoDB melalui kolom id)
CREATE TABLE articles (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    author_id BIGINT NOT NULL,
    category_id INT NOT NULL,
    slug VARCHAR(200) NOT NULL UNIQUE,
    status ENUM('draft', 'published', 'archived') NOT NULL DEFAULT 'draft',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,

    CONSTRAINT fk_articles_author
        FOREIGN KEY (author_id) REFERENCES users(id) ON DELETE RESTRICT,
    CONSTRAINT fk_articles_category
        FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE RESTRICT,
    INDEX idx_articles_status (status),
    INDEX idx_articles_category (category_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Data Awal (Seed DML)
INSERT INTO users (username, full_name, email, password_hash, role) VALUES
('gungmas', 'Anak Agung Mas Mayuri', 'gungmas@unud.ac.id', 'hashed_pw_123', 'author'),
('satria_w', 'I Gusti Ngurah Satria', 'satria@unud.ac.id', 'hashed_pw_456', 'editor');

INSERT INTO categories (name, slug, description) VALUES
('Satua Bali', 'satua-bali', 'Cerita rakyat tradisional berbahasa Bali'),
('Budaya & Tradisi', 'budaya-tradisi', 'Artikel seputar adat, seni, dan kearifan lokal Bali'),
('Opini & Sastra', 'opini-sastra', 'Esai, puisi Bali anyar, dan geguritan');
```

---

## 3. Struktur Dokumen & Index NoSQL (MongoDB)

Nama database MongoDB: `nosql_artikel_bali`

### A. Collection `article_contents`
Menyimpan isi artikel yang terhubung dengan `articles.id` di MySQL melalui field `article_id`. Struktur dokumen bersifat *schemaless* sehingga dokumen sederhana dan dokumen lengkap dapat berada dalam satu *collection*.

```json
[
  {
    "article_id": 1,
    "judul": {
      "latin": "Subak Pinaka Tetamian Budaya Bali"
    },
    "ringkasan": "Pariindikan sistem irigasi tradisional Subak ring Bali sane sampun kaakuin olih UNESCO.",
    "konten": {
      "bali_latin": "Subak inggih punika organisasi kemasyarakatan sane khusus ngatur sistem irigasi sawah ring Bali..."
    },
    "metadata_linguistik": {
      "anggah_ungguhing_basa": "alus_madia"
    },
    "tags": ["subak", "budaya", "pertanian"]
  },
  {
    "article_id": 2,
    "judul": {
      "latin": "Satua I Siap Selem",
      "aksara": "ᬲᬢᬸᬯᬇᬲᬶᬬᬧ᭄ᬲᭂᬍᬫ᭄"
    },
    "ringkasan": "Satua Bali indik I Siap Selem sane ngraksa pianakne saking baya I Meng Kuuk.",
    "konten": {
      "bali_latin": "Ada katuturan satua I Siap Selem ngelah pianak pitik pepitu. Ane paling cerika tusing ngelah bulu madan I Doglagan...",
      "bali_aksara": "ᬳᬤᬓᬢᬸᬢᬸᬭᬦ᭄ᬲᬢᬸᬯᬇᬲᬶᬬᬧ᭄ᬲᭂᬍᬫ᭄ᬗᭂᬮᬄᬧᬶᬬᬦᬓ᭄ᬧᬶᬢᬶᬓ᭄ᬧᭂᬧᬶᬢᬸ...",
      "terjemahan_indonesia": "Diceritakan kisah Ayam Hitam yang memiliki tujuh ekor anak ayam. Yang paling kecil tidak memiliki bulu bernama I Doglagan..."
    },
    "metadata_linguistik": {
      "anggah_ungguhing_basa": "andap",
      "dialek": "Bali Dataran",
      "glosarium": [
        { "kruna": "katuturan", "sor_singgih": "andap", "arti_id": "diceritakan" },
        { "kruna": "pepitu", "sor_singgih": "andap", "arti_id": "tujuh" }
      ]
    },
    "tags": ["satua", "aksara bali", "basa andap"]
  }
]
```

### B. Collection `activity_logs`
Menyimpan seluruh jejak aktivitas sistem dengan skema polimorfik sesuai jenis *event*.

```json
[
  {
    "event_type": "LOGIN",
    "user_id": 1,
    "timestamp": "2026-12-07T19:00:00Z",
    "metadata": {
      "ip_address": "192.168.1.10",
      "status": "SUCCESS"
    }
  },
  {
    "event_type": "CREATE_ARTICLE",
    "user_id": 1,
    "article_id": 2,
    "timestamp": "2026-12-07T19:15:00Z",
    "metadata": {
      "judul_awal": "Satua I Siap Selem",
      "status_publikasi": "published"
    }
  },
  {
    "event_type": "UPDATE_ARTICLE",
    "user_id": 2,
    "article_id": 2,
    "timestamp": "2026-12-07T20:10:00Z",
    "metadata": {
      "field_diubah": ["konten.bali_aksara", "metadata_linguistik.glosarium"],
      "catatan_editor": "Penambahan aksara Bali dan glosarium kruna andap"
    }
  }
]
```

### C. Konfigurasi Index MongoDB
Jalankan pada saat inisialisasi database:
```javascript
db.article_contents.createIndex({ "article_id": 1 }, { unique: true });
db.article_contents.createIndex({
  "judul.latin": "text",
  "konten.bali_latin": "text",
  "konten.terjemahan_indonesia": "text",
  "tags": "text"
});

db.activity_logs.createIndex({ "user_id": 1, "timestamp": -1 });
db.activity_logs.createIndex({ "article_id": 1, "timestamp": -1 });
```

---

## 4. Struktur Folder & Spesifikasi Fungsi Python

### Struktur Direktori Target
```text
sistem-artikel-bali/
├── SPEC_PROYEK.md
├── requirements.txt          # pymysql, pymongo, python-dotenv, streamlit
├── .env.example              # Konfigurasi host, port, user, password MySQL & MongoDB
├── database/
│   ├── schema.sql            # DDL & DML MySQL
│   └── mongo_init.js         # Index & seed MongoDB
├── src/
│   ├── db_connection.py      # Koneksi MySQL & MongoDB
│   ├── article_service.py    # Logika CRUD lintas DB & Application-Level Join
│   └── log_service.py        # Pencatatan & query activity_logs
└── app.py                    # Antarmuka demo (CLI interaktif atau Streamlit)
```

### Kontrak Fungsi Utama (`src/article_service.py` & `src/log_service.py`)

1. **`log_activity(event_type: str, user_id: int, article_id: int = None, metadata: dict = None)`**
   - Menyisipkan dokumen log baru ke `activity_logs` di MongoDB lengkap dengan *timestamp* UTC saat ini.
2. **`create_article(author_id: int, category_id: int, slug: str, status: str, content_payload: dict) -> int`**
   - Membuka transaksi MySQL (`conn.begin()`).
   - Menjalankan `INSERT` ke tabel `articles` dan mengambil `cursor.lastrowid` sebagai `article_id`.
   - Menyisipkan `content_payload` (ditambah `"article_id": article_id`) ke MongoDB `article_contents`.
   - Jika insert ke MongoDB gagal/exception, jalankan `conn.rollback()` pada MySQL agar tidak ada data yatim (*orphan record*).
   - Jika berhasil, jalankan `conn.commit()` dan panggil `log_activity("CREATE_ARTICLE", author_id, article_id, ...)`.
3. **`get_article_detail(article_id: int, viewer_user_id: int = None) -> dict`**
   - **Application-Level Join:**
     - Query 1 (MySQL): `SELECT a.id, a.slug, a.status, a.created_at, u.full_name AS author_name, c.name AS category_name FROM articles a JOIN users u ON a.author_id = u.id JOIN categories c ON a.category_id = c.id WHERE a.id = %s`
     - Query 2 (MongoDB): `db.article_contents.find_one({"article_id": article_id}, {"_id": 0})`
     - Gabungkan hasil Query 1 dan Query 2 menjadi satu dictionary terpadu.
   - Catat kejadian `VIEW_ARTICLE` ke `activity_logs`.
4. **`update_article(article_id: int, editor_user_id: int, updated_fields: dict, new_status: str = None)`**
   - Jika `new_status` diisi, perbarui kolom `status` pada tabel `articles` di MySQL.
   - Jalankan `update_one({"article_id": article_id}, {"$set": updated_fields})` pada MongoDB `article_contents`. - Catat daftar *key* yang diubah ke `activity_logs` dengan `event_type = "UPDATE_ARTICLE"`. 5. **`delete_article(article_id: int, user_id: int)`** - Hapus dokumen pada MongoDB `article_contents` berdasarkan `article_id`. - Hapus baris pada tabel `articles` di MySQL berdasarkan `id`. - Catat kejadian `DELETE_ARTICLE` ke `activity_logs` (log tetap dipertahankan sebagai jejak audit). 6. **`search_articles(category_id: int = None, keyword: str = None) -> list[dict]`** - Jika `category_id` diberikan, ambil daftar `id` artikel dari MySQL terlebih dahulu. - Lakukan pencarian pada MongoDB `article_contents` menggunakan filter `{"article_id": {"$in": ids}}` dan operator `$text: {"$search": keyword}` jika `keyword` diisi.
   - Gabungkan kembali dengan metadata penulis/kategori dari MySQL untuk ditampilkan sebagai daftar hasil pencarian.