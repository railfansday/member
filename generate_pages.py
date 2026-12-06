import html
import json
import os
import sqlite3
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "membership.db")
DIST_DIR = os.path.join(BASE_DIR, "dist")

TIER_RANK = {"free": 1, "pro": 2, "vip": 3}

DEFAULT_MEMBERS = [
    ("Admin Utama", "admin@demo.id", "vip", "Aktif"),
    ("Raka Pratama", "pro@demo.id", "pro", "Aktif"),
    ("Sinta Maharani", "free@demo.id", "free", "Aktif"),
]

DEFAULT_CONTENTS = [
    (
        "Panduan Dasar Sistem Keanggotaan Web",
        "Arsitektur",
        "free",
        "Konsep tier Free, Pro, dan VIP serta alur pembagian hak akses konten.",
        "<p>Sistem membership membagi akses berdasarkan tingkatan paket agar nilai tiap tier mudah dipahami.</p><p>Halaman pada folder <code>dist/</code> dihasilkan sebagai HTML statis yang siap disajikan oleh GitHub Pages.</p>",
    ),
    (
        "Strategi Paket Langganan & Perpanjangan",
        "Produk",
        "pro",
        "Menyusun benefit paket bulanan, masa berlaku, dan struktur materi Pro.",
        "<p><strong>Materi Pro:</strong> Paket Pro membuka materi studi kasus lanjutan serta panduan implementasi lebih detail.</p>",
    ),
    (
        "Distribusi Konten Eksklusif Level VIP",
        "Lanjutan",
        "vip",
        "Pengelolaan materi prioritas dan dokumentasi lengkap khusus anggota VIP.",
        "<p><strong>Materi VIP:</strong> Tier VIP mencakup seluruh akses Free dan Pro ditambah materi eksklusif VIP.</p>",
    ),
]


def esc(text):
    return html.escape(str(text or ""), quote=True)


