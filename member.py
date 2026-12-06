import html
import json
import os
import secrets
import sqlite3
import sys
from datetime import datetime, timedelta
from functools import wraps
from flask import (
    Flask, abort, flash, g, redirect, render_template_string,
    request, session, url_for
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
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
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
            invoice_code TEXT NOT NULL DEFAULT 'INV-DEMO',
            user_id INTEGER NOT NULL,
            tier TEXT NOT NULL,
            amount INTEGER NOT NULL,
            duration_days INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'paid',
            created_at TEXT NOT NULL
        );
    """)

    if db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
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

    if db.execute("SELECT COUNT(*) FROM contents").fetchone()[0] == 0:
        created = now_str()
        db.executemany(
            """INSERT INTO contents (title, category, min_tier, summary, body, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            [
                (
                    "Arsitektur Membership dengan Flask & SQLite",
                    "Backend",
                    "free",
                    "Memahami alur sesi login, database relasional ringan, dan pemisahan hak akses tier.",
                    "<p>Dengan Flask dan SQLite, sistem keanggotaan berjalan rapi tanpa server database terpisah.</p>",
                    created,
                ),
                (
                    "Mengelola Masa Aktif Langganan & Downgrade Otomatis",
                    "Langganan",
                    "pro",
                    "Cara menghitung perpanjangan hari paket dan menurunkan tier otomatis saat masa aktif habis.",
                    "<p><strong>Materi Pro:</strong> Perpanjangan paket yang sama saat masih aktif menambah durasi dari tanggal <code>expires_at</code>.</p>",
                    created,
                ),
                (
                    "Keamanan Sesi, CSRF Protection & Role Admin",
                    "Keamanan",
                    "vip",
                    "Praktik menjaga keamanan aplikasi web membership di produksi.",
                    "<p><strong>Materi VIP:</strong> Gunakan token CSRF pada form POST, hashing password kuat, dan pembatasan akses admin.</p>",
                    created,
                ),
            ],
        )

    db.commit()
    db.close()


# ---------------------------------------------------------------------------
# Generator Static HTML untuk GitHub Pages (--build-static)
# ---------------------------------------------------------------------------
def build_static_site():
    init_db()
    os.makedirs(DIST_DIR, exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    members = db.execute("SELECT name, email, tier, is_active, created_at FROM users ORDER BY id ASC").fetchall()
    contents = db.execute("SELECT id, title, category, min_tier, summary, body, created_at FROM contents ORDER BY id DESC").fetchall()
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

    # 1. index.html
    home_html = """
    <section class="hero">
      <h1 style="margin:0 0 10px;">Platform Membership &amp; Katalog Materi</h1>
      <p style="margin:0 0 18px; color:#cbd5e1;">Dibangun otomatis dari <code>member.py</code> dan dipublikasikan ke GitHub Pages.</p>
      <a href="./materi.html" class="btn" style="background:#fff; color:#0f172a;">Jelajahi Katalog</a>
    </section>
    <div class="grid-3">
      <div class="card">
        <div><span class="badge">FREE</span><h3>Rp 0</h3><p style="color:#475569; font-size:.9rem;">Akses materi dasar dan daftar member.</p></div>
        <a href="./materi.html" class="btn">Mulai Free</a>
      </div>
      <div class="card" style="border:2px solid #0f766e;">
        <div><span class="badge badge-pro">PRO</span><h3>Rp 99.000 / 30 hari</h3><p style="color:#475569; font-size:.9rem;">Akses materi Free &amp; Pro.</p></div>
        <a href="./materi.html" class="btn btn-primary">Pilih Pro</a>
      </div>
      <div class="card">
        <div><span class="badge badge-vip">VIP</span><h3>Rp 249.000 / 30 hari</h3><p style="color:#475569; font-size:.9rem;">Akses penuh seluruh materi VIP.</p></div>
        <a href="./materi.html" class="btn btn-vip">Pilih VIP</a>
      </div>
    </div>
    """
    with open(os.path.join(DIST_DIR, "index.html"), "w", encoding="utf-8") as f:
        f.write(wrap_page("Beranda", "home", home_html))

    # 2. materi.html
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
          <select id="tierSel" onchange="setTier()" style="padding:7px 10px; border:1px solid #cbd5e1; border-radius:8px;">
            <option value="free">Free</option>
            <option value="pro">Pro</option>
            <option value="vip">VIP</option>
          </select>
        </label>
        <input type="text" id="qIn" oninput="filterQ()" placeholder="Cari materi..." style="padding:7px 10px; border:1px solid #cbd5e1; border-radius:8px;" />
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

    # 3. member.html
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


# ---------------------------------------------------------------------------
# Routes Flask Dinamis (Server Lokal / Hosting Python)
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    db = get_db()
    contents = db.execute("SELECT * FROM contents ORDER BY id DESC").fetchall()
    return render_template_string(
        "<h1>NusantaraMember Server</h1><ul>{% for c in contents %}<li>[{{ c['min_tier']|upper }}] {{ c['title'] }}</li>{% endfor %}</ul>",
        contents=contents,
    )


if __name__ == "__main__":
    if "--build-static" in sys.argv:
        build_static_site()
    else:
        init_db()
        app.run(debug=False, host="127.0.0.1", port=int(os.environ.get("PORT", 5000)))
