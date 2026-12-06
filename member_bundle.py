import html
import json
import os
import secrets
import sqlite3
import sys
from datetime import datetime, timedelta
from functools import wraps
from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template_string,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "membership.db")
DIST_DIR = os.path.join(BASE_DIR, "dist")
WORKFLOW_REL_PATH = os.path.join(".github", "workflows", "build-member.yml")

WORKFLOW_YML = """name: Build & Deploy Member Static Site

on:
  push:
    branches:
      - main
    paths-ignore:
      - "dist/**"
      - ".github/workflows/build-member.yml"
  workflow_dispatch:

permissions:
  contents: write

jobs:
  build-and-deploy:
    runs-on: ubuntu-latest

    steps:
      - name: Checkout repository
        uses: actions/checkout@v4

      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.11"

      - name: Build static site into dist/
        run: python member_bundle.py --build-static

      - name: Deploy dist/ to gh-pages branch
        uses: peaceiris/actions-gh-pages@v4
        with:
          github_token: ${{ secrets.GITHUB_TOKEN }}
          publish_dir: ./dist
          publish_branch: gh-pages
"""

KELAS_RANK = {"reguler": 1, "vip": 2, "vvip": 3}
KELAS_INFO = {
    "reguler": {
        "name": "Kelas Reguler",
        "tariff": 0,
        "days": 0,
        "tagline": "Layanan rawat jalan & pendaftaran dasar",
        "benefits": [
            "Pendaftaran antrean poli umum & spesialis",
            "Rekam kunjungan dasar & riwayat kontrol",
            "Pemantauan jadwal dokter praktik",
        ],
    },
    "vip": {
        "name": "Kelas VIP",
        "tariff": 250000,
        "days": 30,
        "tagline": "Kamar rawat inap VIP & prioritas layanan",
        "benefits": [
            "Semua layanan Kelas Reguler",
            "Kamar rawat inap VIP berfasilitas lengkap",
            "Prioritas antrean poli & konsultasi lanjutan",
            "Masa aktif paket layanan 30 hari",
        ],
    },
    "vvip": {
        "name": "Kelas VVIP",
        "tariff": 650000,
        "days": 30,
        "tagline": "Suite perawatan eksklusif & pendampingan penuh",
        "benefits": [
            "Semua layanan Kelas Reguler & VIP",
            "Suite VVIP dengan ruang pendamping pribadi",
            "Akses layanan homecare & prioritas penuh",
            "Masa aktif paket layanan 30 hari",
        ],
    },
}

POLI_LIST = [
    "Poli Umum",
    "Poli Penyakit Dalam",
    "Poli Anak",
    "Poli Jantung",
    "Poli Mata",
    "IGD & Rawat Inap",
]

KANAL_RUBRIK = [
    "HOME",
    "AGRIBISNIS",
    "BERITA SEKILAS",
    "BUDIDAYA",
    "EDITORIAL",
    "EKONOMI BISNIS",
    "INSPIRASI",
]