def init_and_fetch():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT DEFAULT '',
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
    """)

    today = datetime.now().strftime("%Y-%m-%d")
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO users (name, email, role, tier, is_active, created_at) VALUES (?, ?, 'member', ?, 1, ?)",
            [(m[0], m[1], m[2], today) for m in DEFAULT_MEMBERS],
        )

    if conn.execute("SELECT COUNT(*) FROM contents").fetchone()[0] == 0:
        now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.executemany(
            "INSERT INTO contents (title, category, min_tier, summary, body, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            [(c[0], c[1], c[2], c[3], c[4], now_ts) for c in DEFAULT_CONTENTS],
        )

    conn.commit()
    members = conn.execute("SELECT name, email, tier, is_active, created_at FROM users ORDER BY id ASC").fetchall()
    contents = conn.execute("SELECT id, title, category, min_tier, summary, body, created_at FROM contents ORDER BY id DESC").fetchall()
    conn.close()
    return members, contents


def layout(title, active, body_html, script_html=""):
    nav = [
        ("./index.html", "home", "Beranda"),
        ("./materi.html", "materi", "Katalog Materi"),
        ("./member.html", "member", "Daftar Member"),
    ]
    nav_links = "\n".join(
        f'<a href="{href}" class="nav-link {"active" if key == active else ""}">{label}</a>'
        for href, key, label in nav
    )

    return f"""<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{esc(title)} — NusantaraMember</title>
  <style>
    :root {{
      --bg: #f8fafc;
      --surface: #ffffff;
      --surface-alt: #f1f5f9;
      --text: #0f172a;
      --muted: #475569;
      --border: #e2e8f0;
      --primary: #0f766e;
      --primary-dark: #115e59;
      --vip: #6d28d9;
      --vip-soft: #ede9fe;
      --pro: #b45309;
      --pro-soft: #fef3c7;
      --radius: 12px;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.65;
    }}
    .navbar {{
      background: #ffffff;
      border-bottom: 1px solid var(--border);
      position: sticky;
      top: 0;
      z-index: 40;
    }}
    .nav-inner {{
      max-width: 1100px;
      margin: 0 auto;
      padding: 14px 20px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 12px;
    }}
    .brand {{
      font-weight: 800;
      font-size: 1.1rem;
      text-decoration: none;
      color: var(--text);
      display: inline-flex;
      align-items: center;
      gap: 8px;
    }}
    .brand-dot {{
      width: 28px;
      height: 28px;
      border-radius: 8px;
      background: var(--primary);
      color: #ffffff;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      font-weight: 800;
    }}
    .nav-links {{ display: flex; gap: 6px; flex-wrap: wrap; }}
    .nav-link {{
      text-decoration: none;
      color: var(--muted);
      font-weight: 600;
      font-size: 0.9rem;
      padding: 7px 12px;
      border-radius: 8px;
    }}
    .nav-link.active, .nav-link:hover {{
      background: var(--surface-alt);
      color: var(--text);
    }}
    .container {{
      max-width: 1100px;
      margin: 28px auto 60px;
      padding: 0 20px;
    }}
    .hero {{
      background: linear-gradient(135deg, #0f172a 0%, #115e59 100%);
      color: #ffffff;
      border-radius: 16px;
      padding: 36px;
      margin-bottom: 28px;
    }}
    .hero h1 {{ margin: 0 0 10px; font-size: 1.85rem; line-height: 1.25; }}
    .hero p {{ margin: 0 0 20px; color: #cbd5e1; max-width: 640px; }}
    .grid-3 {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(275px, 1fr));
      gap: 18px;
    }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 22px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
    }}
    .badge {{
      display: inline-block;
      padding: 3px 9px;
      border-radius: 999px;
      font-size: 0.74rem;
      font-weight: 700;
      background: var(--surface-alt);
      color: #334155;
    }}
    .badge-pro {{ background: var(--pro-soft); color: var(--pro); }}
    .badge-vip {{ background: var(--vip-soft); color: var(--vip); }}
    .btn {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      padding: 8px 14px;
      border-radius: 8px;
      border: 1px solid #cbd5e1;
      background: #ffffff;
      color: var(--text);
      font-weight: 600;
      font-size: 0.88rem;
      text-decoration: none;
      cursor: pointer;
    }}
    .btn-primary {{
      background: var(--primary);
      color: #ffffff;
      border-color: var(--primary);
    }}
    .btn-vip {{
      background: var(--vip);
      color: #ffffff;
      border-color: var(--vip);
    }}
    .toolbar {{
      background: #ffffff;
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 14px 18px;
      margin-bottom: 20px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 12px;
    }}
    .modal-bg {{
      position: fixed;
      inset: 0;
      background: rgba(15, 23, 42, 0.55);
      display: none;
      align-items: center;
      justify-content: center;
      padding: 20px;
      z-index: 100;
    }}
    .modal-bg.open {{ display: flex; }}
    .modal-box {{
      background: #ffffff;
      max-width: 640px;
      width: 100%;
      border-radius: 14px;
      padding: 24px;
      max-height: 85vh;
      overflow-y: auto;
    }}
    .table-wrap {{
      overflow-x: auto;
      background: #ffffff;
      border: 1px solid var(--border);
      border-radius: var(--radius);
    }}
    table {{ width: 100%; border-collapse: collapse; min-width: 580px; }}
    th, td {{
      padding: 12px 14px;
      border-bottom: 1px solid var(--border);
      text-align: left;
      font-size: 0.9rem;
    }}
    th {{ background: var(--surface-alt); }}
  </style>
</head>
<body>
  <header class="navbar">
    <div class="nav-inner">
      <a href="./index.html" class="brand">
        <span class="brand-dot">N</span>
        <span>NusantaraMember</span>
      </a>
      <nav class="nav-links">
        {nav_links}
      </nav>
    </div>
  </header>
  <main class="container">
    {body_html}
  </main>
  {script_html}
