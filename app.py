"""Antarmuka web Streamlit untuk Sistem Manajemen Artikel Bahasa Bali (Polyglot Persistence)."""

from __future__ import annotations

import re
from typing import Any

import streamlit as st

from src.article_service import (
    VALID_STATUSES,
    create_article,
    delete_article,
    get_article_detail,
    list_categories,
    list_users,
    search_articles,
    update_article,
)
from src.db_connection import ensure_mongo_indexes, test_connections
from src.log_service import get_activity_logs, log_activity

ANGGAH_OPTIONS = ["", "andap", "alus_madia", "alus_sor", "alus_singgih", "kasar"]
EVENT_TYPES = [
    "Semua",
    "LOGIN",
    "CREATE_ARTICLE",
    "VIEW_ARTICLE",
    "UPDATE_ARTICLE",
    "DELETE_ARTICLE",
]


def _slugify(text: str) -> str:
    """Mengubah judul menjadi format slug URL-friendly."""
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "artikel-bali"


def _parse_tags(raw_tags: str) -> list[str]:
    """Memecah input tag dipisahkan koma menjadi list string bersih."""
    return [tag.strip() for tag in raw_tags.split(",") if tag.strip()]


def _parse_glosarium(raw_glosarium: str) -> list[dict[str, str]]:
    """Mengubah baris teks 'kruna | sor_singgih | arti_id' menjadi list dict glosarium."""
    entries: list[dict[str, str]] = []
    for line_no, raw_line in enumerate(raw_glosarium.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        parts = [part.strip() for part in line.split("|")]
        if len(parts) != 3 or not all(parts):
            raise ValueError(
                f"Format glosarium baris {line_no} tidak valid. "
                "Gunakan format: kruna | sor_singgih | arti_id"
            )
        entries.append(
            {
                "kruna": parts[0],
                "sor_singgih": parts[1],
                "arti_id": parts[2],
            }
        )
    return entries


def _format_glosarium(glosarium: list[dict[str, Any]] | None) -> str:
    """Memformat list dict glosarium ke bentuk teks multiline untuk form edit."""
    if not glosarium:
        return ""
    lines = [
        f"{item.get('kruna', '')} | {item.get('sor_singgih', '')} | {item.get('arti_id', '')}"
        for item in glosarium
    ]
    return "\n".join(lines)


def _build_content_payload(
    judul_latin: str,
    judul_aksara: str,
    ringkasan: str,
    bali_latin: str,
    bali_aksara: str,
    terjemahan_id: str,
    anggah_basa: str,
    dialek: str,
    glosarium: list[dict[str, str]],
    tags: list[str],
) -> dict[str, Any]:
    """Menyusun dokumen konten MongoDB secara dinamis tanpa memaksa field opsional."""
    judul: dict[str, str] = {"latin": judul_latin.strip()}
    if judul_aksara.strip():
        judul["aksara"] = judul_aksara.strip()

    konten: dict[str, str] = {"bali_latin": bali_latin.strip()}
    if bali_aksara.strip():
        konten["bali_aksara"] = bali_aksara.strip()
    if terjemahan_id.strip():
        konten["terjemahan_indonesia"] = terjemahan_id.strip()

    payload: dict[str, Any] = {
        "judul": judul,
        "konten": konten,
    }
    if ringkasan.strip():
        payload["ringkasan"] = ringkasan.strip()

    meta_linguistik: dict[str, Any] = {}
    if anggah_basa.strip():
        meta_linguistik["anggah_ungguhing_basa"] = anggah_basa.strip()
    if dialek.strip():
        meta_linguistik["dialek"] = dialek.strip()
    if glosarium:
        meta_linguistik["glosarium"] = glosarium
    if meta_linguistik:
        payload["metadata_linguistik"] = meta_linguistik

    if tags:
        payload["tags"] = tags

    return payload


def _render_sidebar(users: list[dict[str, Any]]) -> int | None:
    """Merender sidebar status koneksi DB dan simulasi pengguna aktif."""
    st.sidebar.header("Status Sistem Polyglot")
    conn_status = test_connections()
    mysql_ok = bool(conn_status["mysql"]["ok"])
    mongo_ok = bool(conn_status["mongodb"]["ok"])

    if mysql_ok:
        st.sidebar.success("MySQL: Terhubung")
    else:
        st.sidebar.error(f"MySQL: Gagal ({conn_status['mysql']['error']})")

    if mongo_ok:
        st.sidebar.success("MongoDB: Terhubung")
    else:
        st.sidebar.error(f"MongoDB: Gagal ({conn_status['mongodb']['error']})")

    if mongo_ok and st.sidebar.button("Pastikan Index MongoDB", use_container_width=True):
        try:
            ensure_mongo_indexes()
            st.sidebar.success("Index MongoDB terverifikasi.")
        except Exception as exc:
            st.sidebar.error(f"Gagal membuat index: {exc}")

    st.sidebar.divider()
    st.sidebar.subheader("Pengguna Aktif (Audit Log)")

    active_user_id: int | None = None
    if users:
        user_options = {
            f"{u['full_name']} (@{u['username']} - {u['role']})": int(u["id"])
            for u in users
        }
        selected_label = st.sidebar.selectbox(
            "Berperan sebagai:",
            options=list(user_options.keys()),
        )
        active_user_id = user_options[selected_label]

        if st.sidebar.button("Catat Event LOGIN", use_container_width=True) and mongo_ok:
            log_activity(
                event_type="LOGIN",
                user_id=active_user_id,
                metadata={"sumber": "streamlit_ui", "status": "SUCCESS"},
            )
            st.sidebar.toast("Event LOGIN dicatat ke MongoDB activity_logs.")
    else:
        st.sidebar.warning("Belum ada data pengguna di MySQL.")

    if not (mysql_ok and mongo_ok):
        st.error(
            "Koneksi MySQL dan/atau MongoDB belum siap. "
            "Periksa konfigurasi file `.env` serta pastikan kedua layanan database berjalan."
        )
        st.stop()

    return active_user_id


def _render_article_detail_view(article: dict[str, Any], active_user_id: int | None) -> None:
    """Menampilkan detail artikel hasil Application-Level Join (MySQL + MongoDB)."""
    judul = article.get("judul") or {}
    konten = article.get("konten") or {}
    meta_ling = article.get("metadata_linguistik") or {}

    st.subheader(judul.get("latin") or article.get("slug", "Tanpa Judul"))
    if judul.get("aksara"):
        st.markdown(f"### {judul['aksara']}")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("ID Artikel", article.get("id"))
    col2.metric("Penulis (MySQL)", article.get("author_name", "-"))
    col3.metric("Kategori (MySQL)", article.get("category_name", "-"))
    col4.metric("Status", str(article.get("status", "-")).upper())

    st.caption(
        f"Slug: `{article.get('slug', '-')}` | "
        f"Dibuat: `{article.get('created_at', '-')}` | "
        f"Diperbarui: `{article.get('updated_at', '-')}`"
    )

    if article.get("ringkasan"):
        st.info(article["ringkasan"])

    st.markdown("#### Konten Bahasa Bali (Latin)")
    st.write(konten.get("bali_latin") or "_Konten belum tersedia._")

    if konten.get("bali_aksara"):
        st.markdown("#### Aksara Bali")
        st.write(konten["bali_aksara"])

    if konten.get("terjemahan_indonesia"):
        st.markdown("#### Terjemahan Bahasa Indonesia")
        st.write(konten["terjemahan_indonesia"])

    if meta_ling or article.get("tags"):
        st.markdown("#### Metadata Linguistik & Tag (MongoDB)")
        ling_col1, ling_col2 = st.columns(2)
        ling_col1.write(
            f"**Anggah-ungguhing Basa:** `{meta_ling.get('anggah_ungguhing_basa', '-')}`"
        )
        ling_col2.write(f"**Dialek:** `{meta_ling.get('dialek', '-')}`")

        tags = article.get("tags") or []
        if tags:
            st.write("**Tags:** " + ", ".join(f"`{t}`" for t in tags))

        glosarium = meta_ling.get("glosarium") or []
        if glosarium:
            st.markdown("**Glosarium Kruna:**")
            st.dataframe(glosarium, use_container_width=True, hide_index=True)

    st.divider()
    with st.expander("Hapus Artikel Ini", expanded=False):
        st.warning(
            "Menghapus artikel akan menghapus dokumen konten di MongoDB dan baris metadata di MySQL, "
            "sementara jejak audit di `activity_logs` tetap disimpan."
        )
        confirm_del = st.checkbox(
            "Saya yakin ingin menghapus artikel ini",
            key=f"confirm_del_{article['id']}",
        )
        if st.button(
            "Hapus Permanen",
            type="primary",
            disabled=not confirm_del,
            key=f"btn_del_{article['id']}",
        ):
            try:
                deleted = delete_article(int(article["id"]), active_user_id or 0)
                if deleted:
                    st.session_state.pop("selected_article_detail", None)
                    st.success(f"Artikel ID {article['id']} berhasil dihapus.")
                    st.rerun()
                else:
                    st.warning("Artikel tidak ditemukan atau sudah dihapus.")
            except Exception as exc:
                st.error(f"Gagal menghapus artikel: {exc}")


def _tab_daftar_dan_baca(
    categories: list[dict[str, Any]],
    active_user_id: int | None,
) -> None:
    """Tab 1: Pencarian, daftar artikel, dan tampilan detail join MySQL + MongoDB."""
    st.header("Daftar & Baca Artikel")

    fcol1, fcol2 = st.columns([1, 2])
    cat_options: dict[str, int | None] = {"Semua Kategori": None}
    for cat in categories:
        cat_options[cat["name"]] = int(cat["id"])

    selected_cat_label = fcol1.selectbox("Filter Kategori (MySQL)", list(cat_options.keys()))
    keyword = fcol2.text_input(
        "Cari Kata Kunci (MongoDB Full-Text Search)",
        placeholder="Misal: subak, siap selem, budaya...",
    )

    try:
        articles = search_articles(
            category_id=cat_options[selected_cat_label],
            keyword=keyword or None,
        )
    except Exception as exc:
        st.error(
            f"Gagal mencari artikel: {exc}. "
            "Jika baru pertama kali menjalankan pencarian teks, klik 'Pastikan Index MongoDB' di sidebar."
        )
        return

    st.caption(f"Ditemukan **{len(articles)}** artikel.")

    if not articles:
        st.info("Belum ada artikel yang cocok dengan filter pencarian.")
        return

    for art in articles:
        judul_latin = (art.get("judul") or {}).get("latin") or art.get("slug")
        judul_aksara = (art.get("judul") or {}).get("aksara", "")
        with st.container(border=True):
            c_info, c_action = st.columns([4, 1])
            with c_info:
                title_display = f"**{judul_latin}**"
                if judul_aksara:
                    title_display += f" — {judul_aksara}"
                st.markdown(title_display)
                st.caption(
                    f"ID: {art['id']} | Kategori: {art.get('category_name', '-')} | "
                    f"Penulis: {art.get('author_name', '-')} | Status: `{art.get('status')}`"
                )
                if art.get("ringkasan"):
                    st.write(art["ringkasan"])
            with c_action:
                if st.button("Baca Artikel", key=f"read_btn_{art['id']}", use_container_width=True):
                    detail = get_article_detail(int(art["id"]), viewer_user_id=active_user_id)
                    st.session_state["selected_article_detail"] = detail

    selected_detail = st.session_state.get("selected_article_detail")
    if selected_detail:
        st.divider()
        _render_article_detail_view(selected_detail, active_user_id)


def _tab_tambah_artikel(
    users: list[dict[str, Any]],
    categories: list[dict[str, Any]],
    active_user_id: int | None,
) -> None:
    """Tab 2: Form pembuatan artikel baru lintas MySQL & MongoDB."""
    st.header("Tambah Artikel Baru")

    if not users or not categories:
        st.warning("Data users dan categories di MySQL dibutuhkan sebelum menambah artikel.")
        return

    user_options = {
        f"{u['full_name']} (@{u['username']})": int(u["id"]) for u in users
    }
    user_labels = list(user_options.keys())
    default_user_idx = 0
    if active_user_id is not None:
        for idx, label in enumerate(user_labels):
            if user_options[label] == active_user_id:
                default_user_idx = idx
                break

    cat_options = {c["name"]: int(c["id"]) for c in categories}

    with st.form("form_create_article", clear_on_submit=True):
        col1, col2, col3 = st.columns(3)
        selected_author = col1.selectbox("Penulis (MySQL)", user_labels, index=default_user_idx)
        selected_category = col2.selectbox("Kategori (MySQL)", list(cat_options.keys()))
        status = col3.selectbox("Status Publikasi", ["published", "draft", "archived"])

        jcol1, jcol2 = st.columns(2)
        judul_latin = jcol1.text_input("Judul Bahasa Bali (Latin) *")
        judul_aksara = jcol2.text_input("Judul Aksara Bali (Opsional)")

        slug_input = st.text_input(
            "Slug URL (Opsional, otomatis dibuat dari judul jika dikosongkan)"
        )
        ringkasan = st.text_area("Ringkasan (Opsional)", height=80)

        bali_latin = st.text_area("Konten Bahasa Bali (Latin) *", height=140)
        bali_aksara = st.text_area("Konten Aksara Bali (Opsional)", height=100)
        terjemahan_id = st.text_area("Terjemahan Bahasa Indonesia (Opsional)", height=120)

        lcol1, lcol2 = st.columns(2)
        anggah_basa = lcol1.selectbox("Anggah-ungguhing Basa", ANGGAH_OPTIONS)
        dialek = lcol2.text_input("Dialek (Opsional, mis. Bali Dataran / Bali Aga)")

        glosarium_raw = st.text_area(
            "Glosarium Kruna (Opsional — 1 entri per baris: kruna | sor_singgih | arti_id)",
            placeholder="katuturan | andap | diceritakan\npepitu | andap | tujuh",
            height=90,
        )
        tags_raw = st.text_input("Tags (Opsional, pisahkan dengan koma)", placeholder="satua, budaya")

        submitted = st.form_submit_button("Simpan Artikel", type="primary")

    if submitted:
        if not judul_latin.strip() or not bali_latin.strip():
            st.error("Judul Latin dan Konten Bahasa Bali (Latin) wajib diisi.")
            return

        try:
            glosarium = _parse_glosarium(glosarium_raw)
            final_slug = slug_input.strip() or _slugify(judul_latin)
            content_payload = _build_content_payload(
                judul_latin=judul_latin,
                judul_aksara=judul_aksara,
                ringkasan=ringkasan,
                bali_latin=bali_latin,
                bali_aksara=bali_aksara,
                terjemahan_id=terjemahan_id,
                anggah_basa=anggah_basa,
                dialek=dialek,
                glosarium=glosarium,
                tags=_parse_tags(tags_raw),
            )
            new_id = create_article(
                author_id=user_options[selected_author],
                category_id=cat_options[selected_category],
                slug=final_slug,
                status=status,
                content_payload=content_payload,
            )
            st.success(
                f"Artikel berhasil disimpan ke MySQL & MongoDB dengan ID `{new_id}` "
                f"(slug: `{final_slug}`)."
            )
        except Exception as exc:
            st.error(f"Gagal menyimpan artikel: {exc}")


def _tab_edit_artikel(active_user_id: int | None) -> None:
    """Tab 3: Memperbarui status (MySQL) dan konten dinamis artikel (MongoDB)."""
    st.header("Edit Artikel")

    articles = search_articles()
    if not articles:
        st.info("Belum ada artikel yang dapat diedit.")
        return

    article_map: dict[str, dict[str, Any]] = {}
    for art in articles:
        title = (art.get("judul") or {}).get("latin") or art.get("slug")
        label = f"[{art['id']}] {title} ({art['status']})"
        article_map[label] = art

    selected_label = st.selectbox("Pilih Artikel yang Akan Diedit", list(article_map.keys()))
    current = article_map[selected_label]
    article_id = int(current["id"])

    cur_judul = current.get("judul") or {}
    cur_konten = current.get("konten") or {}
    cur_meta = current.get("metadata_linguistik") or {}
    cur_anggah = cur_meta.get("anggah_ungguhing_basa", "")
    if cur_anggah not in ANGGAH_OPTIONS:
        cur_anggah = ""

    status_choices = sorted(VALID_STATUSES)
    cur_status_idx = (
        status_choices.index(current["status"]) if current["status"] in status_choices else 0
    )

    with st.form(f"form_edit_article_{article_id}"):
        new_status = st.selectbox("Status Publikasi (MySQL)", status_choices, index=cur_status_idx)

        jcol1, jcol2 = st.columns(2)
        new_judul_latin = jcol1.text_input("Judul Latin", value=cur_judul.get("latin", ""))
        new_judul_aksara = jcol2.text_input("Judul Aksara Bali", value=cur_judul.get("aksara", ""))

        new_ringkasan = st.text_area(
            "Ringkasan",
            value=current.get("ringkasan", ""),
            height=80,
        )
        new_bali_latin = st.text_area(
            "Konten Bahasa Bali (Latin)",
            value=cur_konten.get("bali_latin", ""),
            height=140,
        )
        new_bali_aksara = st.text_area(
            "Konten Aksara Bali",
            value=cur_konten.get("bali_aksara", ""),
            height=100,
        )
        new_terjemahan_id = st.text_area(
            "Terjemahan Bahasa Indonesia",
            value=cur_konten.get("terjemahan_indonesia", ""),
            height=120,
        )

        lcol1, lcol2 = st.columns(2)
        new_anggah = lcol1.selectbox(
            "Anggah-ungguhing Basa",
            ANGGAH_OPTIONS,
            index=ANGGAH_OPTIONS.index(cur_anggah),
        )
        new_dialek = lcol2.text_input("Dialek", value=cur_meta.get("dialek", ""))

        new_glosarium_raw = st.text_area(
            "Glosarium Kruna (kruna | sor_singgih | arti_id)",
            value=_format_glosarium(cur_meta.get("glosarium")),
            height=90,
        )
        new_tags_raw = st.text_input(
            "Tags (pisahkan dengan koma)",
            value=", ".join(current.get("tags") or []),
        )

        submitted = st.form_submit_button("Simpan Perubahan", type="primary")

    if submitted:
        if not new_judul_latin.strip() or not new_bali_latin.strip():
            st.error("Judul Latin dan Konten Bahasa Bali (Latin) tidak boleh kosong.")
            return

        try:
            new_glosarium = _parse_glosarium(new_glosarium_raw)
        except ValueError as exc:
            st.error(str(exc))
            return

        new_tags = _parse_tags(new_tags_raw)
        updated_fields: dict[str, Any] = {}

        field_comparisons = [
            ("judul.latin", new_judul_latin.strip(), cur_judul.get("latin", "")),
            ("judul.aksara", new_judul_aksara.strip(), cur_judul.get("aksara", "")),
            ("ringkasan", new_ringkasan.strip(), current.get("ringkasan", "")),
            ("konten.bali_latin", new_bali_latin.strip(), cur_konten.get("bali_latin", "")),
            ("konten.bali_aksara", new_bali_aksara.strip(), cur_konten.get("bali_aksara", "")),
            (
                "konten.terjemahan_indonesia",
                new_terjemahan_id.strip(),
                cur_konten.get("terjemahan_indonesia", ""),
            ),
            (
                "metadata_linguistik.anggah_ungguhing_basa",
                new_anggah.strip(),
                cur_meta.get("anggah_ungguhing_basa", ""),
            ),
            ("metadata_linguistik.dialek", new_dialek.strip(), cur_meta.get("dialek", "")),
        ]
        for field_path, new_val, old_val in field_comparisons:
            if new_val != (old_val or ""):
                updated_fields[field_path] = new_val

        if new_glosarium != (cur_meta.get("glosarium") or []):
            updated_fields["metadata_linguistik.glosarium"] = new_glosarium

        if new_tags != (current.get("tags") or []):
            updated_fields["tags"] = new_tags

        status_to_update = new_status if new_status != current["status"] else None

        if not updated_fields and status_to_update is None:
            st.info("Tidak ada perubahan yang terdeteksi.")
            return

        try:
            updated = update_article(
                article_id=article_id,
                editor_user_id=active_user_id or int(current["author_id"]),
                updated_fields=updated_fields,
                new_status=status_to_update,
            )
            if updated:
                if (
                    (st.session_state.get("selected_article_detail") or {}).get("id")
                    == article_id
                ):
                    st.session_state.pop("selected_article_detail", None)
                st.success(f"Artikel ID {article_id} berhasil diperbarui dan dicatat di log.")
                st.rerun()
            else:
                st.warning("Artikel tidak ditemukan.")
        except Exception as exc:
            st.error(f"Gagal memperbarui artikel: {exc}")


def _tab_activity_logs(users: list[dict[str, Any]]) -> None:
    """Tab 4: Menampilkan riwayat jejak aktivitas dari MongoDB activity_logs."""
    st.header("Riwayat Activity Logs (MongoDB)")

    user_name_by_id = {int(u["id"]): u["full_name"] for u in users}
    user_filter_options: dict[str, int | None] = {"Semua Pengguna": None}
    for u in users:
        user_filter_options[f"{u['full_name']} (ID {u['id']})"] = int(u["id"])

    fcol1, fcol2, fcol3, fcol4 = st.columns(4)
    selected_event = fcol1.selectbox("Jenis Event", EVENT_TYPES)
    selected_user_label = fcol2.selectbox("Pengguna", list(user_filter_options.keys()))
    article_id_text = fcol3.text_input("Filter Article ID (Opsional)")
    limit = int(fcol4.number_input("Maksimal Log", min_value=5, max_value=200, value=50, step=5))

    article_id_filter: int | None = None
    if article_id_text.strip():
        if not article_id_text.strip().isdigit():
            st.error("Filter Article ID harus berupa angka.")
            return
        article_id_filter = int(article_id_text.strip())

    if st.button("Refresh Logs"):
        st.rerun()

    logs = get_activity_logs(
        event_type=None if selected_event == "Semua" else selected_event,
        user_id=user_filter_options[selected_user_label],
        article_id=article_id_filter,
        limit=limit,
    )

    if not logs:
        st.info("Belum ada catatan aktivitas yang sesuai dengan filter.")
        return

    summary_rows = []
    for item in logs:
        uid = item.get("user_id")
        summary_rows.append(
            {
                "Timestamp (UTC)": str(item.get("timestamp", "")),
                "Event": item.get("event_type", ""),
                "User": f"{user_name_by_id.get(uid, 'Tamu/Sistem')} (ID: {uid})",
                "Article ID": item.get("article_id", "-"),
                "Metadata": str(item.get("metadata", {})),
            }
        )

    st.dataframe(summary_rows, use_container_width=True, hide_index=True)

    with st.expander("Lihat Dokumen JSON Polimorfik Mentah", expanded=False):
        st.json(logs)


def main() -> None:
    """Titik masuk utama aplikasi Streamlit."""
    st.set_page_config(
        page_title="Artikel Bahasa Bali (Polyglot Persistence)",
        page_icon="📜",
        layout="wide",
    )
    st.title("Sistem Manajemen Artikel Bahasa Bali")
    st.caption("Arsitektur Polyglot Persistence: MySQL (Relasional / ACID) + MongoDB (Document Store)")

    try:
        users = list_users()
        categories = list_categories()
    except Exception:
        users = []
        categories = []

    active_user_id = _render_sidebar(users)

    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "Daftar & Baca Artikel",
            "Tambah Artikel Baru",
            "Edit Artikel",
            "Riwayat Activity Logs",
        ]
    )

    with tab1:
        _tab_daftar_dan_baca(categories, active_user_id)
    with tab2:
        _tab_tambah_artikel(users, categories, active_user_id)
    with tab3:
        _tab_edit_artikel(active_user_id)
    with tab4:
        _tab_activity_logs(users)


if __name__ == "__main__":
    main()
