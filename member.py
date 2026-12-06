import os
import secrets
import sqlite3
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
# Templates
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
      -webkit-font-smoothing: antialiased;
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
    .nav-links {
      display: flex;
      align-items: center;
      gap: 6px;
      flex-wrap: wrap;
    }
    .nav-link {
      text-decoration: none;
      color: var(--text-muted);
      font-weight: 600;
      font-size: 0.9rem;
      padding: 7px 12px;
      border-radius: 8px;
      transition: background 0.15s, color 0.15s;
    }
    .nav-link:hover, .nav-link.active {
      background: var(--surface-alt);
      color: var(--text);
    }
    .container {
      max-width: 1140px;
      margin: 28px auto 64px;
      padding: 0 20px;
    }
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
      transition: all 0.15s ease;
    }
    .btn:hover { background: var(--surface-alt); }
    .btn-primary {
      background: var(--primary);
      color: #fff;
      border-color: var(--primary);
    }
    .btn-primary:hover { background: var(--primary-hover); }
    .btn-vip {
      background: var(--vip);
      color: #fff;
      border-color: var(--vip);
    }
    .btn-vip:hover { background: #5b21b6; }
    .btn-danger {
      background: var(--danger);
      color: #fff;
      border-color: var(--danger);
    }
    .btn-sm { padding: 6px 11px; font-size: 0.82rem; }
    .badge {
      display: inline-flex;
      align-items: center;
      padding: 3px 10px;
      border-radius: 999px;
      font-size: 0.74rem;
      font-weight: 700;
      letter-spacing: 0.03em;
      background: var(--surface-alt);
      color: #334155;
    }
    .badge-pro { background: var(--pro-soft); color: var(--pro); }
    .badge-vip { background: var(--vip-soft); color: var(--vip); }
    .badge-active { background: var(--primary-soft); color: var(--primary-hover); }
    .badge-inactive { background: var(--danger-soft); color: var(--danger); }

    .alert {
      padding: 12px 16px;
      border-radius: 10px;
      margin-bottom: 18px;
      font-size: 0.92rem;
      font-weight: 500;
      border: 1px solid transparent;
    }
    .alert-success, .alert-message {
      background: #ecfdf5;
      color: #065f46;
      border-color: #a7f3d0;
    }
    .alert-warning {
      background: #fffbeb;
      color: #92400e;
      border-color: #fde68a;
    }
    .alert-danger {
      background: #fef2f2;
      color: #991b1b;
      border-color: #fecaca;
    }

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

    .grid-3 {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(290px, 1fr));
      gap: 20px;
    }
    .grid-2 {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));
      gap: 20px;
    }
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
    .card-featured {
      border: 2px solid var(--primary);
      box-shadow: var(--shadow-md);
    }
    .price-tag {
      font-size: 1.75rem;
      font-weight: 800;
      margin: 12px 0 4px;
    }
    .price-tag small { font-size: 0.88rem; font-weight: 500; color: var(--text-muted); }
    .feature-list {
      list-style: none;
      padding: 0;
      margin: 16px 0 22px;
      font-size: 0.9rem;
      color: var(--text-muted);
    }
    .feature-list li {
      padding: 5px 0;
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .feature-list li::before {
      content: "✓";
      color: var(--primary);
      font-weight: 800;
    }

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
    .form-label {
      display: block;
      font-size: 0.86rem;
      font-weight: 600;
      margin-bottom: 5px;
      color: #334155;
    }
    .form-control {
      width: 100%;
      padding: 9px 12px;
      border: 1px solid #cbd5e1;
      border-radius: 8px;
      font-size: 0.92rem;
      font-family: inherit;
      background: #fff;
    }
    .form-control:focus {
      outline: none;
      border-color: var(--primary);
      box-shadow: 0 0 0 3px rgba(15, 118, 110, 0.12);
    }
    .table-wrap {
      overflow-x: auto;
      border: 1px solid var(--border);
      border-radius: 10px;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      background: var(--surface);
    }
    th, td {
      padding: 12px 14px;
      border-bottom: 1px solid var(--border);
      text-align: left;
      font-size: 0.88rem;
    }
    th {
      background: var(--surface-alt);
      font-weight: 700;
      color: #334155;
    }
    tr:last-child td { border-bottom: none; }
    .stat-card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 18px 20px;
      box-shadow: var(--shadow-sm);
    }
    .stat-label { font-size: 0.82rem; color: var(--text-muted); font-weight: 600; }
    .stat-val { font-size: 1.5rem; font-weight: 800; margin-top: 4px; }
    .footer {
      border-top: 1px solid var(--border);
      padding: 22px 20px;
      text-align: center;
      color: var(--text-muted);
      font-size: 0.85rem;
    }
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
      <p>Tingkatkan keterampilan dengan pustaka materi terkurasi, manajemen masa aktif otomatis, dan kontrol akses berbasis tier.</p>
      <div style="display:flex; gap:10px; flex-wrap:wrap;">
        <a href="#materi" class="btn" style="background:#fff; color:#0f172a; border-color:#fff;">Jelajahi Materi</a>
        {% if not user %}
          <a href="{{ url_for('auth_page', mode='register') }}" class="btn btn-primary">Mulai Sekarang</a>
        {% else %}
          <a href="{{ url_for('dashboard') }}" class="btn btn-primary">Buka Dashboard</a>
        {% endif %}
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

    <section id="materi">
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
          <strong>Akun Demo:</strong><br />
          Admin VIP: <code>admin@demo.id</code> &bull; Pro: <code>pro@demo.id</code> &bull; Free: <code>free@demo.id</code><br />
          Kata sandi semua akun demo: <code>123456</code>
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
      <div class="stat-card">
        <div class="stat-label">Paket Aktif</div>
        <div class="stat-val">{{ user['tier']|upper }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Sisa Masa Aktif</div>
        <div class="stat-val">{{ (days_left(user['expires_at']) ~ ' Hari') if user['expires_at'] else 'Selamanya' }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Materi Dapat Diakses</div>
        <div class="stat-val">{{ accessible_count }} / {{ total_contents }}</div>
      </div>
    </div>

    <div class="grid-2" style="margin-bottom:24px;">
      <div class="card">
        <div>
          <h3 style="margin-top:0;">Profil &amp; Keamanan Akun</h3>
          <form method="post" action="{{ url_for('update_profile') }}">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
            <div class="form-group">
              <label class="form-label">Nama Lengkap</label>
              <input type="text" name="name" value="{{ user['name'] }}" class="form-control" required />
            </div>
            <div class="form-group">
              <label class="form-label">Email (Tidak dapat diubah)</label>
              <input type="email" value="{{ user['email'] }}" class="form-control" disabled />
            </div>
            <div class="form-group">
              <label class="form-label">Kata Sandi Baru (Kosongkan jika tidak diganti)</label>
              <input type="password" name="new_password" class="form-control" placeholder="Minimal 6 karakter" />
            </div>
            <button type="submit" class="btn btn-primary">Simpan Perubahan</button>
          </form>
        </div>
      </div>

      <div class="card">
        <div>
          <h3 style="margin-top:0;">Kelola Paket Langganan</h3>
          <p style="color:var(--text-muted); font-size:0.9rem; margin-top:0;">
            Masa berlaku saat ini: <strong>{{ fmt_date(user['expires_at']) if user['expires_at'] else 'Tanpa batas waktu (Free)' }}</strong>.
            Memperpanjang paket yang sama akan menambah 30 hari dari tanggal berakhir Anda.
          </p>
          <form method="post" action="{{ url_for('subscribe') }}" style="display:flex; flex-direction:column; gap:10px; margin-top:16px;">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
            <button class="btn" type="submit" name="tier" value="free">Ubah ke Free (Rp 0)</button>
            <button class="btn btn-primary" type="submit" name="tier" value="pro">
              {{ 'Perpanjang Pro (+30 Hari)' if user['tier'] == 'pro' else 'Upgrade ke Pro' }} — Rp 99.000
            </button>
            <button class="btn btn-vip" type="submit" name="tier" value="vip">
              {{ 'Perpanjang VIP (+30 Hari)' if user['tier'] == 'vip' else 'Upgrade ke VIP' }} — Rp 249.000
            </button>
          </form>
        </div>
      </div>
    </div>

    <div class="card">
      <h3 style="margin-top:0;">Riwayat Transaksi Langganan</h3>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Invoice</th>
              <th>Tanggal</th>
              <th>Paket</th>
              <th>Durasi</th>
              <th>Nominal</th>
              <th>Status</th>
            </tr>
          </thead>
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
              <tr><td colspan="6" style="text-align:center; color:var(--text-muted);">Belum ada riwayat transaksi paket berbayar.</td></tr>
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
      <div class="stat-card">
        <div class="stat-label">Total Anggota</div>
        <div class="stat-val">{{ stats['total_users'] }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Member Berbayar (Pro / VIP)</div>
        <div class="stat-val">{{ stats['paid_users'] }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Total Pendapatan Tercatat</div>
        <div class="stat-val">{{ rupiah(stats['total_revenue']) }}</div>
      </div>
    </div>

    <div class="card" style="margin-bottom:24px;">
      <h3 style="margin-top:0;">Manajemen Anggota</h3>
      <div class="table-wrap">
        <table style="min-width:760px;">
          <thead>
            <tr>
              <th>Anggota</th>
              <th>Peran</th>
              <th>Tier</th>
              <th>Tambah Hari</th>
              <th>Kedaluwarsa</th>
              <th>Aktif</th>
              <th>Aksi</th>
            </tr>
          </thead>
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
          <div class="form-group">
            <label class="form-label">Judul Materi</label>
            <input type="text" name="title" class="form-control" placeholder="Judul materi..." required />
          </div>
          <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px;">
            <div class="form-group">
              <label class="form-label">Kategori</label>
              <input type="text" name="category" value="Panduan" class="form-control" required />
            </div>
            <div class="form-group">
              <label class="form-label">Minimal Tier</label>
              <select name="min_tier" class="form-control">
                <option value="free">Free</option>
                <option value="pro">Pro</option>
                <option value="vip">VIP</option>
              </select>
            </div>
          </div>
          <div class="form-group">
            <label class="form-label">Ringkasan Singkat</label>
            <input type="text" name="summary" class="form-control" placeholder="Deskripsi singkat materi..." required />
          </div>
          <div class="form-group">
            <label class="form-label">Isi Materi (Mendukung tag HTML dasar)</label>
            <textarea name="body" rows="5" class="form-control" placeholder="<p>Tulis isi materi di sini...</p>" required></textarea>
          </div>
          <button class="btn btn-primary" type="submit">Publikasikan Materi</button>
        </form>
      </div>

      <div class="card">
        <h3 style="margin-top:0;">Daftar Materi Terbit ({{ contents|length }})</h3>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Judul</th>
                <th>Tier</th>
                <th>Aksi</th>
              </tr>
            </thead>
            <tbody>
              {% for c in contents %}
                <tr>
                  <td>
                    <strong>{{ c['title'] }}</strong><br />
                    <small style="color:var(--text-muted);">{{ c['category'] }}</small>
                  </td>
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
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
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
        read_item=read_item,
        q=q,
        filter_tier=filter_tier,
        can_access=can_access_content,
    )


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
        tier = request.form.get("tier") or "free"
        if tier not in PLANS:
            tier = "free"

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
    new_tier = request.form.get("tier") or "free"
    if new_tier not in PLANS:
        new_tier = "free"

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
    tier = request.form.get("tier") or "free"
    if tier not in PLANS:
        tier = "free"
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
    min_tier = request.form.get("min_tier") or "free"
    if min_tier not in PLANS:
        min_tier = "free"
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


if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", 5000))
    debug_mode = os.environ.get("FLASK_DEBUG", "0") == "1"
    app.run(debug=debug_mode, host="127.0.0.1", port=port)