</body>
</html>"""


def generate_site():
    members, contents = init_and_fetch()
    os.makedirs(DIST_DIR, exist_ok=True)

    # index.html
    index_body = f"""
    <section class="hero">
      <h1>Platform Membership &amp; Katalog Konten</h1>
      <p>Halaman statis yang dibangun otomatis melalui GitHub Actions dan disajikan melalui GitHub Pages.</p>
      <a href="./materi.html" class="btn" style="background:#ffffff; color:#0f172a; border-color:#ffffff;">Jelajahi Katalog Materi</a>
    </section>

    <h2 style="margin:0 0 14px;">Tingkatan Paket</h2>
    <div class="grid-3">
      <div class="card">
        <div>
          <span class="badge">FREE</span>
          <h3 style="margin:10px 0 6px;">Rp 0 <small style="font-weight:400; color:#475569;">/ dasar</small></h3>
          <p style="margin:0; color:#475569; font-size:0.9rem;">Akses materi pengantar dan daftar anggota.</p>
        </div>
        <div style="margin-top:16px;"><a href="./materi.html" class="btn">Lihat Materi</a></div>
      </div>
      <div class="card" style="border:2px solid var(--primary);">
        <div>
          <span class="badge badge-pro">PRO</span>
          <h3 style="margin:10px 0 6px;">Rp 99.000 <small style="font-weight:400; color:#475569;">/ bulan</small></h3>
          <p style="margin:0; color:#475569; font-size:0.9rem;">Akses materi level Free dan Pro.</p>
        </div>
        <div style="margin-top:16px;"><a href="./materi.html" class="btn btn-primary">Buka Katalog</a></div>
      </div>
      <div class="card">
        <div>
          <span class="badge badge-vip">VIP</span>
          <h3 style="margin:10px 0 6px;">Rp 249.000 <small style="font-weight:400; color:#475569;">/ bulan</small></h3>
          <p style="margin:0; color:#475569; font-size:0.9rem;">Akses penuh semua materi termasuk level VIP.</p>
        </div>
        <div style="margin-top:16px;"><a href="./materi.html" class="btn btn-vip">Akses VIP</a></div>
      </div>
    </div>
    """
    with open(os.path.join(DIST_DIR, "index.html"), "w", encoding="utf-8") as f:
        f.write(layout("Beranda", "home", index_body))

    # materi.html
    cards = []
    payload = []
    for row in contents:
        tier = row["min_tier"]
        rank = TIER_RANK.get(tier, 1)
        cards.append(f"""
        <div class="card item-card" data-rank="{rank}" data-tier="{esc(tier)}" data-q="{esc((row['title'] + ' ' + row['category'] + ' ' + row['summary']).lower())}">
          <div>
            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
              <span class="badge badge-{esc(tier)}">{esc(tier.upper())}</span>
              <span style="font-size:0.8rem; color:#64748b;">{esc(row['category'])}</span>
            </div>
            <h3 style="margin:10px 0 6px;">{esc(row['title'])}</h3>
            <p style="margin:0; color:#475569; font-size:0.9rem;">{esc(row['summary'])}</p>
          </div>
          <div style="margin-top:16px;">
            <button type="button" class="btn btn-primary" onclick="bukaMateri({int(row['id'])})">Baca Materi</button>
          </div>
        </div>
        """)
        payload.append({
            "id": int(row["id"]),
            "title": row["title"],
            "min_tier": row["min_tier"],
            "rank": rank,
            "body": row["body"],
        })

    materi_body = f"""
    <div class="toolbar">
      <div>
        <h2 style="margin:0;">Katalog Materi</h2>
        <small style="color:#64748b;">Simulasi level paket tersimpan di browser Anda:</small>
      </div>
      <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
        <label for="tierSelect" style="font-size:0.88rem; font-weight:600;">Paket:</label>
        <select id="tierSelect" onchange="simpanTier()" style="padding:7px 10px; border:1px solid #cbd5e1; border-radius:8px;">
          <option value="free">Free</option>
          <option value="pro">Pro</option>
          <option value="vip">VIP</option>
        </select>
        <input type="text" id="qInput" oninput="saring()" placeholder="Cari materi..." style="padding:7px 11px; border:1px solid #cbd5e1; border-radius:8px;" />
      </div>
    </div>

    <div class="grid-3">{"".join(cards)}</div>

    <div class="modal-bg" id="modalBaca" onclick="tutupModal()">
      <div class="modal-box" onclick="event.stopPropagation()">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
          <span id="mBadge" class="badge">TIER</span>
          <button type="button" class="btn" onclick="tutupModal()">Tutup</button>
        </div>
        <h2 id="mTitle" style="margin:0 0 12px;"></h2>
        <div id="mBody"></div>
      </div>
    </div>
    """

    materi_script = f"""
    <script>
      const ITEMS = {json.dumps(payload, ensure_ascii=False)};
      const RANKS = {{ free: 1, pro: 2, vip: 3 }};
      const STORAGE_KEY = "rf_member_tier";

      function getSimTier() {{
        const v = localStorage.getItem(STORAGE_KEY);
        return RANKS[v] ? v : "free";
      }}

      function simpanTier() {{
        localStorage.setItem(STORAGE_KEY, document.getElementById("tierSelect").value);
        terapkanAkses();
      }}

      function terapkanAkses() {{
        const r = RANKS[getSimTier()] || 1;
        document.querySelectorAll(".item-card").forEach(el => {{
          const req = parseInt(el.dataset.rank || "1", 10);
          const btn = el.querySelector("button");
          if (r >= req) {{
            btn.disabled = false;
            btn.className = "btn btn-primary";
            btn.textContent = "Baca Materi";
          }} else {{
            btn.disabled = true;
            btn.className = "btn";
            btn.textContent = "Perlu " + (el.dataset.tier || "free").toUpperCase();
          }}
        }});
      }}

      function saring() {{
        const q = (document.getElementById("qInput").value || "").trim().toLowerCase();
        document.querySelectorAll(".item-card").forEach(el => {{
          el.style.display = (!q || (el.dataset.q || "").includes(q)) ? "flex" : "none";
        }});
      }}

      function bukaMateri(id) {{
        const item = ITEMS.find(x => x.id === id);
        if (!item || (RANKS[getSimTier()] || 1) < item.rank) return;
        document.getElementById("mBadge").textContent = item.min_tier.toUpperCase();
        document.getElementById("mTitle").textContent = item.title;
        document.getElementById("mBody").innerHTML = item.body;
        document.getElementById("modalBaca").classList.add("open");
      }}

      function tutupModal() {{
        document.getElementById("modalBaca").classList.remove("open");
      }}

      document.getElementById("tierSelect").value = getSimTier();
      terapkanAkses();
    </script>
    """
    with open(os.path.join(DIST_DIR, "materi.html"), "w", encoding="utf-8") as f:
        f.write(layout("Katalog Materi", "materi", materi_body, materi_script))

    # member.html
    rows = "\n".join(
        f"""
        <tr>
          <td><strong>{esc(m['name'])}</strong></td>
          <td>{esc(m['email'])}</td>
          <td><span class="badge badge-{esc(m['tier'])}">{esc(m['tier'].upper())}</span></td>
          <td>{'Aktif' if int(m['is_active']) == 1 else 'Nonaktif'}</td>
          <td>{esc(str(m['created_at'])[:10])}</td>
        </tr>
        """
        for m in members
    )
    member_body = f"""
    <h2 style="margin:0 0 14px;">Daftar Member</h2>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Nama</th>
            <th>Email</th>
            <th>Paket</th>
            <th>Status</th>
            <th>Bergabung</th>
          </tr>
        </thead>
        <tbody>{rows}</tbody>
      </table>
    </div>
    """
    with open(os.path.join(DIST_DIR, "member.html"), "w", encoding="utf-8") as f:
        f.write(layout("Daftar Member", "member", member_body))

    print("Berhasil membuat file HTML statis di folder dist/")


if __name__ == "__main__":
    generate_site()