def write_workflow_file(target_rel: str = WORKFLOW_REL_PATH) -> str:
    full_path = os.path.join(BASE_DIR, target_rel)
    os.makedirs(os.path.dirname(full_path), exist_ok=True)
    with open(full_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(WORKFLOW_YML)
    return full_path


# ---------------------------------------------------------------------------
# Database Helpers (SIMRS + SQLite)
# ---------------------------------------------------------------------------

def get_db() -> sqlite3.Connection:
    if "db" not in g:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        g.db = conn
    return g.db


@app.teardown_appcontext
def close_db(error=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def format_rupiah(amount: int | float | None) -> str:
    return f"Rp {int(amount or 0):,}".replace(",", ".")


def format_date_id(value: str | None) -> str:
    dt = parse_dt(value)
    if not dt:
        return "-"
    months = [
        "", "Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
        "Jul", "Agu", "Sep", "Okt", "Nov", "Des",
    ]
    return f"{dt.day:02d} {months[dt.month]} {dt.year}, {dt.strftime('%H:%M')}"


def remaining_days(value: str | None) -> int:
    dt = parse_dt(value)
    if not dt:
        return 0
    delta = dt - datetime.now()
    return max(0, delta.days + (1 if delta.seconds > 0 and delta.days >= 0 else 0))


def normalize_kelas(kelas: str | None) -> str:
    k = (kelas or "reguler").strip().lower()
    mapping = {"free": "reguler", "pro": "vip", "vip": "vvip"}
    k = mapping.get(k, k)
    return k if k in KELAS_RANK else "reguler"


def init_db() -> None:
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'pasien',
            tier TEXT NOT NULL DEFAULT 'reguler',
            expires_at TEXT DEFAULT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS contents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'Poli Umum',
            min_tier TEXT NOT NULL DEFAULT 'reguler',
            summary TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS subscriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_code TEXT NOT NULL,
            user_id INTEGER NOT NULL,
            tier TEXT NOT NULL,
            amount INTEGER NOT NULL,
            duration_days INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'paid',
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS pasien_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            no_rm TEXT NOT NULL,
            entry_type TEXT NOT NULL DEFAULT 'kunjungan',
            nama_pasien TEXT NOT NULL,
            kelas_layanan TEXT NOT NULL DEFAULT 'reguler',
            poli_unit TEXT NOT NULL DEFAULT 'Poli Umum',
            keluhan_catatan TEXT NOT NULL DEFAULT '',
            status_layanan TEXT NOT NULL DEFAULT 'Menunggu',
            created_at TEXT NOT NULL
        );
        """
    )

    user_count = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if user_count == 0:
        created = now_str()
        future = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
        db.executemany(
            """INSERT INTO users (name, email, password_hash, role, tier, expires_at, is_active, created_at)
               VALUES (?, ?, ?, ?, ?, ?, 1, ?)""",
            [
                ("dr. Hendra Wijaya (Admin SIMRS)", "admin@demo.id", generate_password_hash("123456"), "admin", "vvip", future, created),
                ("Budi Santoso", "vip@demo.id", generate_password_hash("123456"), "pasien", "vip", future, created),
                ("Siti Aminah", "reguler@demo.id", generate_password_hash("123456"), "pasien", "reguler", None, created),
            ],
        )

    content_count = db.execute("SELECT COUNT(*) FROM contents").fetchone()[0]
    if content_count == 0:
        created = now_str()
        samples = [
            (
                "Alur Pendaftaran Rawat Jalan & Pemeriksaan Awal",
                "Poli Umum",
                "reguler",
                "Panduan registrasi pasien baru, pengambilan nomor antrean, dan skrining tanda vital.",
                "<p>Pasien melakukan registrasi di loket atau portal, dilanjutkan pengukuran tekanan darah, suhu tubuh, dan keluhan utama sebelum pemeriksaan dokter.</p>",
                created,
            ),
            (
                "Edukasi Jadwal Kontrol & Persiapan Pemeriksaan Lab",
                "Poli Penyakit Dalam",
                "reguler",
                "Informasi persiapan puasa laboratorium dan kepatuhan jadwal kontrol berkala.",
                "<p>Pastikan pasien mengikuti instruksi puasa 8–10 jam bila menjalani pemeriksaan gula darah puasa atau profil lipid sebelum kunjungan.</p>",
                created,
            ),
            (
                "Prosedur Rawat Inap Kelas VIP & Koordinasi Dokter Spesialis",
                "IGD & Rawat Inap",
                "vip",
                "Tata laksana administrasi kamar VIP, visite dokter spesialis, dan pemantauan harian.",
                "<p><strong>Layanan VIP:</strong> Mencakup fasilitas kamar rawat inap VIP, koordinasi visite spesialis terjadwal, serta ringkasan rekam medis harian.</p>",
                created,
            ),
            (
                "Manajemen Rekam Medis, Rujukan & Riwayat Tindakan",
                "Poli Jantung",
                "vip",
                "Struktur pencatatan diagnosis, resep tindakan, dan alur rujukan internal antar-unit.",
                "<p><strong>Layanan VIP:</strong> Setiap catatan klinis terhubung dengan nomor rekam medis (No. RM) agar riwayat terapi mudah ditelusuri.</p>",
                created,
            ),
            (
                "Layanan Suite VVIP, Pendampingan Keluarga & Homecare",
                "IGD & Rawat Inap",
                "vvip",
                "Protap pelayanan prioritas VVIP, ruang pendamping, dan tindak lanjut perawatan rumah.",
                "<p><strong>Layanan VVIP:</strong> Menyediakan suite perawatan eksklusif, pendampingan layanan prioritas, serta rencana pemulihan pasca-rawat.</p>",
                created,
            ),
        ]
        db.executemany(
            """INSERT INTO contents (title, category, min_tier, summary, body, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            samples,
        )

    rec_count = db.execute("SELECT COUNT(*) FROM pasien_records").fetchone()[0]
    if rec_count == 0:
        created = now_str()
        seed_records = [
            ("RM-2026-0001", "kunjungan", "Siti Aminah", "reguler", "Poli Umum", "Demam ringan 2 hari & batuk", "Selesai"),
            ("RM-2026-0002", "rawat_inap", "Budi Santoso", "vip", "Poli Penyakit Dalam", "Observasi tekanan darah & pemulihan", "Dirawat"),
            ("RM-2026-0003", "resep_tindakan", "Dewi Kusuma", "vvip", "Poli Jantung", "EKG kontrol rutin & evaluasi obat", "Terjadwal"),
        ]
        db.executemany(
            """INSERT INTO pasien_records (no_rm, entry_type, nama_pasien, kelas_layanan, poli_unit, keluhan_catatan, status_layanan, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [(r[0], r[1], r[2], r[3], r[4], r[5], r[6], created) for r in seed_records],
        )

    db.commit()
    db.close()


def generate_no_rm(conn: sqlite3.Connection) -> str:
    prefix = f"RM-{datetime.now().strftime('%Y')}-"
    count = conn.execute("SELECT COUNT(*) FROM pasien_records").fetchone()[0] + 1
    code = f"{prefix}{count:04d}"
    while conn.execute("SELECT 1 FROM pasien_records WHERE no_rm = ?", (code,)).fetchone():
        count += 1
        code = f"{prefix}{count:04d}"
    return code


def add_pasien_record(
    entry_type: str,
    nama_pasien: str,
    kelas_layanan: str = "reguler",
    poli_unit: str = "Poli Umum",
    keluhan_catatan: str = "",
    status_layanan: str = "Menunggu",
    no_rm: str = "",
) -> tuple[bool, str]:
    etype = (entry_type or "kunjungan").strip().lower()
    if etype not in ("kunjungan", "rawat_inap", "resep_tindakan"):
        etype = "kunjungan"

    nama = (nama_pasien or "").strip()
    kelas = normalize_kelas(kelas_layanan)
    poli = (poli_unit or "Poli Umum").strip() or "Poli Umum"
    keluhan = (keluhan_catatan or "").strip()
    status = (status_layanan or "Menunggu").strip() or "Menunggu"

    if len(nama) < 2:
        return False, "Nama pasien wajib diisi (minimal 2 karakter)."

    init_db()
    created = now_str()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        rm_code = (no_rm or "").strip() or generate_no_rm(conn)
        conn.execute(
            """INSERT INTO pasien_records (no_rm, entry_type, nama_pasien, kelas_layanan, poli_unit, keluhan_catatan, status_layanan, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (rm_code, etype, nama, kelas, poli, keluhan, status, created),
        )
        conn.commit()
        return True, f"Data {etype.replace('_', ' ')} pasien '{nama}' ({rm_code}) berhasil disimpan ke database."
    finally:
        conn.close()


def delete_pasien_record(record_id: int) -> bool:
    if record_id <= 0:
        return False
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute("DELETE FROM pasien_records WHERE id = ?", (record_id,))
    conn.commit()
    conn.close()
    return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Security & Auth Helpers
# ---------------------------------------------------------------------------

def get_csrf_token() -> str:
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_hex(24)
        session["_csrf_token"] = token
    return token


def verify_csrf() -> None:
    sent = request.form.get("csrf_token", "")
    expected = session.get("_csrf_token", "")
    if not sent or not expected or not secrets.compare_digest(sent, expected):
        abort(400, description="Sesi formulir tidak valid (CSRF token mismatch). Silakan muat ulang halaman.")


def get_current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    if not user or int(user["is_active"]) != 1:
        session.pop("user_id", None)
        return None

    exp = parse_dt(user["expires_at"])
    if user["tier"] != "reguler" and exp and exp < datetime.now():
        db.execute("UPDATE users SET tier = 'reguler', expires_at = NULL WHERE id = ?", (user["id"],))
        db.commit()
        user = db.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()

    return user


def can_access_content(user, min_tier: str) -> bool:
    if not user or int(user["is_active"]) != 1:
        return False
    tier = normalize_kelas(user["tier"])
    exp = parse_dt(user["expires_at"])
    if tier != "reguler" and exp and exp < datetime.now():
        tier = "reguler"
    return KELAS_RANK.get(tier, 0) >= KELAS_RANK.get(normalize_kelas(min_tier), 99)


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not get_current_user():
            flash("Silakan masuk ke akun Anda terlebih dahulu.", "warning")
            return redirect(url_for("auth_page", mode="login"))
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = get_current_user()
        if not user or user["role"] != "admin":
            flash("Akses ditolak. Halaman ini khusus petugas/administrator SIMRS.", "danger")
            return redirect(url_for("index"))
        return fn(*args, **kwargs)
    return wrapper


@app.context_processor
def inject_globals():
    now = datetime.now()
    import calendar
    first_wd, num_days = calendar.monthrange(now.year, now.month)
    cal_days = [None] * first_wd + list(range(1, num_days + 1))
    month_names = [
        "", "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December",
    ]
    return {
        "csrf_token": get_csrf_token,
        "rupiah": format_rupiah,
        "fmt_date": format_date_id,
        "days_left": remaining_days,
        "plans": KELAS_INFO,
        "poli_list": POLI_LIST,
        "kanal_rubrik": KANAL_RUBRIK,
        "cal_label": f"{month_names[now.month]} {now.year}",
        "cal_days": cal_days,
        "cal_today": now.day,
    }


# ---------------------------------------------------------------------------
# Templates (Editorial News / AgribizNetwork Inspired SIMRS UI)
# ---------------------------------------------------------------------------

BASE_HEAD = """
<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{{ page_title }} — P-Care SIMRS Editorial</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Merriweather:wght@700;900&family=Source+Sans+3:wght@400;600;700&display=swap" rel="stylesheet" />
  <style>
    :root {
      --bg: #f4f5f7;
      --paper: #ffffff;
      --ink: #1e293b;
      --muted: #64748b;
      --line: #e2e8f0;
      --accent: #15803d;
      --accent-dark: #166534;
      --accent-soft: #dcfce7;
      --navy: #0f172a;
      --radius: 4px;
    }
    * { box-sizing: border-box; }
    html { scroll-behavior: smooth; }
    body {
      margin: 0;
      font-family: "Source Sans 3", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--ink);
      line-height: 1.65;
    }
    h1, h2, h3, .serif {
      font-family: "Merriweather", Georgia, serif;
      color: var(--navy);
    }
    a { color: inherit; }
    code {
      background: #f1f5f9;
      padding: 2px 6px;
      border-radius: 3px;
      font-size: 0.85em;
      color: var(--accent-dark);
    }
    .top-ticker {
      background: var(--navy);
      color: #cbd5e1;
      font-size: 0.8rem;
      padding: 6px 20px;
      border-bottom: 3px solid var(--accent);
    }
    .top-ticker-in {
      max-width: 1200px;
      margin: 0 auto;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      flex-wrap: wrap;
    }
    .masthead {
      background: var(--paper);
      border-bottom: 1px solid var(--line);
      padding: 18px 20px;
    }
    .masthead-in {
      max-width: 1200px;
      margin: 0 auto;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 16px;
      flex-wrap: wrap;
    }
    .brand {
      text-decoration: none;
      display: inline-flex;
      flex-direction: column;
    }
    .brand-title {
      font-family: "Merriweather", Georgia, serif;
      font-weight: 900;
      font-size: 1.55rem;
      color: var(--navy);
      letter-spacing: -0.02em;
      line-height: 1.1;
    }
    .brand-title span { color: var(--accent); }
    .brand-tag {
      font-size: 0.75rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: var(--muted);
      margin-top: 3px;
    }
    .cat-nav {
      background: var(--paper);
      border-bottom: 1px solid var(--line);
      position: sticky;
      top: 0;
      z-index: 50;
      box-shadow: 0 2px 6px rgba(15, 23, 42, 0.04);
    }
    .cat-nav-in {
      max-width: 1200px;
      margin: 0 auto;
      padding: 0 20px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      flex-wrap: wrap;
    }
    .cat-list {
      display: flex;
      align-items: center;
      overflow-x: auto;
      gap: 2px;
    }
    .cat-link {
      text-decoration: none;
      font-size: 0.82rem;
      font-weight: 700;
      letter-spacing: 0.04em;
      padding: 12px 13px;
      color: #334155;
      border-bottom: 3px solid transparent;
      white-space: nowrap;
      transition: all 0.15s ease;
    }
    .cat-link:hover, .cat-link.active {
      color: var(--accent);
      border-bottom-color: var(--accent);
      background: #f8fafc;
    }
    .container {
      max-width: 1200px;
      margin: 24px auto 56px;
      padding: 0 20px;
    }
    .editorial-grid {
      display: grid;
      grid-template-columns: minmax(0, 1fr) 330px;
      gap: 26px;
      align-items: start;
    }
    @media (max-width: 960px) {
      .editorial-grid { grid-template-columns: 1fr; }
    }
    .panel {
      background: var(--paper);
      border: 1px solid var(--line);
      border-radius: var(--radius);
      padding: 20px;
      margin-bottom: 22px;
    }
    .sec-bar {
      border-left: 4px solid var(--accent);
      padding-left: 12px;
      margin: 0 0 16px;
    }
    .sec-bar h2 { margin: 0; font-size: 1.15rem; }
    .sec-bar p { margin: 2px 0 0; font-size: 0.88rem; color: var(--muted); }
    .post-card {
      background: var(--paper);
      border: 1px solid var(--line);
      border-radius: var(--radius);
      padding: 20px;
      margin-bottom: 16px;
    }
    .post-card h3 {
      margin: 6px 0 8px;
      font-size: 1.18rem;
      line-height: 1.38;
    }
    .post-card h3 a { text-decoration: none; }
    .post-card h3 a:hover { color: var(--accent); }
    .post-meta {
      font-size: 0.78rem;
      color: var(--muted);
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }
    .widget {
      background: var(--paper);
      border: 1px solid var(--line);
      border-radius: var(--radius);
      padding: 18px;
      margin-bottom: 20px;
    }
    .widget-title {
      font-size: 0.86rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--navy);
      margin: 0 0 12px;
      padding-bottom: 8px;
      border-bottom: 2px solid var(--accent);
    }
    .recent-list {
      list-style: none;
      padding: 0;
      margin: 0;
    }
    .recent-list li {
      padding: 8px 0;
      border-bottom: 1px solid #f1f5f9;
      font-size: 0.9rem;
    }
    .recent-list li:last-child { border-bottom: none; }
    .recent-list a { text-decoration: none; font-weight: 600; color: var(--ink); }
    .recent-list a:hover { color: var(--accent); }
    .cal-grid {
      display: grid;
      grid-template-columns: repeat(7, 1fr);
      gap: 4px;
      text-align: center;
      font-size: 0.78rem;
    }
    .cal-head { font-weight: 700; color: var(--muted); padding: 4px 0; }
    .cal-cell { padding: 5px 0; border-radius: 3px; color: #334155; }
    .cal-today { background: var(--accent); color: #fff; font-weight: 700; }
    .btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      padding: 8px 14px;
      border-radius: var(--radius);
      border: 1px solid #cbd5e1;
      background: #fff;
      color: var(--ink);
      font-family: inherit;
      font-weight: 600;
      font-size: 0.86rem;
      text-decoration: none;
      cursor: pointer;
    }
    .btn:hover { background: #f8fafc; border-color: #94a3b8; }
    .btn-primary { background: var(--accent); border-color: var(--accent); color: #fff; }
    .btn-primary:hover { background: var(--accent-dark); }
    .btn-vip { background: var(--navy); border-color: var(--navy); color: #fff; }
    .btn-danger { background: #fff; border-color: #fecaca; color: #b91c1c; }
    .btn-danger:hover { background: #fee2e2; }
    .btn-sm { padding: 5px 10px; font-size: 0.8rem; }
    .badge {
      display: inline-block;
      padding: 2px 8px;
      border-radius: 3px;
      font-size: 0.72rem;
      font-weight: 700;
      background: #e2e8f0;
      color: #334155;
    }
    .badge-reguler { background: #e0f2fe; color: #0369a1; }
    .badge-vip { background: #fef3c7; color: #92400e; }
    .badge-vvip { background: #f3e8ff; color: #6b21a8; }
    .badge-active { background: var(--accent-soft); color: var(--accent-dark); }
    .alert {
      padding: 11px 15px;
      border-radius: var(--radius);
      margin-bottom: 16px;
      border-left: 4px solid var(--accent);
      background: #fff;
      font-size: 0.9rem;
    }
    .alert-warning { border-left-color: #d97706; background: #fffbeb; color: #92400e; }
    .alert-danger { border-left-color: #dc2626; background: #fef2f2; color: #991b1b; }
    .alert-success { border-left-color: var(--accent); background: #f0fdf4; color: var(--accent-dark); }
    .grid-3 { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 16px; }
    .grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 18px; }
    .price-tag { font-size: 1.35rem; font-weight: 700; color: var(--accent-dark); margin: 8px 0 4px; }
    .benefit-list { list-style: none; padding: 0; margin: 10px 0 16px; font-size: 0.86rem; color: #475569; }
    .benefit-list li { padding: 3px 0; }
    .benefit-list li::before { content: "▸ "; color: var(--accent); font-weight: 700; }
    .form-group { margin-bottom: 12px; }
    .form-label { display: block; font-size: 0.82rem; font-weight: 700; margin-bottom: 4px; color: #334155; }
    .form-control {
      width: 100%;
      padding: 8px 10px;
      border: 1px solid #cbd5e1;
      border-radius: var(--radius);
      font-size: 0.88rem;
      font-family: inherit;
      background: #fff;
      color: var(--ink);
    }
    .table-wrap { overflow-x: auto; border: 1px solid var(--line); border-radius: var(--radius); }
    table { width: 100%; border-collapse: collapse; background: #fff; }
    th, td { padding: 10px 12px; border-bottom: 1px solid var(--line); text-align: left; font-size: 0.85rem; }
    th { background: #f8fafc; font-weight: 700; color: var(--navy); }
    .stat-card { background: var(--paper); border: 1px solid var(--line); border-top: 3px solid var(--accent); border-radius: var(--radius); padding: 16px; }
    .stat-label { font-size: 0.78rem; color: var(--muted); font-weight: 700; text-transform: uppercase; }
    .stat-val { font-size: 1.45rem; font-weight: 700; color: var(--navy); margin-top: 4px; }
    .footer {
      background: var(--navy);
      color: #94a3b8;
      padding: 24px 20px;
      text-align: center;
      font-size: 0.85rem;
      border-top: 3px solid var(--accent);
    }
  </style>
</head>
<body>
  <div class="top-ticker">
    <div class="top-ticker-in">
      <span>Edisi Portal SIMRS &amp; Layanan Kesehatan Terpadu</span>
      <span>
        {% if user %}
          Masuk sebagai <strong>{{ user['name'] }}</strong> (<span class="badge badge-{{ user['tier'] }}">{{ user['tier']|upper }}</span>)
        {% else %}
          Portal Pasien &amp; Petugas SIMRS
        {% endif %}
      </span>
    </div>
  </div>

  <div class="masthead">
    <div class="masthead-in">
      <a href="{{ url_for('index') }}" class="brand">
        <div class="brand-title">P-CARE <span>SIMRS</span></div>
        <div class="brand-tag">Portal Layanan Kelas Perawatan, Panduan Poli &amp; Data Pasien</div>
      </a>
      <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
        <a href="{{ url_for('index') }}#registrasi-pasien" class="btn btn-primary btn-sm">+ Input Pasien</a>
        {% if user %}
          <a href="{{ url_for('dashboard') }}" class="btn btn-sm">Portal Pasien</a>
          {% if user['role'] == 'admin' %}
            <a href="{{ url_for('admin') }}" class="btn btn-sm">Admin SIMRS</a>
          {% endif %}
          <a href="{{ url_for('logout') }}" class="btn btn-sm">Keluar</a>
        {% else %}
          <a href="{{ url_for('auth_page', mode='login') }}" class="btn btn-sm">Masuk</a>
          <a href="{{ url_for('auth_page', mode='register') }}" class="btn btn-sm">Daftar</a>
        {% endif %}
      </div>
    </div>
  </div>

  <div class="cat-nav">
    <div class="cat-nav-in">
      <nav class="cat-list">
        <a href="{{ url_for('index') }}" class="cat-link {{ 'active' if active_nav == 'home' else '' }}">HOME</a>
        <a href="{{ url_for('index') }}#kelas" class="cat-link">KELAS LAYANAN</a>
        <a href="{{ url_for('index') }}#panduan" class="cat-link">PANDUAN POLI</a>
        <a href="{{ url_for('index') }}#registrasi-pasien" class="cat-link">DATA PASIEN</a>
        {% for poli in poli_list %}
          <a href="{{ url_for('index', q=poli) }}#panduan" class="cat-link">{{ poli|upper }}</a>
        {% endfor %}
      </nav>
    </div>
  </div>

  <main class="container">
    {% with messages = get_flashed_messages(with_categories=true) %}
      {% for category, msg in messages %}
        <div class="alert alert-{{ category }}">{{ msg }}</div>
      {% endfor %}
    {% endwith %}
"""

BASE_FOOT = """
  </main>
  <footer class="footer">
    &copy; 2026 P-Care SIMRS &bull; Tata Letak Editorial Berita &amp; Sidebar Bergaya Portal Media
  </footer>
</body>
</html>
"""

HOME_HTML = BASE_HEAD + """
    {% if read_item %}
      <section class="panel" style="border-left: 4px solid var(--accent);">
        <div style="display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap;">
          <div class="post-meta">
            <span class="badge badge-{{ read_item['min_tier'] }}">KELAS {{ read_item['min_tier']|upper }}</span>
            &bull; {{ read_item['category'] }} &bull; {{ fmt_date(read_item['created_at']) }}
          </div>
          <a href="{{ url_for('index', q=q, tier=filter_tier) }}#panduan" class="btn btn-sm">Tutup Panduan</a>
        </div>
        <h2 style="margin:10px 0 10px;">{{ read_item['title'] }}</h2>
        <div>{{ read_item['body']|safe }}</div>
      </section>
    {% endif %}

    <div class="editorial-grid">
      <div>
        <section id="panduan" class="panel">
          <div class="sec-bar">
            <h2>Panduan &amp; Informasi Layanan Poli</h2>
            <p>Menampilkan {{ contents|length }} artikel panduan layanan.</p>
          </div>
          <form method="get" action="{{ url_for('index') }}#panduan" style="display:flex; gap:8px; flex-wrap:wrap; margin-bottom:18px;">
            <input type="text" name="q" value="{{ q }}" placeholder="Cari topik atau poli..." class="form-control" style="flex:1; min-width:180px;" />
            <select name="tier" class="form-control" style="width:140px;">
              <option value="all" {% if filter_tier == 'all' %}selected{% endif %}>Semua Kelas</option>
              <option value="reguler" {% if filter_tier == 'reguler' %}selected{% endif %}>Reguler</option>
              <option value="vip" {% if filter_tier == 'vip' %}selected{% endif %}>VIP</option>
              <option value="vvip" {% if filter_tier == 'vvip' %}selected{% endif %}>VVIP</option>
            </select>
            <button class="btn btn-primary" type="submit">Cari</button>
            {% if q or filter_tier != 'all' %}
              <a href="{{ url_for('index') }}#panduan" class="btn">Reset</a>
            {% endif %}
          </form>

          {% if contents %}
            {% for item in contents %}
              {% set unlocked = can_access(user, item['min_tier']) %}
              <article class="post-card" style="margin-bottom:14px;">
                <div class="post-meta">
                  <span class="badge badge-{{ item['min_tier'] }}">{{ item['min_tier']|upper }}</span>
                  &bull; {{ item['category'] }} &bull; {{ fmt_date(item['created_at']).split(',')[0] }}
                </div>
                <h3>
                  {% if unlocked %}
                    <a href="{{ url_for('index', read=item['id'], q=q, tier=filter_tier) }}#panduan">{{ item['title'] }}</a>
                  {% else %}
                    {{ item['title'] }}
                  {% endif %}
                </h3>
                <p style="margin:0 0 12px; color:#475569; font-size:0.94rem;">{{ item['summary'] }}</p>
                {% if unlocked %}
                  <a class="btn btn-primary btn-sm" href="{{ url_for('index', read=item['id'], q=q, tier=filter_tier) }}#panduan">Baca Selengkapnya &raquo;</a>
                {% else %}
                  <a class="btn btn-sm" href="{{ url_for('dashboard') if user else url_for('auth_page', mode='login') }}">Kelas {{ item['min_tier']|upper }}</a>
                {% endif %}
              </article>
            {% endfor %}
          {% else %}
            <p style="color:var(--muted); margin:0;">Tidak ada panduan yang cocok dengan pencarian.</p>
          {% endif %}
        </section>

        <section id="kelas" class="panel">
          <div class="sec-bar">
            <h2>Kelas Layanan Perawatan</h2>
            <p>Perbandingan tarif dan fasilitas rawat jalan maupun rawat inap.</p>
          </div>
          <div class="grid-3">
            {% for key in ['reguler', 'vip', 'vvip'] %}
              {% set p = plans[key] %}
              <div class="post-card" style="margin-bottom:0; display:flex; flex-direction:column; justify-content:space-between;">
                <div>
                  <span class="badge badge-{{ key }}">{{ key|upper }}</span>
                  <h3 style="margin:8px 0 2px; font-size:1.02rem;">{{ p['name'] }}</h3>
                  <div class="price-tag">{{ rupiah(p['tariff']) }}</div>
                  <p style="margin:0; font-size:0.84rem; color:var(--muted);">{{ p['tagline'] }}</p>
                  <ul class="benefit-list">
                    {% for feat in p['benefits'] %}
                      <li>{{ feat }}</li>
                    {% endfor %}
                  </ul>
                </div>
                {% if user %}
                  <a href="{{ url_for('dashboard') }}" class="btn btn-sm {{ 'btn-vip' if key == 'vvip' else ('btn-primary' if key == 'vip' else '') }}">
                    {{ 'Aktif' if user['tier'] == key else 'Kelola Kelas' }}
                  </a>
                {% else %}
                  <a href="{{ url_for('auth_page', mode='register', tier=key) }}" class="btn btn-sm {{ 'btn-vip' if key == 'vvip' else ('btn-primary' if key == 'vip' else '') }}">
                    Daftar {{ key|upper }}
                  </a>
                {% endif %}
              </div>
            {% endfor %}
          </div>
        </section>

        <section id="registrasi-pasien" class="panel">
          <div class="sec-bar">
            <h2>Input Data Pasien &amp; Rekam Layanan</h2>
            <p>Simpan kunjungan rawat jalan, rawat inap, atau resep/tindakan ke tabel <code>pasien_records</code>.</p>
          </div>
          <form method="post" action="{{ url_for('submit_pasien_record') }}" style="margin-bottom:20px;">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
            <div class="grid-2">
              <div class="form-group">
                <label class="form-label">Jenis Data</label>
                <select name="entry_type" class="form-control">
                  <option value="kunjungan">Kunjungan Rawat Jalan</option>
                  <option value="rawat_inap">Rawat Inap</option>
                  <option value="resep_tindakan">Resep &amp; Tindakan</option>
                </select>
              </div>
              <div class="form-group">
                <label class="form-label">Kelas Layanan</label>
                <select name="kelas_layanan" class="form-control">
                  <option value="reguler">Reguler</option>
                  <option value="vip">VIP</option>
                  <option value="vvip">VVIP</option>
                </select>
              </div>
            </div>
            <div class="grid-2">
              <div class="form-group">
                <label class="form-label">Nama Pasien</label>
                <input type="text" name="nama_pasien" class="form-control" placeholder="Nama pasien..." required />
              </div>
              <div class="form-group">
                <label class="form-label">Poli / Unit</label>
                <select name="poli_unit" class="form-control">
                  {% for poli in poli_list %}
                    <option value="{{ poli }}">{{ poli }}</option>
                  {% endfor %}
                </select>
              </div>
            </div>
            <div class="grid-2">
              <div class="form-group">
                <label class="form-label">No. RM (Opsional)</label>
                <input type="text" name="no_rm" class="form-control" placeholder="Otomatis jika kosong" />
              </div>
              <div class="form-group">
                <label class="form-label">Status Layanan</label>
                <select name="status_layanan" class="form-control">
                  <option value="Menunggu">Menunggu</option>
                  <option value="Diperiksa">Diperiksa</option>
                  <option value="Dirawat">Dirawat</option>
                  <option value="Selesai">Selesai</option>
                </select>
              </div>
            </div>
            <div class="form-group">
              <label class="form-label">Keluhan / Diagnosis / Catatan</label>
              <textarea name="keluhan_catatan" rows="2" class="form-control" required></textarea>
            </div>
            <button type="submit" class="btn btn-primary">Simpan Data Pasien</button>
          </form>

          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>No. RM &amp; Pasien</th>
                  <th>Jenis &amp; Poli</th>
                  <th>Keluhan &amp; Status</th>
                  <th>Aksi</th>
                </tr>
              </thead>
              <tbody>
                {% if pasien_records %}
                  {% for rec in pasien_records %}
                    <tr>
                      <td><code>{{ rec['no_rm'] }}</code><br /><strong>{{ rec['nama_pasien'] }}</strong></td>
                      <td>
                        <span class="badge">{{ rec['entry_type'].replace('_', ' ')|upper }}</span><br />
                        <small>{{ rec['poli_unit'] }} (<span class="badge badge-{{ rec['kelas_layanan'] }}">{{ rec['kelas_layanan']|upper }}</span>)</small>
                      </td>
                      <td>{{ rec['keluhan_catatan'] }}<br /><span class="badge badge-active">{{ rec['status_layanan'] }}</span></td>
                      <td>
                        <form method="post" action="{{ url_for('delete_pasien_record_route') }}" onsubmit="return confirm('Hapus data pasien ini?');">
                          <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
                          <input type="hidden" name="record_id" value="{{ rec['id'] }}" />
                          <button type="submit" class="btn btn-danger btn-sm">Hapus</button>
                        </form>
                      </td>
                    </tr>
                  {% endfor %}
                {% else %}
                  <tr><td colspan="4" style="text-align:center; color:var(--muted);">Belum ada data pasien tersimpan.</td></tr>
                {% endif %}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      <aside>
        <div class="widget">
          <div class="widget-title">Pencarian Cepat</div>
          <form method="get" action="{{ url_for('index') }}#panduan" style="display:flex; gap:6px;">
            <input type="text" name="q" value="{{ q }}" placeholder="Search for..." class="form-control" />
            <button type="submit" class="btn btn-primary btn-sm">Cari</button>
          </form>
        </div>

        <div class="widget">
          <div class="widget-title">Kalender Layanan &bull; {{ cal_label }}</div>
          <div class="cal-grid">
            <div class="cal-head">M</div><div class="cal-head">T</div><div class="cal-head">W</div>
            <div class="cal-head">T</div><div class="cal-head">F</div><div class="cal-head">S</div><div class="cal-head">S</div>
            {% for d in cal_days %}
              {% if d %}
                <div class="cal-cell {{ 'cal-today' if d == cal_today else '' }}">{{ d }}</div>
              {% else %}
                <div class="cal-cell"></div>
              {% endif %}
            {% endfor %}
          </div>
        </div>

        <div class="widget">
          <div class="widget-title">Panduan Terbaru</div>
          <ul class="recent-list">
            {% for item in contents[:6] %}
              <li>
                <a href="{{ url_for('index', read=item['id']) }}#panduan">{{ item['title'] }}</a>
                <div style="font-size:0.76rem; color:var(--muted);">{{ item['category'] }}</div>
              </li>
            {% endfor %}
          </ul>
        </div>

        <div class="widget">
          <div class="widget-title">Ringkasan Rekam Pasien</div>
          <p style="margin:0 0 8px; font-size:0.88rem; color:#475569;">
            Total data aktif di tabel <code>pasien_records</code>: <strong>{{ pasien_records|length }}</strong> entri.
          </p>
          <a href="#registrasi-pasien" class="btn btn-sm" style="width:100%;">Kelola Data Pasien</a>
        </div>
      </aside>
    </div>
""" + BASE_FOOT

AUTH_HTML = BASE_HEAD + """
    <div style="max-width:440px; margin:16px auto;">
      <div class="panel">
        <div style="display:flex; gap:8px; margin-bottom:16px;">
          <a class="btn {{ 'btn-primary' if mode == 'login' else '' }}" style="flex:1;" href="{{ url_for('auth_page', mode='login') }}">Masuk</a>
          <a class="btn {{ 'btn-primary' if mode == 'register' else '' }}" style="flex:1;" href="{{ url_for('auth_page', mode='register') }}">Daftar</a>
        </div>
        <form method="post" action="{{ url_for('auth_submit') }}">
          <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
          <input type="hidden" name="mode" value="{{ mode }}" />
          {% if mode == 'register' %}
            <div class="form-group"><label class="form-label">Nama Lengkap</label><input type="text" name="name" class="form-control" required /></div>
          {% endif %}
          <div class="form-group"><label class="form-label">Email</label><input type="email" name="email" class="form-control" required /></div>
          <div class="form-group"><label class="form-label">Kata Sandi</label><input type="password" name="password" class="form-control" required /></div>
          {% if mode == 'register' %}
            <div class="form-group">
              <label class="form-label">Kelas Layanan Awal</label>
              <select name="tier" class="form-control">
                <option value="reguler" {% if selected_tier == 'reguler' %}selected{% endif %}>Reguler — Rp 0</option>
                <option value="vip" {% if selected_tier == 'vip' %}selected{% endif %}>VIP — Rp 250.000 / 30 hari</option>
                <option value="vvip" {% if selected_tier == 'vvip' %}selected{% endif %}>VVIP — Rp 650.000 / 30 hari</option>
              </select>
            </div>
          {% endif %}
          <button class="btn btn-primary" style="width:100%;" type="submit">{{ 'Daftar Akun' if mode == 'register' else 'Masuk' }}</button>
        </form>
        <div style="margin-top:16px; padding-top:12px; border-top:1px solid var(--line); font-size:0.82rem; color:var(--muted);">
          <strong>Demo:</strong> Admin: <code>admin@demo.id</code> &bull; VIP: <code>vip@demo.id</code> &bull; Reguler: <code>reguler@demo.id</code> (sandi: <code>123456</code>)
        </div>
      </div>
    </div>
""" + BASE_FOOT

DASHBOARD_HTML = BASE_HEAD + """
    <div class="sec-bar">
      <h2>Portal Pasien</h2>
      <p>Kelola kelas layanan perawatan, profil akun, dan riwayat administrasi.</p>
    </div>
    <div class="grid-3" style="margin-bottom:20px;">
      <div class="stat-card"><div class="stat-label">Kelas Aktif</div><div class="stat-val">{{ user['tier']|upper }}</div></div>
      <div class="stat-card"><div class="stat-label">Sisa Masa Layanan</div><div class="stat-val">{{ (days_left(user['expires_at']) ~ ' Hari') if user['expires_at'] else 'Dasar' }}</div></div>
      <div class="stat-card"><div class="stat-label">Panduan Dapat Diakses</div><div class="stat-val">{{ accessible_count }} / {{ total_contents }}</div></div>
    </div>
    <div class="grid-2" style="margin-bottom:20px;">
      <div class="panel">
        <h3 style="margin-top:0;">Profil Akun</h3>
        <form method="post" action="{{ url_for('update_profile') }}">
          <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
          <div class="form-group"><label class="form-label">Nama Lengkap</label><input type="text" name="name" value="{{ user['name'] }}" class="form-control" required /></div>
          <div class="form-group"><label class="form-label">Email</label><input type="email" value="{{ user['email'] }}" class="form-control" disabled /></div>
          <div class="form-group"><label class="form-label">Kata Sandi Baru</label><input type="password" name="new_password" class="form-control" placeholder="Kosongkan jika tidak diganti" /></div>
          <button type="submit" class="btn btn-primary">Simpan Perubahan</button>
        </form>
      </div>
      <div class="panel">
        <h3 style="margin-top:0;">Kelola Kelas Layanan</h3>
        <form method="post" action="{{ url_for('subscribe') }}" style="display:flex; flex-direction:column; gap:10px;">
          <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
          <button class="btn" type="submit" name="tier" value="reguler">Kelas Reguler (Rp 0)</button>
          <button class="btn btn-primary" type="submit" name="tier" value="vip">{{ 'Perpanjang VIP (+30 Hari)' if user['tier'] == 'vip' else 'Aktifkan VIP' }} — Rp 250.000</button>
          <button class="btn btn-vip" type="submit" name="tier" value="vvip">{{ 'Perpanjang VVIP (+30 Hari)' if user['tier'] == 'vvip' else 'Aktifkan VVIP' }} — Rp 650.000</button>
        </form>
      </div>
    </div>
    <div class="panel">
      <h3 style="margin-top:0;">Riwayat Administrasi</h3>
      <div class="table-wrap">
        <table>
          <thead><tr><th>No. Kwitansi</th><th>Tanggal</th><th>Kelas</th><th>Durasi</th><th>Tarif</th><th>Status</th></tr></thead>
          <tbody>
            {% if transactions %}
              {% for tx in transactions %}
                <tr>
                  <td><code>{{ tx['invoice_code'] }}</code></td>
                  <td>{{ fmt_date(tx['created_at']) }}</td>
                  <td><span class="badge badge-{{ tx['tier'] }}">{{ tx['tier']|upper }}</span></td>
                  <td>{{ tx['duration_days'] }} hari</td>
                  <td>{{ rupiah(tx['amount']) }}</td>
                  <td><span class="badge badge-active">{{ tx['status']|upper }}</span></td>
                </tr>
              {% endfor %}
            {% else %}
              <tr><td colspan="6" style="text-align:center; color:var(--muted);">Belum ada riwayat administrasi.</td></tr>
            {% endif %}
          </tbody>
        </table>
      </div>
    </div>
""" + BASE_FOOT

ADMIN_HTML = BASE_HEAD + """
    <div class="sec-bar">
      <h2>Panel Admin SIMRS</h2>
      <p>Manajemen akun pasien, kelas perawatan, dan publikasi panduan poli.</p>
    </div>
    <div class="grid-3" style="margin-bottom:20px;">
      <div class="stat-card"><div class="stat-label">Total Akun</div><div class="stat-val">{{ stats['total_users'] }}</div></div>
      <div class="stat-card"><div class="stat-label">Akun VIP / VVIP</div><div class="stat-val">{{ stats['paid_users'] }}</div></div>
      <div class="stat-card"><div class="stat-label">Total Tarif</div><div class="stat-val">{{ rupiah(stats['total_revenue']) }}</div></div>
    </div>
    <div class="panel">
      <h3 style="margin-top:0;">Manajemen Akun &amp; Kelas</h3>
      <div class="table-wrap">
        <table style="min-width:740px;">
          <thead><tr><th>Pengguna</th><th>Peran</th><th>Kelas</th><th>Tambah Hari</th><th>Berlaku Hingga</th><th>Aktif</th><th>Aksi</th></tr></thead>
          <tbody>
            {% for u in users %}
              <tr>
                <form method="post" action="{{ url_for('admin_update_user') }}">
                  <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
                  <input type="hidden" name="user_id" value="{{ u['id'] }}" />
                  <td><strong>{{ u['name'] }}</strong><br /><small style="color:var(--muted);">{{ u['email'] }}</small></td>
                  <td>{{ u['role'] }}</td>
                  <td>
                    <select name="tier" class="form-control" style="padding:4px 8px; width:105px;">
                      <option value="reguler" {% if u['tier'] == 'reguler' %}selected{% endif %}>Reguler</option>
                      <option value="vip" {% if u['tier'] == 'vip' %}selected{% endif %}>VIP</option>
                      <option value="vvip" {% if u['tier'] == 'vvip' %}selected{% endif %}>VVIP</option>
                    </select>
                  </td>
                  <td><input type="number" name="add_days" value="0" min="0" max="365" class="form-control" style="padding:4px 8px; width:75px;" /></td>
                  <td>{{ fmt_date(u['expires_at']).split(',')[0] if u['expires_at'] else '-' }}</td>
                  <td><input type="checkbox" name="is_active" value="1" {% if u['is_active'] == 1 %}checked{% endif %} /></td>
                  <td><button class="btn btn-primary btn-sm" type="submit">Simpan</button></td>
                </form>
              </tr>
            {% endfor %}
          </tbody>
        </table>
      </div>
    </div>
    <div class="grid-2">
      <div class="panel">
        <h3 style="margin-top:0;">Tambah Panduan Baru</h3>
        <form method="post" action="{{ url_for('admin_add_content') }}">
          <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
          <div class="form-group"><label class="form-label">Judul</label><input type="text" name="title" class="form-control" required /></div>
          <div class="grid-2">
            <div class="form-group">
              <label class="form-label">Kategori / Poli</label>
              <select name="category" class="form-control">
                {% for poli in poli_list %}
                  <option value="{{ poli }}">{{ poli }}</option>
                {% endfor %}
              </select>
            </div>
            <div class="form-group">
              <label class="form-label">Minimal Kelas</label>
              <select name="min_tier" class="form-control">
                <option value="reguler">Reguler</option><option value="vip">VIP</option><option value="vvip">VVIP</option>
              </select>
            </div>
          </div>
          <div class="form-group"><label class="form-label">Ringkasan</label><input type="text" name="summary" class="form-control" required /></div>
          <div class="form-group"><label class="form-label">Isi Panduan</label><textarea name="body" rows="4" class="form-control" required></textarea></div>
          <button class="btn btn-primary" type="submit">Publikasikan</button>
        </form>
      </div>
      <div class="panel">
        <h3 style="margin-top:0;">Daftar Panduan ({{ contents|length }})</h3>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Judul</th><th>Kelas</th><th>Aksi</th></tr></thead>
            <tbody>
              {% for c in contents %}
                <tr>
                  <td><strong>{{ c['title'] }}</strong><br /><small style="color:var(--muted);">{{ c['category'] }}</small></td>
                  <td><span class="badge badge-{{ c['min_tier'] }}">{{ c['min_tier']|upper }}</span></td>
                  <td>
                    <form method="post" action="{{ url_for('admin_delete_content') }}" onsubmit="return confirm('Hapus panduan ini?');">
                      <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
                      <input type="hidden" name="content_id" value="{{ c['id'] }}" />
                      <button type="submit" class="btn btn-danger btn-sm">Hapus</button>
                    </form>
                  </td>
                </tr>
              {% endfor %}
            </tbody>
          </table>
        </div>
      </div>
    </div>
""" + BASE_FOOT


# ---------------------------------------------------------------------------
# Routes (SIMRS Flask Mode)
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    init_db()
    user = get_current_user()
    q = (request.args.get("q") or "").strip()
    filter_tier = normalize_kelas(request.args.get("tier")) if (request.args.get("tier") and request.args.get("tier") != "all") else "all"

    sql = "SELECT * FROM contents WHERE 1=1"
    params = []
    if filter_tier != "all":
        sql += " AND min_tier = ?"
        params.append(filter_tier)
    if q:
        sql += " AND (title LIKE ? OR summary LIKE ? OR category LIKE ?)"
        like = f"%{q}%"
        params.extend([like, like, like])
    sql += " ORDER BY id DESC"

    db = get_db()
    contents = db.execute(sql, params).fetchall()
    pasien_records = db.execute("SELECT * FROM pasien_records ORDER BY id DESC LIMIT 25").fetchall()

    read_item = None
    read_id = request.args.get("read")
    if read_id and read_id.isdigit():
        candidate = db.execute("SELECT * FROM contents WHERE id = ?", (int(read_id),)).fetchone()
        if candidate and can_access_content(user, candidate["min_tier"]):
            read_item = candidate
        else:
            flash("Panduan ini terkunci. Masuk atau sesuaikan kelas layanan Anda.", "warning")

    return render_template_string(
        HOME_HTML,
        page_title="Beranda SIMRS",
        active_nav="home",
        user=user,
        contents=contents,
        pasien_records=pasien_records,
        read_item=read_item,
        q=q,
        filter_tier=filter_tier,
        can_access=can_access_content,
    )


@app.route("/pasien/input", methods=["POST"])
def submit_pasien_record():
    verify_csrf()
    entry_type = request.form.get("entry_type") or "kunjungan"
    kelas_layanan = request.form.get("kelas_layanan") or "reguler"
    nama_pasien = request.form.get("nama_pasien") or ""
    poli_unit = request.form.get("poli_unit") or "Poli Umum"
    no_rm = request.form.get("no_rm") or ""
    status_layanan = request.form.get("status_layanan") or "Menunggu"
    keluhan_catatan = request.form.get("keluhan_catatan") or ""

    ok, msg = add_pasien_record(
        entry_type=entry_type,
        nama_pasien=nama_pasien,
        kelas_layanan=kelas_layanan,
        poli_unit=poli_unit,
        keluhan_catatan=keluhan_catatan,
        status_layanan=status_layanan,
        no_rm=no_rm,
    )
    flash(msg, "success" if ok else "warning")
    return redirect(url_for("index") + "#registrasi-pasien")


@app.route("/pasien/delete", methods=["POST"])
def delete_pasien_record_route():
    verify_csrf()
    record_id = int(request.form.get("record_id") or 0)
    if delete_pasien_record(record_id):
        flash("Data pasien berhasil dihapus dari database.", "success")
    return redirect(url_for("index") + "#registrasi-pasien")


@app.route("/auth")
def auth_page():
    user = get_current_user()
    if user:
        return redirect(url_for("dashboard"))
    mode = request.args.get("mode") or "login"
    if mode not in ("login", "register"):
        mode = "login"
    selected_tier = normalize_kelas(request.args.get("tier")) if request.args.get("tier") else "reguler"
    return render_template_string(
        AUTH_HTML,
        page_title="Daftar" if mode == "register" else "Masuk",
        active_nav="auth",
        user=None,
        mode=mode,
        selected_tier=selected_tier,
    )


@app.route("/auth", methods=["POST"])
def auth_submit():
    verify_csrf()
    mode = request.form.get("mode") or "login"
    email = (request.form.get("email") or "").strip().lower()
    password = request.form.get("password") or ""
    db = get_db()

    if mode == "register":
        name = (request.form.get("name") or "").strip()
        tier = normalize_kelas(request.form.get("tier"))

        if len(name) < 2 or "@" not in email or len(password) < 6:
            flash("Lengkapi nama (min. 2 huruf), email valid, dan kata sandi minimal 6 karakter.", "warning")
            return redirect(url_for("auth_page", mode="register"))

        existing = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            flash("Email sudah terdaftar. Silakan masuk.", "warning")
            return redirect(url_for("auth_page", mode="login"))

        plan = KELAS_INFO[tier]
        created = now_str()
        expires_at = (
            (datetime.now() + timedelta(days=plan["days"])).strftime("%Y-%m-%d %H:%M:%S")
            if plan["days"] > 0
            else None
        )

        cur = db.execute(
            """INSERT INTO users (name, email, password_hash, role, tier, expires_at, is_active, created_at)
               VALUES (?, ?, ?, 'pasien', ?, ?, 1, ?)""",
            (name, email, generate_password_hash(password), tier, expires_at, created),
        )
        user_id = cur.lastrowid

        if tier != "reguler":
            inv = f"KWT-{datetime.now().strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
            db.execute(
                """INSERT INTO subscriptions (invoice_code, user_id, tier, amount, duration_days, status, created_at)
                   VALUES (?, ?, ?, ?, ?, 'paid', ?)""",
                (inv, user_id, tier, plan["tariff"], plan["days"], created),
            )

        db.commit()
        session["user_id"] = user_id
        flash(f"Selamat datang, {name}! Kelas layanan {tier.upper()} aktif.", "success")
        return redirect(url_for("dashboard"))

    user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if not user or not check_password_hash(user["password_hash"], password):
        flash("Email atau kata sandi tidak sesuai.", "danger")
        return redirect(url_for("auth_page", mode="login"))

    if int(user["is_active"]) != 1:
        flash("Akun Anda sedang dinonaktifkan.", "danger")
        return redirect(url_for("auth_page", mode="login"))

    session["user_id"] = user["id"]
    flash(f"Berhasil masuk sebagai {user['name']}.", "success")
    return redirect(url_for("dashboard"))


@app.route("/logout")
def logout():
    session.clear()
    flash("Anda telah keluar dari sesi SIMRS.", "success")
    return redirect(url_for("index"))


@app.route("/dashboard")
@login_required
def dashboard():
    user = get_current_user()
    db = get_db()
    transactions = db.execute(
        "SELECT * FROM subscriptions WHERE user_id = ? ORDER BY id DESC",
        (user["id"],),
    ).fetchall()
    all_contents = db.execute("SELECT min_tier FROM contents").fetchall()
    accessible_count = sum(1 for c in all_contents if can_access_content(user, c["min_tier"]))

    return render_template_string(
        DASHBOARD_HTML,
        page_title="Portal Pasien",
        active_nav="dashboard",
        user=user,
        transactions=transactions,
        accessible_count=accessible_count,
        total_contents=len(all_contents),
    )


@app.route("/profile/update", methods=["POST"])
@login_required
def update_profile():
    verify_csrf()
    user = get_current_user()
    name = (request.form.get("name") or "").strip()
    new_password = request.form.get("new_password") or ""

    if len(name) < 2:
        flash("Nama minimal 2 karakter.", "warning")
        return redirect(url_for("dashboard"))

    db = get_db()
    if new_password:
        if len(new_password) < 6:
            flash("Kata sandi baru minimal 6 karakter.", "warning")
            return redirect(url_for("dashboard"))
        db.execute(
            "UPDATE users SET name = ?, password_hash = ? WHERE id = ?",
            (name, generate_password_hash(new_password), user["id"]),
        )
    else:
        db.execute("UPDATE users SET name = ? WHERE id = ?", (name, user["id"]))

    db.commit()
    flash("Profil akun berhasil diperbarui.", "success")
    return redirect(url_for("dashboard"))


@app.route("/subscribe", methods=["POST"])
@login_required
def subscribe():
    verify_csrf()
    user = get_current_user()
    new_tier = normalize_kelas(request.form.get("tier"))

    db = get_db()
    plan = KELAS_INFO[new_tier]
    created = now_str()

    if new_tier == "reguler":
        db.execute("UPDATE users SET tier = 'reguler', expires_at = NULL WHERE id = ?", (user["id"],))
        db.commit()
        flash("Kelas layanan diubah ke REGULER.", "success")
    else:
        current_exp = parse_dt(user["expires_at"])
        base = (
            current_exp
            if (current_exp and current_exp > datetime.now() and normalize_kelas(user["tier"]) == new_tier)
            else datetime.now()
        )
        new_exp = (base + timedelta(days=plan["days"])).strftime("%Y-%m-%d %H:%M:%S")
        inv = f"KWT-{datetime.now().strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"

        db.execute("UPDATE users SET tier = ?, expires_at = ? WHERE id = ?", (new_tier, new_exp, user["id"]))
        db.execute(
            """INSERT INTO subscriptions (invoice_code, user_id, tier, amount, duration_days, status, created_at)
               VALUES (?, ?, ?, ?, ?, 'paid', ?)""",
            (inv, user["id"], new_tier, plan["tariff"], plan["days"], created),
        )
        db.commit()
        flash(f"Kelas layanan {new_tier.upper()} aktif hingga {format_date_id(new_exp)}.", "success")

    return redirect(url_for("dashboard"))


@app.route("/admin")
@admin_required
def admin():
    user = get_current_user()
    db = get_db()
    users = db.execute("SELECT * FROM users ORDER BY id ASC").fetchall()
    contents = db.execute("SELECT * FROM contents ORDER BY id DESC").fetchall()

    total_users = len(users)
    paid_users = sum(1 for u in users if normalize_kelas(u["tier"]) in ("vip", "vvip") and int(u["is_active"]) == 1)
    total_revenue = db.execute("SELECT COALESCE(SUM(amount), 0) FROM subscriptions WHERE status = 'paid'").fetchone()[0]

    return render_template_string(
        ADMIN_HTML,
        page_title="Panel Admin SIMRS",
        active_nav="admin",
        user=user,
        users=users,
        contents=contents,
        stats={
            "total_users": total_users,
            "paid_users": paid_users,
            "total_revenue": total_revenue,
        },
    )


@app.route("/admin/user", methods=["POST"])
@admin_required
def admin_update_user():
    verify_csrf()
    user_id = int(request.form.get("user_id") or 0)
    tier = normalize_kelas(request.form.get("tier"))
    add_days = max(0, min(365, int(request.form.get("add_days") or 0)))
    is_active = 1 if request.form.get("is_active") == "1" else 0

    db = get_db()
    target = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if target:
        expires_at = target["expires_at"]
        if tier == "reguler":
            expires_at = None
        elif add_days > 0:
            exp_dt = parse_dt(expires_at)
            base = exp_dt if (exp_dt and exp_dt > datetime.now()) else datetime.now()
            expires_at = (base + timedelta(days=add_days)).strftime("%Y-%m-%d %H:%M:%S")
        elif not expires_at:
            expires_at = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")

        db.execute(
            "UPDATE users SET tier = ?, expires_at = ?, is_active = ? WHERE id = ?",
            (tier, expires_at, is_active, user_id),
        )
        db.commit()
        flash(f"Data pasien {target['name']} berhasil diperbarui.", "success")

    return redirect(url_for("admin"))


@app.route("/admin/content", methods=["POST"])
@admin_required
def admin_add_content():
    verify_csrf()
    title = (request.form.get("title") or "").strip()
    category = (request.form.get("category") or "Poli Umum").strip()
    min_tier = normalize_kelas(request.form.get("min_tier"))
    summary = (request.form.get("summary") or "").strip()
    body = (request.form.get("body") or "").strip()

    if title and summary and body:
        db = get_db()
        db.execute(
            """INSERT INTO contents (title, category, min_tier, summary, body, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (title, category, min_tier, summary, body, now_str()),
        )
        db.commit()
        flash("Panduan poli baru berhasil dipublikasikan.", "success")
    else:
        flash("Semua kolom panduan wajib diisi.", "warning")

    return redirect(url_for("admin"))


@app.route("/admin/content/delete", methods=["POST"])
@admin_required
def admin_delete_content():
    verify_csrf()
    content_id = int(request.form.get("content_id") or 0)
    if content_id > 0:
        db = get_db()
        db.execute("DELETE FROM contents WHERE id = ?", (content_id,))
        db.commit()
        flash("Panduan berhasil dihapus.", "success")
    return redirect(url_for("admin"))


# ---------------------------------------------------------------------------
# Static Site Builder (--build-static / --write-yml untuk GitHub Pages)
# ---------------------------------------------------------------------------

def build_static_site(write_yml: bool = False) -> None:
    if write_yml:
        yml_path = write_workflow_file()
        print("Workflow YAML berhasil ditulis ke:", yml_path)

    init_db()
    os.makedirs(DIST_DIR, exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    members = db.execute("SELECT name, email, tier, is_active, created_at FROM users ORDER BY id ASC").fetchall()
    contents = db.execute("SELECT id, title, category, min_tier, summary, body, created_at FROM contents ORDER BY id DESC").fetchall()
    records = db.execute("SELECT * FROM pasien_records ORDER BY id DESC").fetchall()
    db.close()

    def esc(v):
        return html.escape(str(v or ""), quote=True)

    def wrap_page(title, active, content, extra_js=""):
        nav = [
            ("./index.html", "home", "Beranda"),
            ("./materi.html", "materi", "Katalog Panduan"),
            ("./member.html", "member", "Daftar Pasien"),
        ]
        nav_html = "".join(
            f'<a href="{u}" class="nav-link {"active" if k == active else ""}">{lbl}</a>'
            for u, k, lbl in nav
        )
        return f"""<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{esc(title)} — P-Care SIMRS Editorial</title>
  <link href="https://fonts.googleapis.com/css2?family=Merriweather:wght@700;900&family=Source+Sans+3:wght@400;600;700&display=swap" rel="stylesheet" />
  <style>
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: "Source Sans 3", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f4f5f7; color: #1e293b; line-height: 1.65; }}
    h1, h2, h3 {{ font-family: "Merriweather", Georgia, serif; color: #0f172a; }}
    .nav {{ background: #fff; border-bottom: 1px solid #e2e8f0; position: sticky; top: 0; z-index: 40; }}
    .nav-in {{ max-width: 1180px; margin: 0 auto; padding: 13px 20px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }}
    .brand {{ font-family: "Merriweather", Georgia, serif; font-weight: 900; font-size: 1.15rem; text-decoration: none; color: #15803d; }}
    .nav-link {{ text-decoration: none; color: #334155; font-weight: 700; font-size: 0.85rem; padding: 6px 12px; border-radius: 4px; }}
    .nav-link.active, .nav-link:hover {{ background: #dcfce7; color: #166534; }}
    .wrap {{ max-width: 1180px; margin: 24px auto 56px; padding: 0 20px; }}
    .hero {{ background: #fff; border: 1px solid #e2e8f0; border-left: 4px solid #15803d; border-radius: 4px; padding: 26px; margin-bottom: 22px; }}
    .grid-3 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(275px, 1fr)); gap: 16px; }}
    .card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 4px; padding: 18px; display: flex; flex-direction: column; justify-content: space-between; }}
    .badge {{ display: inline-block; padding: 2px 8px; border-radius: 3px; font-size: 0.72rem; font-weight: 700; background: #e2e8f0; color: #334155; }}
    .badge-vip {{ background: #fef3c7; color: #92400e; }}
    .badge-vvip {{ background: #f3e8ff; color: #6b21a8; }}
    .btn {{ display: inline-flex; align-items: center; justify-content: center; padding: 8px 14px; border-radius: 4px; border: 1px solid #cbd5e1; background: #fff; color: #1e293b; font-weight: 600; font-size: 0.85rem; text-decoration: none; cursor: pointer; }}
    .btn-primary {{ background: #15803d; border-color: #15803d; color: #fff; }}
    .toolbar {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 4px; padding: 14px 18px; margin-bottom: 18px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }}
    .modal-bg {{ position: fixed; inset: 0; background: rgba(15,23,42,.55); display: none; align-items: center; justify-content: center; padding: 20px; z-index: 99; }}
    .modal-bg.open {{ display: flex; }}
    .modal-box {{ background: #fff; max-width: 640px; width: 100%; border-radius: 4px; padding: 24px; max-height: 85vh; overflow-y: auto; }}
    .table-wrap {{ overflow-x: auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 4px; }}
    table {{ width: 100%; border-collapse: collapse; min-width: 600px; }}
    th, td {{ padding: 11px 14px; border-bottom: 1px solid #e2e8f0; text-align: left; font-size: 0.88rem; }}
    th {{ background: #f8fafc; }}
    input, select, textarea {{ width: 100%; padding: 8px 10px; border: 1px solid #cbd5e1; border-radius: 4px; font-family: inherit; }}
  </style>
</head>
<body>
  <header class="nav">
    <div class="nav-in">
      <a href="./index.html" class="brand">P-CARE SIMRS</a>
      <nav>{nav_html}</nav>
    </div>
  </header>
  <main class="wrap">{content}</main>
  {extra_js}
</body>
</html>"""

    db_records_json = json.dumps(
        [
            {
                "id": int(r["id"]),
                "no_rm": r["no_rm"],
                "entry_type": r["entry_type"],
                "nama_pasien": r["nama_pasien"],
                "kelas_layanan": r["kelas_layanan"],
                "poli_unit": r["poli_unit"],
                "keluhan_catatan": r["keluhan_catatan"],
                "status_layanan": r["status_layanan"],
                "created_at": r["created_at"],
                "source": "db",
            }
            for r in records
        ],
        ensure_ascii=False,
    )

    poli_options = "".join(f'<option value="{esc(p)}">{esc(p)}</option>' for p in POLI_LIST)

    home_html = f"""
    <section class="hero">
      <h1 style="margin:0 0 8px;">P-Care SIMRS Editorial</h1>
      <p style="margin:0 0 16px; color:#475569;">Data awal berasal dari tabel <code>pasien_records</code> di SQLite; input kunjungan/rawat inap baru tersimpan di browser dan dapat diekspor ke JSON.</p>
      <div style="display:flex; gap:10px; flex-wrap:wrap;">
        <a href="#form-pasien" class="btn btn-primary">+ Form Input Pasien</a>
        <a href="./materi.html" class="btn">Katalog Panduan</a>
      </div>
    </section>

    <section id="form-pasien" class="card" style="margin-bottom:22px;">
      <h2 style="margin:0 0 12px;">Form Input Data Pasien &amp; Kunjungan</h2>
      <form id="simrsForm" onsubmit="tambahPasien(event)" style="display:grid; gap:12px;">
        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(175px, 1fr)); gap:10px;">
          <select id="pJenis">
            <option value="kunjungan">Kunjungan Rawat Jalan</option>
            <option value="rawat_inap">Rawat Inap</option>
            <option value="resep_tindakan">Resep &amp; Tindakan</option>
          </select>
          <input type="text" id="pNama" placeholder="Nama lengkap pasien..." required />
          <select id="pPoli">{poli_options}</select>
          <select id="pKelas">
            <option value="reguler">Reguler</option>
            <option value="vip">VIP</option>
            <option value="vvip">VVIP</option>
          </select>
        </div>
        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:10px;">
          <input type="text" id="pRm" placeholder="No. RM (mis. RM-2026-0099)" />
          <select id="pStatus">
            <option value="Menunggu">Menunggu</option>
            <option value="Diperiksa">Diperiksa</option>
            <option value="Dirawat">Dirawat</option>
            <option value="Selesai">Selesai</option>
          </select>
        </div>
        <textarea id="pKeluhan" rows="3" placeholder="Keluhan / diagnosis awal / catatan medis..." required></textarea>
        <div style="display:flex; gap:10px; flex-wrap:wrap;">
          <button type="submit" class="btn btn-primary">Simpan Data Pasien</button>
          <button type="button" class="btn" onclick="exportPasienJson()">Download JSON</button>
          <button type="button" class="btn" onclick="resetPasienLocal()">Reset Input Lokal</button>
        </div>
      </form>
    </section>

    <section>
      <h2 style="margin:0 0 12px;">Daftar Data Pasien &amp; Layanan</h2>
      <div id="pasienList" class="grid-3"></div>
    </section>
    """

    home_js = f"""
    <script>
      const DB_RECORDS = {db_records_json};
      const LOCAL_KEY = "simrs_pasien_local_v1";

      function getLocalRecs() {{
        try {{ return JSON.parse(localStorage.getItem(LOCAL_KEY) || "[]"); }} catch (e) {{ return []; }}
      }}
      function setLocalRecs(rows) {{
        localStorage.setItem(LOCAL_KEY, JSON.stringify(rows));
      }}
      function allRecs() {{
        return [...getLocalRecs(), ...DB_RECORDS];
      }}
      function escJs(s) {{
        return String(s || "").replace(/[&<>"']/g, c => ({{
          "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
        }}[c]));
      }}
      function renderPasien() {{
        const rows = allRecs();
        const wrap = document.getElementById("pasienList");
        if (!rows.length) {{
          wrap.innerHTML = '<div class="card"><p style="margin:0;color:#64748b;">Belum ada data pasien pada tabel <code>pasien_records</code>.</p></div>';
          return;
        }}
        wrap.innerHTML = rows.map((r, idx) => {{
          const isLocal = r.source === "local";
          return `
            <div class="card">
              <div>
                <span class="badge">${{escJs((r.entry_type || "kunjungan").replace("_", " ").toUpperCase())}}</span>
                <span class="badge badge-${{escJs(r.kelas_layanan || "reguler")}}" style="margin-left:4px;">${{escJs((r.kelas_layanan || "reguler").toUpperCase())}}</span>
                <div style="font-size:.78rem;color:#64748b;margin-top:6px;">${{escJs(r.no_rm || "-")}} &bull; ${{escJs(r.poli_unit || "Poli Umum")}}</div>
                <h3 style="margin:4px 0 6px;">${{escJs(r.nama_pasien)}}</h3>
                <p style="margin:0 0 8px;color:#334155;font-size:.88rem;">${{escJs(r.keluhan_catatan)}}</p>
                <span class="badge">${{escJs(r.status_layanan || "Menunggu")}}</span>
              </div>
              <div style="margin-top:12px;">
                ${{isLocal ? `<button type="button" class="btn" onclick="hapusLocal(${{idx}})">Hapus Lokal</button>` : '<small style="color:#64748b;">Dari database SQLite</small>'}}
              </div>
            </div>
          `;
        }}).join("");
      }}
      function tambahPasien(e) {{
        e.preventDefault();
        const rows = getLocalRecs();
        const rawRm = document.getElementById("pRm").value.trim();
        rows.unshift({{
          no_rm: rawRm || ("RM-LOCAL-" + String(rows.length + 1).padStart(3, "0")),
          entry_type: document.getElementById("pJenis").value,
          nama_pasien: document.getElementById("pNama").value.trim(),
          poli_unit: document.getElementById("pPoli").value,
          kelas_layanan: document.getElementById("pKelas").value,
          status_layanan: document.getElementById("pStatus").value,
          keluhan_catatan: document.getElementById("pKeluhan").value.trim(),
          created_at: new Date().toISOString(),
          source: "local"
        }});
        setLocalRecs(rows);
        e.target.reset();
        renderPasien();
      }}
      function hapusLocal(combinedIdx) {{
        const localRows = getLocalRecs();
        if (combinedIdx < localRows.length) {{
          localRows.splice(combinedIdx, 1);
          setLocalRecs(localRows);
          renderPasien();
        }}
      }}
      function resetPasienLocal() {{
        localStorage.removeItem(LOCAL_KEY);
        renderPasien();
      }}
      function exportPasienJson() {{
        const blob = new Blob([JSON.stringify(allRecs(), null, 2)], {{ type: "application/json" }});
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "simrs-pasien-records.json";
        a.click();
        URL.revokeObjectURL(url);
      }}
      renderPasien();
    </script>
    """
    with open(os.path.join(DIST_DIR, "index.html"), "w", encoding="utf-8") as f:
        f.write(wrap_page("Beranda", "home", home_html, home_js))

    cards, items = [], []
    for r in contents:
        t = normalize_kelas(r["min_tier"])
        rk = KELAS_RANK.get(t, 1)
        cards.append(f"""
        <div class="card m-card" data-rank="{rk}" data-tier="{esc(t)}" data-q="{esc((r['title'] + ' ' + r['category'] + ' ' + r['summary']).lower())}">
          <div>
            <span class="badge badge-{esc(t)}">{esc(t.upper())}</span>
            <span style="font-size:.8rem; color:#64748b; margin-left:6px;">{esc(r['category'])}</span>
            <h3 style="margin:8px 0 6px;">{esc(r['title'])}</h3>
            <p style="margin:0; color:#475569; font-size:.89rem;">{esc(r['summary'])}</p>
          </div>
          <div style="margin-top:14px;"><button type="button" class="btn btn-primary" onclick="buka({int(r['id'])})">Buka Panduan</button></div>
        </div>
        """)
        items.append({"id": int(r["id"]), "title": r["title"], "min_tier": t, "rank": rk, "body": r["body"]})

    materi_html = f"""
    <div class="toolbar">
      <h2 style="margin:0;">Katalog Panduan Poli</h2>
      <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
        <label style="font-size:.86rem; font-weight:600;">Simulasi Kelas:
          <select id="tierSel" onchange="setTier()" style="width:auto; display:inline-block;">
            <option value="reguler">Reguler</option>
            <option value="vip">VIP</option>
            <option value="vvip">VVIP</option>
          </select>
        </label>
        <input type="text" id="qIn" oninput="filterQ()" placeholder="Cari panduan..." style="width:200px;" />
      </div>
    </div>
    <div class="grid-3">{"".join(cards)}</div>
    <div class="modal-bg" id="mBg" onclick="tutup()">
      <div class="modal-box" onclick="event.stopPropagation()">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
          <span id="mTier" class="badge">KELAS</span>
          <button type="button" class="btn" onclick="tutup()">Tutup</button>
        </div>
        <h2 id="mTitle" style="margin:0 0 12px;"></h2>
        <div id="mBody"></div>
      </div>
    </div>
    """
    materi_js = f"""
    <script>
      const DATA = {json.dumps(items, ensure_ascii=False)};
      const RANK = {{ reguler: 1, vip: 2, vvip: 3 }};
      function getTier() {{ const v = localStorage.getItem("simrs_kelas"); return RANK[v] ? v : "reguler"; }}
      function setTier() {{ localStorage.setItem("simrs_kelas", document.getElementById("tierSel").value); sync(); }}
      function sync() {{
        const r = RANK[getTier()] || 1;
        document.querySelectorAll(".m-card").forEach(el => {{
          const req = parseInt(el.dataset.rank || "1", 10);
          const btn = el.querySelector("button");
          btn.disabled = r < req;
          btn.className = r >= req ? "btn btn-primary" : "btn";
          btn.textContent = r >= req ? "Buka Panduan" : "Kelas " + (el.dataset.tier || "reguler").toUpperCase();
        }});
      }}
      function filterQ() {{
        const q = (document.getElementById("qIn").value || "").trim().toLowerCase();
        document.querySelectorAll(".m-card").forEach(el => {{
          el.style.display = (!q || (el.dataset.q || "").includes(q)) ? "flex" : "none";
        }});
      }}
      function buka(id) {{
        const it = DATA.find(x => x.id === id);
        if (!it || (RANK[getTier()] || 1) < it.rank) return;
        document.getElementById("mTier").textContent = it.min_tier.toUpperCase();
        document.getElementById("mTitle").textContent = it.title;
        document.getElementById("mBody").innerHTML = it.body;
        document.getElementById("mBg").classList.add("open");
      }}
      function tutup() {{ document.getElementById("mBg").classList.remove("open"); }}
      document.getElementById("tierSel").value = getTier();
      sync();
    </script>
    """
    with open(os.path.join(DIST_DIR, "materi.html"), "w", encoding="utf-8") as f:
        f.write(wrap_page("Katalog Panduan", "materi", materi_html, materi_js))

    rows = "".join(
        f"<tr><td><strong>{esc(m['name'])}</strong></td><td>{esc(m['email'])}</td>"
        f"<td><span class='badge badge-{esc(normalize_kelas(m['tier']))}'>{esc(normalize_kelas(m['tier']).upper())}</span></td>"
        f"<td>{'Aktif' if int(m['is_active']) == 1 else 'Nonaktif'}</td><td>{esc(str(m['created_at'])[:10])}</td></tr>"
        for m in members
    )
    member_html = f"""
    <h2 style="margin:0 0 14px;">Daftar Pasien Terdaftar</h2>
    <div class="table-wrap">
      <table>
        <thead><tr><th>Nama Pasien</th><th>Email</th><th>Kelas Layanan</th><th>Status</th><th>Terdaftar</th></tr></thead>
        <tbody>{rows}</tbody>
      </table>
    </div>
    """
    with open(os.path.join(DIST_DIR, "member.html"), "w", encoding="utf-8") as f:
        f.write(wrap_page("Daftar Pasien", "member", member_html))

    print("P-Care SIMRS static site berhasil dibuat di:", DIST_DIR)


if __name__ == "__main__":
    args = set(sys.argv[1:])
    if "--write-yml" in args:
        path_written = write_workflow_file()
        print("File workflow ditulis:", path_written)
    if "--build-static" in args:
        build_static_site(write_yml="--write-yml" in args)
    elif "--write-yml" not in args:
        init_db()
        port = int(os.environ.get("PORT", 5000))
        debug_mode = os.environ.get("FLASK_DEBUG", "0") == "1"
        app.run(debug=debug_mode, host="127.0.0.1", port=port)
