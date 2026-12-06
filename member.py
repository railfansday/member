import os
import sqlite3
from datetime import datetime, timedelta
from functools import wraps
from flask import (
    Flask, g, redirect, render_template_string,
    request, session, url_for, flash
)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "ganti-dengan-kunci-rahasia-yang-kuat")
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "membership.db")

TIER_RANK = {"free": 1, "pro": 2, "vip": 3}
PLANS = {
    "free": {"name": "Free", "price": 0, "days": 0},
    "pro": {"name": "Pro", "price": 99000, "days": 30},
    "vip": {"name": "VIP", "price": 249000, "days": 30},
}


def get_db():
    if "db" not in g:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        g.db = conn
    return g.db


@app.teardown_appcontext
def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def parse_dt(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def format_rupiah(amount):
    return f"Rp {int(amount or 0):,}".replace(",", ".")


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.executescript("""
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
            user_id INTEGER NOT NULL,
            tier TEXT NOT NULL,
            amount INTEGER NOT NULL,
            duration_days INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'paid',
            created_at TEXT NOT NULL
        );
    """)

    user_count = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if user_count == 0:
        created = now_str()
        future = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
        db.executemany(
            """INSERT INTO users (name, email, password_hash, role, tier, expires_at, is_active, created_at)
               VALUES (?, ?, ?, ?, ?, ?, 1, ?)""",
            [
                ("Admin Utama", "admin@demo.id", generate_password_hash("123456"), "admin", "vip", future, created),
                ("Raka Pro", "pro@demo.id", generate_password_hash("123456"), "member", "pro", future, created),
                ("Sinta Free", "free@demo.id", generate_password_hash("123456"), "member", "free", None, created),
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
                "Memahami alur sesi login, penyimpanan data relasional ringan, dan pemisahan hak akses tier.",
                "<p>Dengan Flask dan SQLite, Anda bisa membangun sistem keanggotaan yang rapi tanpa konfigurasi database eksternal yang rumit.</p><p>Pastikan pengecekan hak akses selalu berjalan di route/endpoint server, bukan hanya menyembunyikan tombol di HTML.</p>",
                created,
            ),
            (
                "Checklist Onboarding & Aktivasi Member Baru",
                "Operasional",
                "free",
                "Langkah sistematis agar pengguna baru langsung memahami paket dan materi yang tersedia.",
                "<p>Setelah registrasi, arahkan pengguna ke dashboard atau katalog materi agar mereka dapat langsung merasakan pengalaman platform.</p>",
                created,
            ),
            (
                "Mengelola Masa Aktif Langganan & Downgrade Otomatis",
                "Langganan",
                "pro",
                "Cara menghitung perpanjangan hari paket dan menurunkan tier otomatis saat masa aktif habis.",
                "<p><strong>Materi Pro:</strong> Jika user memperpanjang paket yang sama dan masih aktif, tambahkan durasi dari tanggal <code>expires_at</code> saat ini agar sisa hari tidak hangus.</p>",
                created,
            ),
            (
                "Pencarian, Filter Tier & Audit Riwayat Transaksi",
                "Produk",
                "pro",
                "Menyusun katalog konten yang mudah difilter serta mencatat histori upgrade paket anggota.",
                "<p><strong>Materi Pro:</strong> Menyimpan setiap transaksi ke tabel <code>subscriptions</code> memudahkan pelacakan histori langganan dan audit status akun.</p>",
                created,
            ),
            (
                "Keamanan Sesi, Secret Key & Pengendalian Role Admin",
                "Keamanan",
                "vip",
                "Praktik dasar menjaga keamanan aplikasi web membership di lingkungan produksi.",
                "<p><strong>Materi VIP:</strong> Gunakan <code>SECRET_KEY</code> yang kuat melalui environment variable, hindari menyimpan kata sandi mentah, dan batasi halaman admin khusus <code>role == 'admin'</code>.</p>",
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


def can_access_content(user, min_tier):
    if not user or int(user["is_active"]) != 1:
        return False
    tier = user["tier"]
    exp = parse_dt(user["expires_at"])
    if tier != "free" and exp and exp < datetime.now():
        tier = "free"
    return TIER_RANK.get(tier, 0) >= TIER_RANK.get(min_tier, 99)


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not get_current_user():
            flash("Silakan masuk terlebih dahulu.")
            return redirect(url_for("auth_page", mode="login"))
        return f(*args, **kwargs)
    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        user = get_current_user()
        if not user or user["role"] != "admin":
            flash("Akses halaman ini khusus admin.")
            return redirect(url_for("index"))
        return f(*args, **kwargs)
    return decorated


BASE_STYLE = """
<style>
  body { font-family: "Segoe UI", Arial, sans-serif; background: #f1f5f9; color: #0f172a; margin: 0; line-height: 1.6; }
  .nav { background: #fff; border-bottom: 1px solid #e2e8f0; padding: 14px 24px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; position: sticky; top: 0; }
  .nav a { text-decoration: none; color: #334155; font-weight: 600; margin-right: 14px; }
  .wrap { max-width: 1120px; margin: 28px auto 60px; padding: 0 20px; }
  .hero { background: linear-gradient(135deg, #0f766e, #115e59); color: #fff; border-radius: 16px; padding: 34px; margin-bottom: 28px; }
  .grid-3 { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 18px; }
  .card { background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 22px; display: flex; flex-direction: column; justify-content: space-between; }
  .badge { display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 0.75rem; font-weight: 700; background: #e2e8f0; }
  .badge-pro { background: #fef3c7; color: #b45309; }
  .badge-vip { background: #ede9fe; color: #6d28d9; }
  .btn { display: inline-block; padding: 8px 14px; border-radius: 8px; border: 1px solid #cbd5e1; background: #fff; color: #0f172a; font-weight: 600; text-decoration: none; cursor: pointer; font-size: 0.9rem; }
  .btn-primary { background: #0f766e; color: #fff; border-color: #0f766e; }
  .flash { background: #ccfbf1; color: #115e59; padding: 12px 16px; border-radius: 10px; margin-bottom: 18px; font-weight: 600; }
  .reader { background: #fff; border: 2px solid #0f766e; border-radius: 14px; padding: 24px; margin-bottom: 24px; }
  .auth-card { max-width: 420px; margin: 20px auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 24px; }
  .auth-card input, .auth-card select { width: 100%; box-sizing: border-box; padding: 9px 12px; margin: 6px 0 14px; border: 1px solid #cbd5e1; border-radius: 8px; }
  table { width: 100%; border-collapse: collapse; background: #fff; border-radius: 12px; overflow: hidden; border: 1px solid #e2e8f0; }
  th, td { padding: 11px 13px; border-bottom: 1px solid #e2e8f0; text-align: left; font-size: 0.9rem; }
  th { background: #f8fafc; }
</style>
"""

NAV_HTML = """
<header class="nav">
  <div>
    <a href="{{ url_for('index') }}" style="color:#0f766e; font-size:1.1rem;">NusantaraMember (Python)</a>
    <a href="{{ url_for('index') }}#paket">Paket</a>
    <a href="{{ url_for('index') }}#materi">Materi</a>
    {% if user %}
      <a href="{{ url_for('dashboard') }}">Dashboard</a>
      {% if user['role'] == 'admin' %}
        <a href="{{ url_for('admin') }}">Panel Admin</a>
      {% endif %}
    {% endif %}
  </div>
  <div>
    {% if user %}
      <span style="margin-right:10px; font-size:0.9rem;"><strong>{{ user['name'] }}</strong> ({{ user['tier']|upper }})</span>
      <a class="btn" href="{{ url_for('logout') }}">Keluar</a>
    {% else %}
      <a class="btn" href="{{ url_for('auth_page', mode='login') }}">Masuk</a>
      <a class="btn btn-primary" href="{{ url_for('auth_page', mode='register') }}">Daftar</a>
    {% endif %}
  </div>
</header>
"""

HOME_HTML = """
<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>NusantaraMember — Web Membership Python & SQLite</title>
  """ + BASE_STYLE + """
</head>
<body>
  """ + NAV_HTML + """
  <main class="wrap">
    {% for msg in get_flashed_messages() %}
      <div class="flash">{{ msg }}</div>
    {% endfor %}

    {% if read_item %}
      <section class="reader">
        <div style="display:flex; justify-content:space-between; align-items:center;">
          <span class="badge badge-{{ read_item['min_tier'] }}">MATERI {{ read_item['min_tier']|upper }}</span>
          <a class="btn" href="{{ url_for('index') }}#materi">Tutup Bacaan</a>
        </div>
        <h2 style="margin:10px 0;">{{ read_item['title'] }}</h2>
        <div>{{ read_item['body']|safe }}</div>
      </section>
    {% endif %}

    <section class="hero">
      <h1 style="margin:0 0 10px;">Platform Keanggotaan Berbasis Python &amp; SQLite</h1>
      <p style="margin:0 0 18px; color:#ccfbf1;">Sesi aman di server, masa berlaku paket otomatis, riwayat langganan, serta manajemen materi dan member.</p>
      <a class="btn" style="background:#fff; color:#0f766e;" href="#materi">Jelajahi Materi</a>
    </section>

    <section id="paket" style="margin-bottom:36px;">
      <h2>Paket Membership</h2>
      <div class="grid-3">
        <div class="card">
          <div>
            <span class="badge">FREE</span>
            <h3 style="margin:10px 0 4px;">Rp 0 <small style="font-weight:400;">/ selamanya</small></h3>
            <p style="color:#475569; font-size:0.9rem;">Akses artikel dasar dan pendaftaran akun member.</p>
          </div>
          <a class="btn" href="{{ url_for('dashboard') if user else url_for('auth_page', mode='register', tier='free') }}">Mulai Free</a>
        </div>
        <div class="card" style="border-color:#0f766e;">
          <div>
            <span class="badge badge-pro">PRO</span>
            <h3 style="margin:10px 0 4px;">Rp 99.000 <small style="font-weight:400;">/ 30 hari</small></h3>
            <p style="color:#475569; font-size:0.9rem;">Buka seluruh materi Free &amp; Pro plus masa aktif 30 hari.</p>
          </div>
          <a class="btn btn-primary" href="{{ url_for('dashboard') if user else url_for('auth_page', mode='register', tier='pro') }}">Pilih Pro</a>
        </div>
        <div class="card">
          <div>
            <span class="badge badge-vip">VIP</span>
            <h3 style="margin:10px 0 4px;">Rp 249.000 <small style="font-weight:400;">/ 30 hari</small></h3>
            <p style="color:#475569; font-size:0.9rem;">Akses penuh semua materi termasuk panduan lanjutan &amp; keamanan.</p>
          </div>
          <a class="btn btn-primary" style="background:#7c3aed; border-color:#7c3aed;" href="{{ url_for('dashboard') if user else url_for('auth_page', mode='register', tier='vip') }}">Pilih VIP</a>
        </div>
      </div>
    </section>

    <section id="materi">
      <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-bottom:16px;">
        <h2 style="margin:0;">Katalog Materi</h2>
        <form method="get" action="{{ url_for('index') }}#materi" style="display:flex; gap:8px; flex-wrap:wrap;">
          <input type="text" name="q" value="{{ q }}" placeholder="Cari materi..." style="padding:7px 11px; border:1px solid #cbd5e1; border-radius:8px;" />
          <select name="tier" style="padding:7px 10px; border:1px solid #cbd5e1; border-radius:8px;">
            <option value="all" {% if filter_tier == 'all' %}selected{% endif %}>Semua Tier</option>
            <option value="free" {% if filter_tier == 'free' %}selected{% endif %}>Free</option>
            <option value="pro" {% if filter_tier == 'pro' %}selected{% endif %}>Pro</option>
            <option value="vip" {% if filter_tier == 'vip' %}selected{% endif %}>VIP</option>
          </select>
          <button class="btn btn-primary" type="submit">Filter</button>
        </form>
      </div>

      <div class="grid-3">
        {% for item in contents %}
          {% set unlocked = can_access(user, item['min_tier']) %}
          <div class="card">
            <div>
              <span class="badge badge-{{ item['min_tier'] }}">{{ item['min_tier']|upper }}</span>
              <span style="font-size:0.8rem; color:#64748b; margin-left:6px;">{{ item['category'] }}</span>
              <h3 style="margin:10px 0 6px;">{{ item['title'] }}</h3>
              <p style="color:#475569; font-size:0.9rem;">{{ item['summary'] }}</p>
            </div>
            <div style="margin-top:14px;">
              {% if unlocked %}
                <a class="btn btn-primary" href="{{ url_for('index', read=item['id'], q=q, tier=filter_tier) }}#materi">Baca Materi</a>
              {% else %}
                <a class="btn" href="{{ url_for('dashboard') if user else url_for('auth_page', mode='login') }}">Perlu {{ item['min_tier']|upper }}</a>
              {% endif %}
            </div>
          </div>
        {% endfor %}
      </div>
    </section>
  </main>
</body>
</html>
"""

AUTH_HTML = """
<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{{ 'Daftar' if mode == 'register' else 'Masuk' }} — NusantaraMember</title>
  """ + BASE_STYLE + """
</head>
<body>
  """ + NAV_HTML + """
  <main class="wrap">
    {% for msg in get_flashed_messages() %}
      <div class="flash">{{ msg }}</div>
    {% endfor %}
    <div class="auth-card">
      <div style="display:flex; gap:8px; margin-bottom:16px;">
        <a class="btn {{ 'btn-primary' if mode == 'login' else '' }}" style="flex:1; text-align:center;" href="{{ url_for('auth_page', mode='login') }}">Masuk</a>
        <a class="btn {{ 'btn-primary' if mode == 'register' else '' }}" style="flex:1; text-align:center;" href="{{ url_for('auth_page', mode='register') }}">Daftar</a>
      </div>
      <form method="post" action="{{ url_for('auth_submit') }}">
        <input type="hidden" name="mode" value="{{ mode }}" />
        {% if mode == 'register' %}
          <label>Nama Lengkap</label>
          <input type="text" name="name" required />
        {% endif %}
        <label>Email</label>
        <input type="email" name="email" required />
        <label>Kata Sandi</label>
        <input type="password" name="password" required />
        {% if mode == 'register' %}
          <label>Paket Awal</label>
          <select name="tier">
            <option value="free" {% if selected_tier == 'free' %}selected{% endif %}>Free — Rp 0</option>
            <option value="pro" {% if selected_tier == 'pro' %}selected{% endif %}>Pro — Rp 99.000 / 30 hari</option>
            <option value="vip" {% if selected_tier == 'vip' %}selected{% endif %}>VIP — Rp 249.000 / 30 hari</option>
          </select>
        {% endif %}
        <button class="btn btn-primary" style="width:100%;" type="submit">{{ 'Buat Akun' if mode == 'register' else 'Masuk' }}</button>
      </form>
      <p style="font-size:0.84rem; color:#475569; margin-top:14px;">
        Akun demo: <code>admin@demo.id</code>, <code>pro@demo.id</code>, atau <code>free@demo.id</code> (sandi: <code>123456</code>).
      </p>
    </div>
  </main>
</body>
</html>
"""

DASHBOARD_HTML = """
<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Dashboard Member — NusantaraMember</title>
  """ + BASE_STYLE + """
</head>
<body>
  """ + NAV_HTML + """
  <main class="wrap">
    {% for msg in get_flashed_messages() %}
      <div class="flash">{{ msg }}</div>
    {% endfor %}

    <div class="grid-3" style="margin-bottom:24px;">
      <div class="card">
        <div>
          <h3 style="margin-top:0;">Profil &amp; Status Paket</h3>
          <p><strong>Nama:</strong> {{ user['name'] }}</p>
          <p><strong>Email:</strong> {{ user['email'] }}</p>
          <p><strong>Paket Aktif:</strong> {{ user['tier']|upper }}</p>
          <p><strong>Berlaku Hingga:</strong> {{ user['expires_at'][:16] if user['expires_at'] else 'Selamanya (Free)' }}</p>
        </div>
      </div>

      <div class="card">
        <div>
          <h3 style="margin-top:0;">Aktifkan / Perpanjang Paket</h3>
          <form method="post" action="{{ url_for('subscribe') }}" style="display:flex; flex-direction:column; gap:10px;">
            <button class="btn" type="submit" name="tier" value="free">Paket Free (Rp 0)</button>
            <button class="btn btn-primary" type="submit" name="tier" value="pro">Paket Pro — Rp 99.000 (30 Hari)</button>
            <button class="btn btn-primary" style="background:#7c3aed; border-color:#7c3aed;" type="submit" name="tier" value="vip">Paket VIP — Rp 249.000 (30 Hari)</button>
          </form>
        </div>
      </div>
    </div>

    <div class="card">
      <h3 style="margin-top:0;">Riwayat Langganan</h3>
      <table>
        <thead>
          <tr>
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
                <td>{{ tx['created_at'] }}</td>
                <td>{{ tx['tier']|upper }}</td>
                <td>{{ tx['duration_days'] }} hari</td>
                <td>{{ rupiah(tx['amount']) }}</td>
                <td>{{ tx['status']|upper }}</td>
              </tr>
            {% endfor %}
          {% else %}
            <tr><td colspan="5">Belum ada transaksi paket berbayar.</td></tr>
          {% endif %}
        </tbody>
      </table>
    </div>
  </main>
</body>
</html>
"""

ADMIN_HTML = """
<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Panel Admin — NusantaraMember</title>
  """ + BASE_STYLE + """
</head>
<body>
  """ + NAV_HTML + """
  <main class="wrap">
    {% for msg in get_flashed_messages() %}
      <div class="flash">{{ msg }}</div>
    {% endfor %}

    <div class="card" style="margin-bottom:24px; overflow-x:auto;">
      <h2 style="margin-top:0;">Kelola Member</h2>
      <table style="min-width:720px;">
        <thead>
          <tr>
            <th>Nama &amp; Email</th>
            <th>Role</th>
            <th>Tier</th>
            <th>Tambah Hari</th>
            <th>Kedaluwarsa</th>
            <th>Aktif</th>
            <th>Simpan</th>
          </tr>
        </thead>
        <tbody>
          {% for u in users %}
            <tr>
              <form method="post" action="{{ url_for('admin_update_user') }}">
                <input type="hidden" name="user_id" value="{{ u['id'] }}" />
                <td><strong>{{ u['name'] }}</strong><br><small>{{ u['email'] }}</small></td>
                <td>{{ u['role'] }}</td>
                <td>
                  <select name="tier">
                    <option value="free" {% if u['tier'] == 'free' %}selected{% endif %}>Free</option>
                    <option value="pro" {% if u['tier'] == 'pro' %}selected{% endif %}>Pro</option>
                    <option value="vip" {% if u['tier'] == 'vip' %}selected{% endif %}>VIP</option>
                  </select>
                </td>
                <td><input type="number" name="add_days" value="0" min="0" max="365" style="width:72px;" /></td>
                <td>{{ u['expires_at'][:10] if u['expires_at'] else '-' }}</td>
                <td><input type="checkbox" name="is_active" value="1" {% if u['is_active'] == 1 %}checked{% endif %} /></td>
                <td><button class="btn btn-primary" type="submit">Simpan</button></td>
              </form>
            </tr>
          {% endfor %}
        </tbody>
      </table>
    </div>

    <div class="card">
      <h2 style="margin-top:0;">Tambah Materi Baru</h2>
      <form method="post" action="{{ url_for('admin_add_content') }}" style="display:grid; gap:12px;">
        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:12px;">
          <input type="text" name="title" placeholder="Judul materi" required style="padding:8px 10px; border:1px solid #cbd5e1; border-radius:7px;" />
          <input type="text" name="category" placeholder="Kategori (mis. Backend)" value="Panduan" style="padding:8px 10px; border:1px solid #cbd5e1; border-radius:7px;" />
          <select name="min_tier" style="padding:8px 10px; border:1px solid #cbd5e1; border-radius:7px;">
            <option value="free">Minimal Free</option>
            <option value="pro">Minimal Pro</option>
            <option value="vip">Minimal VIP</option>
          </select>
        </div>
        <input type="text" name="summary" placeholder="Ringkasan singkat materi" required style="padding:8px 10px; border:1px solid #cbd5e1; border-radius:7px;" />
        <textarea name="body" rows="4" placeholder="Isi materi (boleh pakai tag HTML seperti &lt;p&gt;)" required style="padding:8px 10px; border:1px solid #cbd5e1; border-radius:7px;"></textarea>
        <div><button class="btn btn-primary" type="submit">Publikasikan Materi</button></div>
      </form>
    </div>
  </main>
</body>
</html>
"""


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
            flash("Materi ini terkunci. Silakan masuk atau upgrade paket Anda.")

    return render_template_string(
        HOME_HTML,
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
    mode = request.args.get("mode") or "login"
    if mode not in ("login", "register"):
        mode = "login"
    selected_tier = request.args.get("tier") or "free"
    if selected_tier not in PLANS:
        selected_tier = "free"
    return render_template_string(AUTH_HTML, user=user, mode=mode, selected_tier=selected_tier)


@app.route("/auth", methods=["POST"])
def auth_submit():
    mode = request.form.get("mode") or "login"
    email = (request.form.get("email") or "").strip().lower()
    password = request.form.get("password") or ""
    db = get_db()

    if mode == "register":
        name = (request.form.get("name") or "").strip()
        tier = request.form.get("tier") or "free"
        if tier not in PLANS:
            tier = "free"

        if not name or "@" not in email or len(password) < 6:
            flash("Lengkapi nama, email valid, dan kata sandi minimal 6 karakter.")
            return redirect(url_for("auth_page", mode="register"))

        existing = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            flash("Email sudah terdaftar. Silakan masuk.")
            return redirect(url_for("auth_page", mode="login"))

        plan = PLANS[tier]
        created = now_str()
        expires_at = (datetime.now() + timedelta(days=plan["days"])).strftime("%Y-%m-%d %H:%M:%S") if plan["days"] > 0 else None

        cur = db.execute(
            """INSERT INTO users (name, email, password_hash, role, tier, expires_at, is_active, created_at)
               VALUES (?, ?, ?, 'member', ?, ?, 1, ?)""",
            (name, email, generate_password_hash(password), tier, expires_at, created),
        )
        user_id = cur.lastrowid

        if tier != "free":
            db.execute(
                """INSERT INTO subscriptions (user_id, tier, amount, duration_days, status, created_at)
                   VALUES (?, ?, ?, ?, 'paid', ?)""",
                (user_id, tier, plan["price"], plan["days"], created),
            )

        db.commit()
        session["user_id"] = user_id
        flash(f"Akun berhasil dibuat dengan paket {tier.upper()}.")
        return redirect(url_for("dashboard"))

    user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if not user or not check_password_hash(user["password_hash"], password):
        flash("Email atau kata sandi salah.")
        return redirect(url_for("auth_page", mode="login"))

    if int(user["is_active"]) != 1:
        flash("Akun Anda sedang dinonaktifkan.")
        return redirect(url_for("auth_page", mode="login"))

    session["user_id"] = user["id"]
    flash(f"Berhasil masuk sebagai {user['name']}.")
    return redirect(url_for("dashboard"))


@app.route("/logout")
def logout():
    session.clear()
    flash("Anda telah keluar.")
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
    return render_template_string(
        DASHBOARD_HTML,
        user=user,
        transactions=transactions,
        rupiah=format_rupiah,
    )


@app.route("/subscribe", methods=["POST"])
@login_required
def subscribe():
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
        flash("Paket diubah ke FREE.")
    else:
        current_exp = parse_dt(user["expires_at"])
        base = current_exp if (current_exp and current_exp > datetime.now() and user["tier"] == new_tier) else datetime.now()
        new_exp = (base + timedelta(days=plan["days"])).strftime("%Y-%m-%d %H:%M:%S")

        db.execute("UPDATE users SET tier = ?, expires_at = ? WHERE id = ?", (new_tier, new_exp, user["id"]))
        db.execute(
            """INSERT INTO subscriptions (user_id, tier, amount, duration_days, status, created_at)
               VALUES (?, ?, ?, ?, 'paid', ?)""",
            (user["id"], new_tier, plan["price"], plan["days"], created),
        )
        db.commit()
        flash(f"Langganan paket {new_tier.upper()} aktif hingga {new_exp[:16]}.")

    return redirect(url_for("dashboard"))


@app.route("/admin")
@admin_required
def admin():
    user = get_current_user()
    db = get_db()
    users = db.execute("SELECT * FROM users ORDER BY id ASC").fetchall()
    return render_template_string(ADMIN_HTML, user=user, users=users)


@app.route("/admin/user", methods=["POST"])
@admin_required
def admin_update_user():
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
        flash(f"Data member {target['name']} diperbarui.")

    return redirect(url_for("admin"))


@app.route("/admin/content", methods=["POST"])
@admin_required
def admin_add_content():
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
        flash("Materi baru berhasil dipublikasikan.")

    return redirect(url_for("admin"))


if __name__ == "__main__":
    init_db()
    app.run(debug=True, host="127.0.0.1", port=5000)