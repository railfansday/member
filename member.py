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

TIER_RANK = {"free": 1, "pro": 2, "vip": 3}
PLANS = {
    "free": {
        "name": "Free",
        "price": 0,
        "days": 0,
        "tagline": "Akses dasar untuk mulai belajar",
        "features": [
            "Akses seluruh materi kategori Free",
            "Profil & dashboard anggota",
            "Pembaruan katalog mingguan",
        ],
    },
    "pro": {
        "name": "Pro",
        "price": 99000,
        "days": 30,
        "tagline": "Untuk praktisi & pengembang aktif",
        "features": [
            "Semua fitur paket Free",
            "Akses penuh materi & studi kasus Pro",
            "Masa aktif 30 hari terhitung otomatis",
            "Riwayat transaksi & perpanjangan",
        ],
    },
    "vip": {
        "name": "VIP",
        "price": 249000,
        "days": 30,
        "tagline": "Akses penuh tanpa batas ke seluruh materi",
        "features": [
            "Semua fitur paket Free & Pro",
            "Akses eksklusif materi lanjutan VIP",
            "Prioritas pembaruan modul & template",
            "Status anggota VIP di seluruh platform",
        ],
    },
}


# ---------------------------------------------------------------------------
# Database Helpers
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


def normalize_tier(tier: str | None) -> str:
    t = (tier or "free").strip().lower()
    return t if t in TIER_RANK else "free"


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
            role TEXT NOT NULL DEFAULT 'member',
            tier TEXT NOT NULL DEFAULT 'free',
            expires_at TEXT DEFAULT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS contents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'Panduan',
            min_tier TEXT NOT NULL DEFAULT 'free',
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

        CREATE TABLE IF NOT EXISTS custom_inputs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            entry_type TEXT NOT NULL DEFAULT 'materi',
            title TEXT NOT NULL,
            tier TEXT NOT NULL DEFAULT 'free',
            meta_info TEXT NOT NULL DEFAULT '',
            detail TEXT NOT NULL DEFAULT '',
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
                ("Admin Utama", "admin@demo.id", generate_password_hash("123456"), "admin", "vip", future, created),
                ("Raka Pratama", "pro@demo.id", generate_password_hash("123456"), "member", "pro", future, created),
                ("Sinta Maharani", "free@demo.id", generate_password_hash("123456"), "member", "free", None, created),
            ],
        )

    content_count = db.execute("SELECT COUNT(*) FROM contents").fetchone()[0]
    if content_count == 0:
        created = now_str()
        samples = [
            (
                "Arsitektur Membership dengan Flask & SQLite",
                "Backend",
                "free",
                "Memahami alur sesi login, penyimpanan relasional ringan, dan pemisahan hak akses tier.",
                "<p>Dengan Flask dan SQLite, Anda dapat membangun sistem keanggotaan yang terstruktur tanpa konfigurasi server database eksternal yang rumit.</p><p>Pastikan setiap pengecekan hak akses berjalan langsung di server sebelum mengirimkan isi materi penuh.</p>",
                created,
            ),
            (
                "Checklist Onboarding & Aktivasi Member Baru",
                "Operasional",
                "free",
                "Langkah sistematis agar pengguna baru langsung memahami paket dan materi yang tersedia.",
                "<p>Setelah registrasi, arahkan pengguna ke dashboard pribadi atau katalog materi sehingga mereka segera mendapatkan nilai dari platform.</p>",
                created,
            ),
            (
                "Mengelola Masa Aktif Langganan & Downgrade Otomatis",
                "Langganan",
                "pro",
                "Cara menghitung perpanjangan hari paket dan menurunkan tier otomatis saat masa aktif berakhir.",
                "<p><strong>Materi Pro:</strong> Jika anggota memperpanjang paket yang sama saat masih aktif, tambahkan durasi baru dari tanggal <code>expires_at</code> berjalan agar sisa hari tetap terjaga.</p>",
                created,
            ),
            (
                "Pencarian, Filter Tier & Audit Riwayat Transaksi",
                "Produk",
                "pro",
                "Menyusun katalog konten yang mudah difilter serta mencatat kode invoice setiap upgrade paket.",
                "<p><strong>Materi Pro:</strong> Pencatatan nomor invoice pada tabel <code>subscriptions</code> memudahkan pelacakan transaksi maupun dukungan pelanggan.</p>",
                created,
            ),
            (
                "Keamanan Sesi, CSRF Protection & Pengendalian Role Admin",
                "Keamanan",
                "vip",
                "Praktik standar menjaga keamanan aplikasi web membership di lingkungan produksi.",
                "<p><strong>Materi VIP:</strong> Gunakan token CSRF pada setiap form <code>POST</code>, simpan sandi dengan hashing kuat, dan batasi rute manajemen hanya untuk akun dengan peran <code>admin</code>.</p>",
                created,
            ),
        ]
        db.executemany(
            """INSERT INTO contents (title, category, min_tier, summary, body, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            samples,
        )

    db.commit()
    db.close()


def add_custom_input(
    entry_type: str,
    title: str,
    tier: str = "free",
    meta_info: str = "",
    detail: str = "",
    sync_to_main: bool = True,
) -> tuple[bool, str]:
    etype = "member" if (entry_type or "").strip().lower() == "member" else "materi"
    title = (title or "").strip()
    tier = normalize_tier(tier)
    meta_info = (meta_info or "").strip()
    detail = (detail or "").strip()

    if not title:
        return False, "Judul / nama wajib diisi."

    init_db()
    created = now_str()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute(
            """INSERT INTO custom_inputs (entry_type, title, tier, meta_info, detail, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (etype, title, tier, meta_info, detail, created),
        )

        if sync_to_main:
            if etype == "materi":
                summary = meta_info or title
                body_html = detail if detail.strip().startswith("<") else f"<p>{html.escape(detail or summary)}</p>"
                category = meta_info if meta_info and len(meta_info) <= 40 else "Input Form"
                conn.execute(
                    """INSERT INTO contents (title, category, min_tier, summary, body, created_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (title, category, tier, summary, body_html, created),
                )
            elif etype == "member" and "@" in meta_info:
                email = meta_info.lower()
                existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
                if not existing:
                    conn.execute(
                        """INSERT INTO users (name, email, password_hash, role, tier, expires_at, is_active, created_at)
                           VALUES (?, ?, ?, 'member', ?, NULL, 1, ?)""",
                        (title, email, generate_password_hash("123456"), tier, created),
                    )

        conn.commit()
        return True, f"Data {etype} '{title}' berhasil disimpan ke database."
    finally:
        conn.close()


def delete_custom_input(input_id: int) -> bool:
    if input_id <= 0:
        return False
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute("DELETE FROM custom_inputs WHERE id = ?", (input_id,))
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
    if user["tier"] != "free" and exp and exp < datetime.now():
        db.execute("UPDATE users SET tier = 'free', expires_at = NULL WHERE id = ?", (user["id"],))
        db.commit()
        user = db.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()

    return user


def can_access_content(user, min_tier: str) -> bool:
    if not user or int(user["is_active"]) != 1:
        return False
    tier = user["tier"]
    exp = parse_dt(user["expires_at"])
    if tier != "free" and exp and exp < datetime.now():
        tier = "free"
    return TIER_RANK.get(tier, 0) >= TIER_RANK.get(min_tier, 99)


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
            flash("Akses ditolak. Halaman ini khusus administrator.", "danger")
            return redirect(url_for("index"))
        return fn(*args, **kwargs)
    return wrapper


@app.context_processor
def inject_globals():
    return {
        "csrf_token": get_csrf_token,
        "rupiah": format_rupiah,
        "fmt_date": format_date_id,
        "days_left": remaining_days,
        "plans": PLANS,
    }


# ---------------------------------------------------------------------------
# Templates (Flask Dynamic Mode)
# ---------------------------------------------------------------------------

BASE_HEAD = """
<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{{ page_title }} — NusantaraMember</title>
  <style>
    :root {
      --bg: #f8fafc;
      --surface: #ffffff;
      --surface-alt: #f1f5f9;
      --text: #0f172a;
      --text-muted: #475569;
      --border: #e2e8f0;
      --primary: #0f766e;
      --primary-hover: #115e59;
      --primary-soft: #ccfbf1;
      --vip: #6d28d9;
      --vip-soft: #ede9fe;
      --pro: #b45309;
      --pro-soft: #fef3c7;
      --danger: #dc2626;
      --danger-soft: #fee2e2;
      --shadow-sm: 0 1px 3px rgba(15, 23, 42, 0.06);
      --shadow-md: 0 10px 25px -5px rgba(15, 23, 42, 0.08);
      --radius: 12px;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.6;
    }
    a { color: inherit; }
    .navbar {
      background: rgba(255, 255, 255, 0.92);
      backdrop-filter: blur(8px);
      border-bottom: 1px solid var(--border);
      position: sticky;
      top: 0;
      z-index: 50;
    }
    .nav-inner {
      max-width: 1140px;
      margin: 0 auto;
      padding: 14px 20px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 12px;
    }
    .brand {
      display: inline-flex;
      align-items: center;
      gap: 10px;
      text-decoration: none;
      font-weight: 800;
      font-size: 1.12rem;
      color: var(--text);
    }
    .brand-mark {
      width: 30px;
      height: 30px;
      border-radius: 8px;
      background: linear-gradient(135deg, var(--primary), #14b8a6);
      color: #fff;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      font-weight: 800;
      font-size: 0.95rem;
    }
    .nav-links { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
    .nav-link {
      text-decoration: none;
      color: var(--text-muted);
      font-weight: 600;
      font-size: 0.9rem;
      padding: 7px 12px;
      border-radius: 8px;
    }
    .nav-link:hover, .nav-link.active { background: var(--surface-alt); color: var(--text); }
    .container { max-width: 1140px; margin: 28px auto 64px; padding: 0 20px; }
    .btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      padding: 9px 15px;
      border-radius: 9px;
      border: 1px solid #cbd5e1;
      background: var(--surface);
      color: var(--text);
      font-weight: 600;
      font-size: 0.88rem;
      text-decoration: none;
      cursor: pointer;
    }
    .btn:hover { background: var(--surface-alt); }
    .btn-primary { background: var(--primary); color: #fff; border-color: var(--primary); }
    .btn-primary:hover { background: var(--primary-hover); }
    .btn-vip { background: var(--vip); color: #fff; border-color: var(--vip); }
    .btn-danger { background: var(--danger); color: #fff; border-color: var(--danger); }
    .btn-sm { padding: 6px 11px; font-size: 0.82rem; }
    .badge {
      display: inline-flex;
      align-items: center;
      padding: 3px 10px;
      border-radius: 999px;
      font-size: 0.74rem;
      font-weight: 700;
      background: var(--surface-alt);
      color: #334155;
    }
    .badge-pro { background: var(--pro-soft); color: var(--pro); }
    .badge-vip { background: var(--vip-soft); color: var(--vip); }
    .badge-active { background: var(--primary-soft); color: var(--primary-hover); }
    .alert {
      padding: 12px 16px;
      border-radius: 10px;
      margin-bottom: 18px;
      font-size: 0.92rem;
      font-weight: 500;
      border: 1px solid transparent;
    }
    .alert-success, .alert-message { background: #ecfdf5; color: #065f46; border-color: #a7f3d0; }
    .alert-warning { background: #fffbeb; color: #92400e; border-color: #fde68a; }
    .alert-danger { background: #fef2f2; color: #991b1b; border-color: #fecaca; }
    .hero {
      background: linear-gradient(135deg, #0f172a 0%, #115e59 100%);
      color: #fff;
      border-radius: 18px;
      padding: 40px 36px;
      margin-bottom: 32px;
      box-shadow: var(--shadow-md);
    }
    .hero h1 { margin: 0 0 10px; font-size: 1.9rem; line-height: 1.25; }
    .hero p { margin: 0 0 22px; color: #cbd5e1; max-width: 640px; }
    .grid-3 { display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 20px; }
    .grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 20px; }
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 24px;
      box-shadow: var(--shadow-sm);
      display: flex;
      flex-direction: column;
      justify-content: space-between;
    }
    .card-featured { border: 2px solid var(--primary); box-shadow: var(--shadow-md); }
    .price-tag { font-size: 1.75rem; font-weight: 800; margin: 12px 0 4px; }
    .price-tag small { font-size: 0.88rem; font-weight: 500; color: var(--text-muted); }
    .feature-list { list-style: none; padding: 0; margin: 16px 0 22px; font-size: 0.9rem; color: var(--text-muted); }
    .feature-list li { padding: 5px 0; display: flex; align-items: center; gap: 8px; }
    .feature-list li::before { content: "✓"; color: var(--primary); font-weight: 800; }
    .reader-box {
      background: var(--surface);
      border: 1px solid #99f6e4;
      border-left: 5px solid var(--primary);
      border-radius: var(--radius);
      padding: 26px;
      margin-bottom: 28px;
      box-shadow: var(--shadow-md);
    }
    .form-group { margin-bottom: 14px; }
    .form-label { display: block; font-size: 0.86rem; font-weight: 600; margin-bottom: 5px; color: #334155; }
    .form-control {
      width: 100%;
      padding: 9px 12px;
      border: 1px solid #cbd5e1;
      border-radius: 8px;
      font-size: 0.92rem;
      font-family: inherit;
      background: #fff;
    }
    .table-wrap { overflow-x: auto; border: 1px solid var(--border); border-radius: 10px; }
    table { width: 100%; border-collapse: collapse; background: var(--surface); }
    th, td { padding: 12px 14px; border-bottom: 1px solid var(--border); text-align: left; font-size: 0.88rem; }
    th { background: var(--surface-alt); font-weight: 700; color: #334155; }
    .stat-card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 18px 20px; box-shadow: var(--shadow-sm); }
    .stat-label { font-size: 0.82rem; color: var(--text-muted); font-weight: 600; }
    .stat-val { font-size: 1.5rem; font-weight: 800; margin-top: 4px; }
    .footer { border-top: 1px solid var(--border); padding: 22px 20px; text-align: center; color: var(--text-muted); font-size: 0.85rem; }
  </style>
</head>
<body>
  <header class="navbar">
    <div class="nav-inner">
      <div style="display:flex; align-items:center; gap:18px; flex-wrap:wrap;">
        <a href="{{ url_for('index') }}" class="brand">
          <span class="brand-mark">N</span>
          <span>NusantaraMember</span>
        </a>
        <nav class="nav-links">
          <a href="{{ url_for('index') }}#paket" class="nav-link">Paket</a>
          <a href="{{ url_for('index') }}#materi" class="nav-link">Katalog Materi</a>
          <a href="{{ url_for('index') }}#form-data" class="nav-link">Input Data</a>
          {% if user %}
            <a href="{{ url_for('dashboard') }}" class="nav-link {{ 'active' if active_nav == 'dashboard' else '' }}">Dashboard</a>
            {% if user['role'] == 'admin' %}
              <a href="{{ url_for('admin') }}" class="nav-link {{ 'active' if active_nav == 'admin' else '' }}">Admin Panel</a>
            {% endif %}
          {% endif %}
        </nav>
      </div>
      <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap;">
        {% if user %}
          <span class="badge badge-{{ user['tier'] }}">{{ user['tier']|upper }}</span>
          <span style="font-size:0.88rem; font-weight:600;">{{ user['name'] }}</span>
          <a href="{{ url_for('logout') }}" class="btn btn-sm">Keluar</a>
        {% else %}
          <a href="{{ url_for('auth_page', mode='login') }}" class="btn btn-sm">Masuk</a>
          <a href="{{ url_for('auth_page', mode='register') }}" class="btn btn-primary btn-sm">Daftar Gratis</a>
        {% endif %}
      </div>
    </div>
  </header>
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
    NusantaraMember Platform &bull; Sistem Keanggotaan Berbasis Tier
  </footer>
</body>
</html>
"""

HOME_HTML = BASE_HEAD + """
    {% if read_item %}
      <section class="reader-box">
        <div style="display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap;">
          <div>
            <span class="badge badge-{{ read_item['min_tier'] }}">MATERI {{ read_item['min_tier']|upper }}</span>
            <span style="font-size:0.82rem; color:var(--text-muted); margin-left:8px;">{{ read_item['category'] }} &bull; {{ fmt_date(read_item['created_at']) }}</span>
          </div>
          <a href="{{ url_for('index', q=q, tier=filter_tier) }}#materi" class="btn btn-sm">Tutup Bacaan</a>
        </div>
        <h2 style="margin:12px 0 10px;">{{ read_item['title'] }}</h2>
        <div style="color:#1e293b;">{{ read_item['body']|safe }}</div>
      </section>
    {% endif %}

    <section class="hero">
      <span class="badge" style="background:rgba(255,255,255,0.15); color:#fff; margin-bottom:12px;">PLATFORM KEANGGOTAAN EKSKLUSIF</span>
      <h1>Akses Materi Terstruktur Sesuai Level Keanggotaan Anda</h1>
      <p>Tingkatkan keterampilan dengan pustaka materi terkurasi, manajemen masa aktif otomatis, dan input data langsung ke database SQLite.</p>
      <div style="display:flex; gap:10px; flex-wrap:wrap;">
        <a href="#materi" class="btn" style="background:#fff; color:#0f172a; border-color:#fff;">Jelajahi Materi</a>
        <a href="#form-data" class="btn btn-primary">Input Data DB</a>
      </div>
    </section>

    <section id="paket" style="margin-bottom:40px;">
      <div style="margin-bottom:18px;">
        <h2 style="margin:0 0 4px;">Pilihan Paket Membership</h2>
        <p style="margin:0; color:var(--text-muted); font-size:0.94rem;">Pilih paket yang sesuai dengan kebutuhan belajar dan akses materi Anda.</p>
      </div>
      <div class="grid-3">
        {% for key in ['free', 'pro', 'vip'] %}
          {% set p = plans[key] %}
          <div class="card {{ 'card-featured' if key == 'pro' else '' }}">
            <div>
              <div style="display:flex; justify-content:space-between; align-items:center;">
                <span class="badge badge-{{ key }}">{{ p['name']|upper }}</span>
                {% if key == 'pro' %}<span class="badge badge-active">POPULER</span>{% endif %}
              </div>
              <div class="price-tag">
                {{ rupiah(p['price']) }}
                <small>{{ '/ 30 hari' if p['days'] > 0 else '/ selamanya' }}</small>
              </div>
              <p style="margin:0; color:var(--text-muted); font-size:0.88rem;">{{ p['tagline'] }}</p>
              <ul class="feature-list">
                {% for feat in p['features'] %}
                  <li>{{ feat }}</li>
                {% endfor %}
              </ul>
            </div>
            {% if user %}
              <a href="{{ url_for('dashboard') }}" class="btn {{ 'btn-vip' if key == 'vip' else ('btn-primary' if key == 'pro' else '') }}">
                {{ 'Paket Aktif' if user['tier'] == key else 'Pilih ' + p['name'] }}
              </a>
            {% else %}
              <a href="{{ url_for('auth_page', mode='register', tier=key) }}" class="btn {{ 'btn-vip' if key == 'vip' else ('btn-primary' if key == 'pro' else '') }}">
                Daftar {{ p['name'] }}
              </a>
            {% endif %}
          </div>
        {% endfor %}
      </div>
    </section>

    <section id="materi" style="margin-bottom:40px;">
      <div style="display:flex; justify-content:space-between; align-items:flex-end; flex-wrap:wrap; gap:14px; margin-bottom:18px;">
        <div>
          <h2 style="margin:0 0 4px;">Katalog Materi</h2>
          <p style="margin:0; color:var(--text-muted); font-size:0.92rem;">Menampilkan {{ contents|length }} materi tersedia.</p>
        </div>
        <form method="get" action="{{ url_for('index') }}#materi" style="display:flex; gap:8px; flex-wrap:wrap;">
          <input type="text" name="q" value="{{ q }}" placeholder="Cari judul atau topik..." class="form-control" style="width:220px;" />
          <select name="tier" class="form-control" style="width:140px;">
            <option value="all" {% if filter_tier == 'all' %}selected{% endif %}>Semua Tier</option>
            <option value="free" {% if filter_tier == 'free' %}selected{% endif %}>Free</option>
            <option value="pro" {% if filter_tier == 'pro' %}selected{% endif %}>Pro</option>
            <option value="vip" {% if filter_tier == 'vip' %}selected{% endif %}>VIP</option>
          </select>
          <button class="btn btn-primary" type="submit">Cari</button>
          {% if q or filter_tier != 'all' %}
            <a href="{{ url_for('index') }}#materi" class="btn">Reset</a>
          {% endif %}
        </form>
      </div>

      {% if contents %}
        <div class="grid-3">
          {% for item in contents %}
            {% set unlocked = can_access(user, item['min_tier']) %}
            <div class="card">
              <div>
                <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
                  <span class="badge badge-{{ item['min_tier'] }}">{{ item['min_tier']|upper }}</span>
                  <span style="font-size:0.8rem; color:var(--text-muted);">{{ item['category'] }}</span>
                </div>
                <h3 style="margin:12px 0 8px; font-size:1.08rem;">{{ item['title'] }}</h3>
                <p style="margin:0; color:var(--text-muted); font-size:0.9rem;">{{ item['summary'] }}</p>
              </div>
              <div style="margin-top:18px; display:flex; justify-content:space-between; align-items:center; gap:8px;">
                {% if unlocked %}
                  <a class="btn btn-primary btn-sm" href="{{ url_for('index', read=item['id'], q=q, tier=filter_tier) }}#materi">Baca Materi</a>
                {% else %}
                  <a class="btn btn-sm" href="{{ url_for('dashboard') if user else url_for('auth_page', mode='login') }}">Terkunci &bull; Perlu {{ item['min_tier']|upper }}</a>
                {% endif %}
                <span style="font-size:0.78rem; color:var(--text-muted);">{{ fmt_date(item['created_at']).split(',')[0] }}</span>
              </div>
            </div>
          {% endfor %}
        </div>
      {% else %}
        <div class="card" style="text-align:center; padding:36px;">
          <p style="margin:0; color:var(--text-muted);">Tidak ada materi yang cocok dengan filter pencarian Anda.</p>
        </div>
      {% endif %}
    </section>

    <section id="form-data">
      <div class="grid-2">
        <div class="card">
          <div>
            <h2 style="margin:0 0 6px;">Form Input Data ke Database</h2>
            <p style="margin:0 0 16px; color:var(--text-muted); font-size:0.88rem;">
              Data tersimpan ke tabel <code>custom_inputs</code> di SQLite dan otomatis masuk ke katalog/member.
            </p>
            <form method="post" action="{{ url_for('submit_custom_input') }}">
              <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
              <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px;">
                <div class="form-group">
                  <label class="form-label">Tipe Data</label>
                  <select name="entry_type" class="form-control">
                    <option value="materi">Materi</option>
                    <option value="member">Member</option>
                  </select>
                </div>
                <div class="form-group">
                  <label class="form-label">Paket Tier</label>
                  <select name="tier" class="form-control">
                    <option value="free">Free</option>
                    <option value="pro">Pro</option>
                    <option value="vip">VIP</option>
                  </select>
                </div>
              </div>
              <div class="form-group">
                <label class="form-label">Judul Materi / Nama Member</label>
                <input type="text" name="title" class="form-control" placeholder="Contoh: Panduan API Python atau Budi Santoso" required />
              </div>
              <div class="form-group">
                <label class="form-label">Kategori / Email / Ringkasan</label>
                <input type="text" name="meta_info" class="form-control" placeholder="Contoh: Backend atau budi@email.com" required />
              </div>
              <div class="form-group">
                <label class="form-label">Isi Materi / Catatan Detail</label>
                <textarea name="detail" rows="3" class="form-control" placeholder="Tuliskan isi materi atau catatan..." required></textarea>
              </div>
              <button type="submit" class="btn btn-primary">Simpan ke Database</button>
            </form>
          </div>
        </div>

        <div class="card">
          <div>
            <h2 style="margin:0 0 6px;">Data Tersimpan ({{ custom_inputs|length }})</h2>
            <p style="margin:0 0 14px; color:var(--text-muted); font-size:0.88rem;">Riwayat entri terbaru dari tabel <code>custom_inputs</code>.</p>
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Tipe &amp; Judul</th>
                    <th>Tier</th>
                    <th>Info</th>
                    <th>Aksi</th>
                  </tr>
                </thead>
                <tbody>
                  {% if custom_inputs %}
                    {% for row in custom_inputs %}
                      <tr>
                        <td>
                          <span class="badge">{{ row['entry_type']|upper }}</span>
                          <strong>{{ row['title'] }}</strong><br />
                          <small style="color:var(--text-muted);">{{ row['detail'][:70] }}</small>
                        </td>
                        <td><span class="badge badge-{{ row['tier'] }}">{{ row['tier']|upper }}</span></td>
                        <td><small>{{ row['meta_info'] }}</small></td>
                        <td>
                          <form method="post" action="{{ url_for('delete_custom_input_route') }}" onsubmit="return confirm('Hapus data ini?');">
                            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
                            <input type="hidden" name="input_id" value="{{ row['id'] }}" />
                            <button type="submit" class="btn btn-danger btn-sm">Hapus</button>
                          </form>
                        </td>
                      </tr>
                    {% endfor %}
                  {% else %}
                    <tr><td colspan="4" style="text-align:center; color:var(--text-muted);">Belum ada data input di database.</td></tr>
                  {% endif %}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </div>
    </section>
""" + BASE_FOOT

AUTH_HTML = BASE_HEAD + """
    <div style="max-width:440px; margin:16px auto;">
      <div class="card">
        <div style="display:flex; gap:8px; margin-bottom:18px;">
          <a class="btn {{ 'btn-primary' if mode == 'login' else '' }}" style="flex:1;" href="{{ url_for('auth_page', mode='login') }}">Masuk</a>
          <a class="btn {{ 'btn-primary' if mode == 'register' else '' }}" style="flex:1;" href="{{ url_for('auth_page', mode='register') }}">Daftar Baru</a>
        </div>
        <form method="post" action="{{ url_for('auth_submit') }}">
          <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
          <input type="hidden" name="mode" value="{{ mode }}" />
          {% if mode == 'register' %}
            <div class="form-group">
              <label class="form-label">Nama Lengkap</label>
              <input type="text" name="name" class="form-control" placeholder="Nama Anda" required />
            </div>
          {% endif %}
          <div class="form-group">
            <label class="form-label">Alamat Email</label>
            <input type="email" name="email" class="form-control" placeholder="nama@email.com" required />
          </div>
          <div class="form-group">
            <label class="form-label">Kata Sandi</label>
            <input type="password" name="password" class="form-control" placeholder="Minimal 6 karakter" required />
          </div>
          {% if mode == 'register' %}
            <div class="form-group">
              <label class="form-label">Paket Awal</label>
              <select name="tier" class="form-control">
                <option value="free" {% if selected_tier == 'free' %}selected{% endif %}>Free — Rp 0 / selamanya</option>
                <option value="pro" {% if selected_tier == 'pro' %}selected{% endif %}>Pro — Rp 99.000 / 30 hari</option>
                <option value="vip" {% if selected_tier == 'vip' %}selected{% endif %}>VIP — Rp 249.000 / 30 hari</option>
              </select>
            </div>
          {% endif %}
          <button class="btn btn-primary" style="width:100%; margin-top:4px;" type="submit">
            {{ 'Buat Akun Sekarang' if mode == 'register' else 'Masuk ke Akun' }}
          </button>
        </form>
        <div style="margin-top:18px; padding-top:14px; border-top:1px solid var(--border); font-size:0.83rem; color:var(--text-muted);">
          <strong>Akun Demo:</strong> Admin VIP: <code>admin@demo.id</code> &bull; Pro: <code>pro@demo.id</code> &bull; Free: <code>free@demo.id</code> (sandi: <code>123456</code>)
        </div>
      </div>
    </div>
""" + BASE_FOOT

DASHBOARD_HTML = BASE_HEAD + """
    <div style="margin-bottom:20px;">
      <h1 style="margin:0 0 4px; font-size:1.55rem;">Dashboard Anggota</h1>
      <p style="margin:0; color:var(--text-muted); font-size:0.92rem;">Kelola langganan, perbarui profil, dan pantau riwayat transaksi Anda.</p>
    </div>
    <div class="grid-3" style="margin-bottom:24px;">
      <div class="stat-card"><div class="stat-label">Paket Aktif</div><div class="stat-val">{{ user['tier']|upper }}</div></div>
      <div class="stat-card"><div class="stat-label">Sisa Masa Aktif</div><div class="stat-val">{{ (days_left(user['expires_at']) ~ ' Hari') if user['expires_at'] else 'Selamanya' }}</div></div>
      <div class="stat-card"><div class="stat-label">Materi Dapat Diakses</div><div class="stat-val">{{ accessible_count }} / {{ total_contents }}</div></div>
    </div>
    <div class="grid-2" style="margin-bottom:24px;">
      <div class="card">
        <div>
          <h3 style="margin-top:0;">Profil &amp; Keamanan Akun</h3>
          <form method="post" action="{{ url_for('update_profile') }}">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
            <div class="form-group"><label class="form-label">Nama Lengkap</label><input type="text" name="name" value="{{ user['name'] }}" class="form-control" required /></div>
            <div class="form-group"><label class="form-label">Email</label><input type="email" value="{{ user['email'] }}" class="form-control" disabled /></div>
            <div class="form-group"><label class="form-label">Kata Sandi Baru</label><input type="password" name="new_password" class="form-control" placeholder="Kosongkan jika tidak diganti" /></div>
            <button type="submit" class="btn btn-primary">Simpan Perubahan</button>
          </form>
        </div>
      </div>
      <div class="card">
        <div>
          <h3 style="margin-top:0;">Kelola Paket Langganan</h3>
          <form method="post" action="{{ url_for('subscribe') }}" style="display:flex; flex-direction:column; gap:10px;">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
            <button class="btn" type="submit" name="tier" value="free">Ubah ke Free (Rp 0)</button>
            <button class="btn btn-primary" type="submit" name="tier" value="pro">{{ 'Perpanjang Pro (+30 Hari)' if user['tier'] == 'pro' else 'Upgrade ke Pro' }} — Rp 99.000</button>
            <button class="btn btn-vip" type="submit" name="tier" value="vip">{{ 'Perpanjang VIP (+30 Hari)' if user['tier'] == 'vip' else 'Upgrade ke VIP' }} — Rp 249.000</button>
          </form>
        </div>
      </div>
    </div>
    <div class="card">
      <h3 style="margin-top:0;">Riwayat Transaksi Langganan</h3>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Invoice</th><th>Tanggal</th><th>Paket</th><th>Durasi</th><th>Nominal</th><th>Status</th></tr></thead>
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
              <tr><td colspan="6" style="text-align:center; color:var(--text-muted);">Belum ada riwayat transaksi.</td></tr>
            {% endif %}
          </tbody>
        </table>
      </div>
    </div>
""" + BASE_FOOT

ADMIN_HTML = BASE_HEAD + """
    <div style="margin-bottom:20px;">
      <h1 style="margin:0 0 4px; font-size:1.55rem;">Panel Administrator</h1>
      <p style="margin:0; color:var(--text-muted); font-size:0.92rem;">Ringkasan performa platform, pengelolaan anggota, dan publikasi materi.</p>
    </div>
    <div class="grid-3" style="margin-bottom:24px;">
      <div class="stat-card"><div class="stat-label">Total Anggota</div><div class="stat-val">{{ stats['total_users'] }}</div></div>
      <div class="stat-card"><div class="stat-label">Member Berbayar</div><div class="stat-val">{{ stats['paid_users'] }}</div></div>
      <div class="stat-card"><div class="stat-label">Total Pendapatan</div><div class="stat-val">{{ rupiah(stats['total_revenue']) }}</div></div>
    </div>
    <div class="card" style="margin-bottom:24px;">
      <h3 style="margin-top:0;">Manajemen Anggota</h3>
      <div class="table-wrap">
        <table style="min-width:760px;">
          <thead><tr><th>Anggota</th><th>Peran</th><th>Tier</th><th>Tambah Hari</th><th>Kedaluwarsa</th><th>Aktif</th><th>Aksi</th></tr></thead>
          <tbody>
            {% for u in users %}
              <tr>
                <form method="post" action="{{ url_for('admin_update_user') }}">
                  <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
                  <input type="hidden" name="user_id" value="{{ u['id'] }}" />
                  <td><strong>{{ u['name'] }}</strong><br /><small style="color:var(--text-muted);">{{ u['email'] }}</small></td>
                  <td>{{ u['role'] }}</td>
                  <td>
                    <select name="tier" class="form-control" style="padding:5px 8px; width:95px;">
                      <option value="free" {% if u['tier'] == 'free' %}selected{% endif %}>Free</option>
                      <option value="pro" {% if u['tier'] == 'pro' %}selected{% endif %}>Pro</option>
                      <option value="vip" {% if u['tier'] == 'vip' %}selected{% endif %}>VIP</option>
                    </select>
                  </td>
                  <td><input type="number" name="add_days" value="0" min="0" max="365" class="form-control" style="padding:5px 8px; width:75px;" /></td>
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
      <div class="card">
        <h3 style="margin-top:0;">Publikasikan Materi Baru</h3>
        <form method="post" action="{{ url_for('admin_add_content') }}">
          <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
          <div class="form-group"><label class="form-label">Judul Materi</label><input type="text" name="title" class="form-control" required /></div>
          <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px;">
            <div class="form-group"><label class="form-label">Kategori</label><input type="text" name="category" value="Panduan" class="form-control" required /></div>
            <div class="form-group">
              <label class="form-label">Minimal Tier</label>
              <select name="min_tier" class="form-control">
                <option value="free">Free</option><option value="pro">Pro</option><option value="vip">VIP</option>
              </select>
            </div>
          </div>
          <div class="form-group"><label class="form-label">Ringkasan Singkat</label><input type="text" name="summary" class="form-control" required /></div>
          <div class="form-group"><label class="form-label">Isi Materi</label><textarea name="body" rows="4" class="form-control" required></textarea></div>
          <button class="btn btn-primary" type="submit">Publikasikan Materi</button>
        </form>
      </div>
      <div class="card">
        <h3 style="margin-top:0;">Daftar Materi Terbit ({{ contents|length }})</h3>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Judul</th><th>Tier</th><th>Aksi</th></tr></thead>
            <tbody>
              {% for c in contents %}
                <tr>
                  <td><strong>{{ c['title'] }}</strong><br /><small style="color:var(--text-muted);">{{ c['category'] }}</small></td>
                  <td><span class="badge badge-{{ c['min_tier'] }}">{{ c['min_tier']|upper }}</span></td>
                  <td>
                    <form method="post" action="{{ url_for('admin_delete_content') }}" onsubmit="return confirm('Hapus materi ini?');">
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
# Routes (Flask Dynamic Mode)
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    init_db()
    user = get_current_user()
    q = (request.args.get("q") or "").strip()
    filter_tier = request.args.get("tier") or "all"
    if filter_tier not in ("all", "free", "pro", "vip"):
        filter_tier = "all"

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
    custom_inputs = db.execute("SELECT * FROM custom_inputs ORDER BY id DESC LIMIT 20").fetchall()

    read_item = None
    read_id = request.args.get("read")
    if read_id and read_id.isdigit():
        candidate = db.execute("SELECT * FROM contents WHERE id = ?", (int(read_id),)).fetchone()
        if candidate and can_access_content(user, candidate["min_tier"]):
            read_item = candidate
        else:
            flash("Materi ini terkunci. Silakan masuk atau tingkatkan paket Anda.", "warning")

    return render_template_string(
        HOME_HTML,
        page_title="Beranda",
        active_nav="home",
        user=user,
        contents=contents,
        custom_inputs=custom_inputs,
        read_item=read_item,
        q=q,
        filter_tier=filter_tier,
        can_access=can_access_content,
    )


@app.route("/input-data", methods=["POST"])
def submit_custom_input():
    verify_csrf()
    entry_type = request.form.get("entry_type") or "materi"
    tier = request.form.get("tier") or "free"
    title = request.form.get("title") or ""
    meta_info = request.form.get("meta_info") or ""
    detail = request.form.get("detail") or ""

    ok, msg = add_custom_input(entry_type, title, tier=tier, meta_info=meta_info, detail=detail, sync_to_main=True)
    flash(msg, "success" if ok else "warning")
    return redirect(url_for("index") + "#form-data")


@app.route("/input-data/delete", methods=["POST"])
def delete_custom_input_route():
    verify_csrf()
    input_id = int(request.form.get("input_id") or 0)
    if delete_custom_input(input_id):
        flash("Data input berhasil dihapus dari database.", "success")
    return redirect(url_for("index") + "#form-data")


@app.route("/auth")
def auth_page():
    user = get_current_user()
    if user:
        return redirect(url_for("dashboard"))
    mode = request.args.get("mode") or "login"
    if mode not in ("login", "register"):
        mode = "login"
    selected_tier = request.args.get("tier") or "free"
    if selected_tier not in PLANS:
        selected_tier = "free"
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
        tier = normalize_tier(request.form.get("tier"))

        if len(name) < 2 or "@" not in email or len(password) < 6:
            flash("Lengkapi nama (min. 2 huruf), email valid, dan kata sandi minimal 6 karakter.", "warning")
            return redirect(url_for("auth_page", mode="register"))

        existing = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            flash("Email sudah terdaftar. Silakan masuk ke akun Anda.", "warning")
            return redirect(url_for("auth_page", mode="login"))

        plan = PLANS[tier]
        created = now_str()
        expires_at = (
            (datetime.now() + timedelta(days=plan["days"])).strftime("%Y-%m-%d %H:%M:%S")
            if plan["days"] > 0
            else None
        )

        cur = db.execute(
            """INSERT INTO users (name, email, password_hash, role, tier, expires_at, is_active, created_at)
               VALUES (?, ?, ?, 'member', ?, ?, 1, ?)""",
            (name, email, generate_password_hash(password), tier, expires_at, created),
        )
        user_id = cur.lastrowid

        if tier != "free":
            inv = f"INV-{datetime.now().strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
            db.execute(
                """INSERT INTO subscriptions (invoice_code, user_id, tier, amount, duration_days, status, created_at)
                   VALUES (?, ?, ?, ?, ?, 'paid', ?)""",
                (inv, user_id, tier, plan["price"], plan["days"], created),
            )

        db.commit()
        session["user_id"] = user_id
        flash(f"Selamat datang, {name}! Paket {tier.upper()} Anda sudah aktif.", "success")
        return redirect(url_for("dashboard"))

    user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if not user or not check_password_hash(user["password_hash"], password):
        flash("Email atau kata sandi tidak sesuai.", "danger")
        return redirect(url_for("auth_page", mode="login"))

    if int(user["is_active"]) != 1:
        flash("Akun Anda sedang dinonaktifkan. Hubungi administrator.", "danger")
        return redirect(url_for("auth_page", mode="login"))

    session["user_id"] = user["id"]
    flash(f"Berhasil masuk sebagai {user['name']}.", "success")
    return redirect(url_for("dashboard"))


@app.route("/logout")
def logout():
    session.clear()
    flash("Anda telah keluar dari sesi.", "success")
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
        page_title="Dashboard Anggota",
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
        flash("Nama minimal terdiri dari 2 karakter.", "warning")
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
    new_tier = normalize_tier(request.form.get("tier"))

    db = get_db()
    plan = PLANS[new_tier]
    created = now_str()

    if new_tier == "free":
        db.execute("UPDATE users SET tier = 'free', expires_at = NULL WHERE id = ?", (user["id"],))
        db.commit()
        flash("Paket keanggotaan diubah ke FREE.", "success")
    else:
        current_exp = parse_dt(user["expires_at"])
        base = (
            current_exp
            if (current_exp and current_exp > datetime.now() and user["tier"] == new_tier)
            else datetime.now()
        )
        new_exp = (base + timedelta(days=plan["days"])).strftime("%Y-%m-%d %H:%M:%S")
        inv = f"INV-{datetime.now().strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"

        db.execute("UPDATE users SET tier = ?, expires_at = ? WHERE id = ?", (new_tier, new_exp, user["id"]))
        db.execute(
            """INSERT INTO subscriptions (invoice_code, user_id, tier, amount, duration_days, status, created_at)
               VALUES (?, ?, ?, ?, ?, 'paid', ?)""",
            (inv, user["id"], new_tier, plan["price"], plan["days"], created),
        )
        db.commit()
        flash(f"Langganan paket {new_tier.upper()} aktif hingga {format_date_id(new_exp)}.", "success")

    return redirect(url_for("dashboard"))


@app.route("/admin")
@admin_required
def admin():
    user = get_current_user()
    db = get_db()
    users = db.execute("SELECT * FROM users ORDER BY id ASC").fetchall()
    contents = db.execute("SELECT * FROM contents ORDER BY id DESC").fetchall()

    total_users = len(users)
    paid_users = sum(1 for u in users if u["tier"] in ("pro", "vip") and int(u["is_active"]) == 1)
    total_revenue = db.execute("SELECT COALESCE(SUM(amount), 0) FROM subscriptions WHERE status = 'paid'").fetchone()[0]

    return render_template_string(
        ADMIN_HTML,
        page_title="Panel Admin",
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
    tier = normalize_tier(request.form.get("tier"))
    add_days = max(0, min(365, int(request.form.get("add_days") or 0)))
    is_active = 1 if request.form.get("is_active") == "1" else 0

    db = get_db()
    target = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if target:
        expires_at = target["expires_at"]
        if tier == "free":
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
        flash(f"Data anggota {target['name']} berhasil diperbarui.", "success")

    return redirect(url_for("admin"))


@app.route("/admin/content", methods=["POST"])
@admin_required
def admin_add_content():
    verify_csrf()
    title = (request.form.get("title") or "").strip()
    category = (request.form.get("category") or "Panduan").strip()
    min_tier = normalize_tier(request.form.get("min_tier"))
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
        flash("Materi baru berhasil dipublikasikan.", "success")
    else:
        flash("Semua kolom materi wajib diisi.", "warning")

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
        flash("Materi berhasil dihapus.", "success")
    return redirect(url_for("admin"))


# ---------------------------------------------------------------------------
# Static Site Builder (--build-static)
# ---------------------------------------------------------------------------

def build_static_site() -> None:
    init_db()
    os.makedirs(DIST_DIR, exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    members = db.execute("SELECT name, email, tier, is_active, created_at FROM users ORDER BY id ASC").fetchall()
    contents = db.execute("SELECT id, title, category, min_tier, summary, body, created_at FROM contents ORDER BY id DESC").fetchall()
    custom_inputs = db.execute("SELECT id, entry_type, title, tier, meta_info, detail, created_at FROM custom_inputs ORDER BY id DESC").fetchall()
    db.close()

    def esc(v):
        return html.escape(str(v or ""), quote=True)

    def wrap_page(title, active, content, extra_js=""):
        nav = [
            ("./index.html", "home", "Beranda"),
            ("./materi.html", "materi", "Katalog Materi"),
            ("./member.html", "member", "Daftar Member"),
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
  <title>{esc(title)} — NusantaraMember</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f8fafc; color: #0f172a; line-height: 1.6; }}
    .nav {{ background: #fff; border-bottom: 1px solid #e2e8f0; position: sticky; top: 0; z-index: 40; }}
    .nav-in {{ max-width: 1100px; margin: 0 auto; padding: 14px 20px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }}
    .brand {{ font-weight: 800; font-size: 1.1rem; text-decoration: none; color: #0f766e; }}
    .nav-link {{ text-decoration: none; color: #475569; font-weight: 600; font-size: 0.9rem; padding: 6px 12px; border-radius: 8px; }}
    .nav-link.active, .nav-link:hover {{ background: #f1f5f9; color: #0f172a; }}
    .wrap {{ max-width: 1100px; margin: 28px auto 60px; padding: 0 20px; }}
    .hero {{ background: linear-gradient(135deg, #0f172a, #115e59); color: #fff; border-radius: 16px; padding: 36px; margin-bottom: 28px; }}
    .grid-3 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(270px, 1fr)); gap: 18px; }}
    .grid-2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 18px; }}
    .card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 22px; display: flex; flex-direction: column; justify-content: space-between; }}
    .badge {{ display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 0.74rem; font-weight: 700; background: #f1f5f9; color: #334155; }}
    .badge-pro {{ background: #fef3c7; color: #b45309; }}
    .badge-vip {{ background: #ede9fe; color: #6d28d9; }}
    .btn {{ display: inline-flex; align-items: center; justify-content: center; padding: 8px 14px; border-radius: 8px; border: 1px solid #cbd5e1; background: #fff; color: #0f172a; font-weight: 600; font-size: 0.88rem; text-decoration: none; cursor: pointer; }}
    .btn-primary {{ background: #0f766e; color: #fff; border-color: #0f766e; }}
    .btn-vip {{ background: #6d28d9; color: #fff; border-color: #6d28d9; }}
    .toolbar {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 14px 18px; margin-bottom: 20px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }}
    .modal-bg {{ position: fixed; inset: 0; background: rgba(15,23,42,.55); display: none; align-items: center; justify-content: center; padding: 20px; z-index: 99; }}
    .modal-bg.open {{ display: flex; }}
    .modal-box {{ background: #fff; max-width: 640px; width: 100%; border-radius: 14px; padding: 24px; max-height: 85vh; overflow-y: auto; }}
    .table-wrap {{ overflow-x: auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; }}
    table {{ width: 100%; border-collapse: collapse; min-width: 560px; }}
    th, td {{ padding: 12px 14px; border-bottom: 1px solid #e2e8f0; text-align: left; font-size: 0.9rem; }}
    th {{ background: #f8fafc; }}
    input, select, textarea {{ width: 100%; padding: 8px 10px; border: 1px solid #cbd5e1; border-radius: 8px; font-family: inherit; }}
  </style>
</head>
<body>
  <header class="nav">
    <div class="nav-in">
      <a href="./index.html" class="brand">NusantaraMember</a>
      <nav>{nav_html}</nav>
    </div>
  </header>
  <main class="wrap">{content}</main>
  {extra_js}
</body>
</html>"""

    db_inputs_json = json.dumps(
        [
            {
                "id": int(r["id"]),
                "entry_type": r["entry_type"],
                "title": r["title"],
                "tier": r["tier"],
                "meta_info": r["meta_info"],
                "detail": r["detail"],
                "created_at": r["created_at"],
                "source": "db",
            }
            for r in custom_inputs
        ],
        ensure_ascii=False,
    )

    home_html = f"""
    <section class="hero">
      <h1 style="margin:0 0 10px;">Platform Membership &amp; Input Data</h1>
      <p style="margin:0 0 18px; color:#cbd5e1;">Data awal berasal dari tabel <code>custom_inputs</code> di SQLite, dan dapat ditambah/diunduh sebagai JSON di browser.</p>
      <div style="display:flex; gap:10px; flex-wrap:wrap;">
        <a href="./materi.html" class="btn" style="background:#fff; color:#0f172a;">Jelajahi Katalog</a>
        <a href="#form-input" class="btn btn-primary">Form Input Data</a>
      </div>
    </section>

    <section id="form-input" class="card" style="margin-bottom:24px;">
      <h2 style="margin:0 0 12px;">Form Input Data</h2>
      <form id="staticDataForm" onsubmit="tambahStaticData(event)" style="display:grid; gap:12px;">
        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(180px, 1fr)); gap:10px;">
          <select id="sTipe">
            <option value="materi">Materi</option>
            <option value="member">Member</option>
          </select>
          <input type="text" id="sJudul" placeholder="Judul materi / Nama member..." required />
          <select id="sTier">
            <option value="free">Free</option>
            <option value="pro">Pro</option>
            <option value="vip">VIP</option>
          </select>
        </div>
        <input type="text" id="sMeta" placeholder="Kategori / Email / Ringkasan..." required />
        <textarea id="sDetail" rows="3" placeholder="Isi materi atau catatan..." required></textarea>
        <div style="display:flex; gap:10px; flex-wrap:wrap;">
          <button type="submit" class="btn btn-primary">Tambah ke Daftar</button>
          <button type="button" class="btn" onclick="exportStaticJson()">Download JSON</button>
          <button type="button" class="btn" onclick="resetStaticLocal()">Reset Tambahan Lokal</button>
        </div>
      </form>
    </section>

    <section>
      <h2 style="margin:0 0 14px;">Daftar Data Tersimpan</h2>
      <div id="staticDataList" class="grid-3"></div>
    </section>
    """

    home_js = f"""
    <script>
      const DB_INPUTS = {db_inputs_json};
      const LOCAL_KEY = "rf_member_custom_inputs_v1";

      function getLocalRows() {{
        try {{ return JSON.parse(localStorage.getItem(LOCAL_KEY) || "[]"); }} catch (e) {{ return []; }}
      }}
      function setLocalRows(rows) {{
        localStorage.setItem(LOCAL_KEY, JSON.stringify(rows));
      }}
      function allRows() {{
        return [...getLocalRows(), ...DB_INPUTS];
      }}
      function escJs(s) {{
        return String(s || "").replace(/[&<>"']/g, c => ({{
          "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
        }}[c]));
      }}
      function renderStaticData() {{
        const rows = allRows();
        const wrap = document.getElementById("staticDataList");
        if (!rows.length) {{
          wrap.innerHTML = '<div class="card"><p style="margin:0;color:#475569;">Belum ada data pada tabel <code>custom_inputs</code>.</p></div>';
          return;
        }}
        wrap.innerHTML = rows.map((r, idx) => {{
          const isLocal = r.source === "local";
          return `
            <div class="card">
              <div>
                <span class="badge">${{escJs((r.entry_type || "materi").toUpperCase())}}</span>
                <span class="badge badge-${{escJs(r.tier || "free")}}" style="margin-left:4px;">${{escJs((r.tier || "free").toUpperCase())}}</span>
                <h3 style="margin:10px 0 6px;">${{escJs(r.title)}}</h3>
                <p style="margin:0 0 8px;color:#475569;font-size:.88rem;">${{escJs(r.meta_info)}}</p>
                <div style="font-size:.88rem;">${{escJs(r.detail)}}</div>
              </div>
              <div style="margin-top:14px;">
                ${{isLocal ? `<button type="button" class="btn" onclick="hapusLocal(${{idx}})">Hapus Lokal</button>` : '<small style="color:#64748b;">Dari database SQLite</small>'}}
              </div>
            </div>
          `;
        }}).join("");
      }}
      function tambahStaticData(e) {{
        e.preventDefault();
        const rows = getLocalRows();
        rows.unshift({{
          entry_type: document.getElementById("sTipe").value,
          title: document.getElementById("sJudul").value.trim(),
          tier: document.getElementById("sTier").value,
          meta_info: document.getElementById("sMeta").value.trim(),
          detail: document.getElementById("sDetail").value.trim(),
          created_at: new Date().toISOString(),
          source: "local"
        }});
        setLocalRows(rows);
        e.target.reset();
        renderStaticData();
      }}
      function hapusLocal(combinedIdx) {{
        const localRows = getLocalRows();
        if (combinedIdx < localRows.length) {{
          localRows.splice(combinedIdx, 1);
          setLocalRows(localRows);
          renderStaticData();
        }}
      }}
      function resetStaticLocal() {{
        localStorage.removeItem(LOCAL_KEY);
        renderStaticData();
      }}
      function exportStaticJson() {{
        const blob = new Blob([JSON.stringify(allRows(), null, 2)], {{ type: "application/json" }});
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "custom-inputs.json";
        a.click();
        URL.revokeObjectURL(url);
      }}
      renderStaticData();
    </script>
    """
    with open(os.path.join(DIST_DIR, "index.html"), "w", encoding="utf-8") as f:
        f.write(wrap_page("Beranda", "home", home_html, home_js))

    cards, items = [], []
    for r in contents:
        t = r["min_tier"]
        rk = TIER_RANK.get(t, 1)
        cards.append(f"""
        <div class="card m-card" data-rank="{rk}" data-tier="{esc(t)}" data-q="{esc((r['title'] + ' ' + r['category'] + ' ' + r['summary']).lower())}">
          <div>
            <span class="badge badge-{esc(t)}">{esc(t.upper())}</span>
            <span style="font-size:.8rem; color:#64748b; margin-left:6px;">{esc(r['category'])}</span>
            <h3 style="margin:10px 0 6px;">{esc(r['title'])}</h3>
            <p style="margin:0; color:#475569; font-size:.9rem;">{esc(r['summary'])}</p>
          </div>
          <div style="margin-top:16px;"><button type="button" class="btn btn-primary" onclick="buka({int(r['id'])})">Baca Materi</button></div>
        </div>
        """)
        items.append({"id": int(r["id"]), "title": r["title"], "min_tier": t, "rank": rk, "body": r["body"]})

    materi_html = f"""
    <div class="toolbar">
      <h2 style="margin:0;">Katalog Materi</h2>
      <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
        <label style="font-size:.88rem; font-weight:600;">Simulasi Paket:
          <select id="tierSel" onchange="setTier()" style="width:auto; display:inline-block;">
            <option value="free">Free</option>
            <option value="pro">Pro</option>
            <option value="vip">VIP</option>
          </select>
        </label>
        <input type="text" id="qIn" oninput="filterQ()" placeholder="Cari materi..." style="width:200px;" />
      </div>
    </div>
    <div class="grid-3">{"".join(cards)}</div>
    <div class="modal-bg" id="mBg" onclick="tutup()">
      <div class="modal-box" onclick="event.stopPropagation()">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
          <span id="mTier" class="badge">TIER</span>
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
      const RANK = {{ free: 1, pro: 2, vip: 3 }};
      function getTier() {{ const v = localStorage.getItem("rf_tier"); return RANK[v] ? v : "free"; }}
      function setTier() {{ localStorage.setItem("rf_tier", document.getElementById("tierSel").value); sync(); }}
      function sync() {{
        const r = RANK[getTier()] || 1;
        document.querySelectorAll(".m-card").forEach(el => {{
          const req = parseInt(el.dataset.rank || "1", 10);
          const btn = el.querySelector("button");
          btn.disabled = r < req;
          btn.className = r >= req ? "btn btn-primary" : "btn";
          btn.textContent = r >= req ? "Baca Materi" : "Perlu " + (el.dataset.tier || "free").toUpperCase();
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
        f.write(wrap_page("Katalog Materi", "materi", materi_html, materi_js))

    rows = "".join(
        f"<tr><td><strong>{esc(m['name'])}</strong></td><td>{esc(m['email'])}</td>"
        f"<td><span class='badge badge-{esc(m['tier'])}'>{esc(m['tier'].upper())}</span></td>"
        f"<td>{'Aktif' if int(m['is_active']) == 1 else 'Nonaktif'}</td><td>{esc(str(m['created_at'])[:10])}</td></tr>"
        for m in members
    )
    member_html = f"""
    <h2 style="margin:0 0 14px;">Daftar Member</h2>
    <div class="table-wrap">
      <table>
        <thead><tr><th>Nama</th><th>Email</th><th>Tier</th><th>Status</th><th>Bergabung</th></tr></thead>
        <tbody>{rows}</tbody>
      </table>
    </div>
    """
    with open(os.path.join(DIST_DIR, "member.html"), "w", encoding="utf-8") as f:
        f.write(wrap_page("Daftar Member", "member", member_html))

    print("Static site berhasil dibuat di:", DIST_DIR)


if __name__ == "__main__":
    if "--build-static" in sys.argv:
        build_static_site()
    else:
        init_db()
        port = int(os.environ.get("PORT", 5000))
        debug_mode = os.environ.get("FLASK_DEBUG", "0") == "1"
        app.run(debug=debug_mode, host="127.0.0.1", port=port)
