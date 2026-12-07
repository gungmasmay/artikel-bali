-- ============================================================================
-- Skema Database Relasional (MySQL - 3NF)
-- Proyek: Sistem Manajemen Artikel Bahasa Bali (Polyglot Persistence)
-- ============================================================================

CREATE DATABASE IF NOT EXISTS db_artikel_bali
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE db_artikel_bali;

SET NAMES utf8mb4;

-- 1. Tabel Pengguna (Penulis, Editor, Admin, Pembaca)
CREATE TABLE IF NOT EXISTS users (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    username VARCHAR(50) NOT NULL UNIQUE,
    full_name VARCHAR(100) NOT NULL,
    email VARCHAR(150) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('admin', 'editor', 'author', 'reader') NOT NULL DEFAULT 'reader',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 2. Tabel Kategori Artikel Bahasa Bali
CREATE TABLE IF NOT EXISTS categories (
    id INT PRIMARY KEY AUTO_INCREMENT,
    name VARCHAR(80) NOT NULL UNIQUE,
    slug VARCHAR(100) NOT NULL UNIQUE,
    description TEXT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 3. Tabel Jangkar Artikel (Penghubung Logis ke MongoDB melalui kolom id)
CREATE TABLE IF NOT EXISTS articles (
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

-- ============================================================================
-- Data Awal (Seed DML)
-- ============================================================================

INSERT INTO users (username, full_name, email, password_hash, role) VALUES
('gungmas', 'Anak Agung Mas Mayuri', 'gungmas@unud.ac.id', 'hashed_pw_123', 'author'),
('satria_w', 'I Gusti Ngurah Satria', 'satria@unud.ac.id', 'hashed_pw_456', 'editor');

INSERT INTO categories (name, slug, description) VALUES
('Satua Bali', 'satua-bali', 'Cerita rakyat tradisional berbahasa Bali'),
('Budaya & Tradisi', 'budaya-tradisi', 'Artikel seputar adat, seni, dan kearifan lokal Bali'),
('Opini & Sastra', 'opini-sastra', 'Esai, puisi Bali anyar, dan geguritan');
