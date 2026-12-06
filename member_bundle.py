import argparse
import json
import sys
from pathlib import Path

ARTICLES = [{"title": "Prospek dan Peluang Saham PT Japfa Comfeed Indonesia Tbk (JPFA)", "url": "https://agribiznetwork.com/prospek-dan-peluang-saham-pt-japfa-comfeed-indonesia/", "img": "https://agribiznetwork.com/wp-content/uploads/2026/07/Japfa-cetak-laba-Rp1.81-trilliun-di-kuartal-I-2026.png", "summary": "PT Japfa Comfeed Indonesia Tbk (JPFA) merupakan salah satu pemain utama dalam industri agri-food terintegrasi di Indonesia. Memasuki paruh kedua tahun 2026, saham JPFA menunjukkan …", "category": "EKONOMI BISNIS"}, {"title": "Reuni Kafapet Unsoed 85 Sukses Digelar: Hadirkan Dua Rektor dan Pertama Kalinya Livestreaming YouTube", "url": "https://agribiznetwork.com/reuni-kafapet-unsoed-85-sukses-digelar-hadirkan-dua-rektor-dan-pertama-kalinya-livestreaming-youtube/", "img": "https://agribiznetwork.com/wp-content/uploads/2026/05/Dari-kiri-Sutadi-Ronidipuro-Novie-Andri-Setianto-Hary-Soegijono-Prof-Akhmad-Sodiq-Sinung-Nugroho-Dr.-Achmad-Iqbal-Prof-Noor-Farid-Dr-Agus-Susanto.-Dalam-pose-Unsoed-melesat-850x478.jpeg", "summary": "Batang, Jawa Tengah — Reuni Keluarga Alumni Fakultas Peternakan Universitas Jenderal Soedirman (Kafapet Unsoed) angkatan 1985 berlangsung sukses dan meriah di Hotel Sendang Sari, Kabupaten …", "category": "BERITA SEKILAS"}, {"title": "Teknologi Genomik untuk Peningkatan Produktivitas Tanaman: Menuju Era Baru Pertanian Berkelanjutan", "url": "https://agribiznetwork.com/teknologi-genomik-untuk-peningkatan-produktivitas-tanaman/", "img": "https://agribiznetwork.com/wp-content/uploads/2024/08/Teknologi-Genomik-untuk-Peningkatan-Produktivitas-Tanaman.png", "summary": "Teknologi Genomik untuk Peningkatan Produktivitas Tanaman: Menuju Era Baru Pertanian Berkelanjutan. Di tengah krisis pangan global dan kebutuhan akan ketahanan pangan yang semakin mendesak, teknologi …", "category": "AGRIBISNIS"}, {"title": "Transformasi Digital dalam Pertanian Nusantara: Membangun Ketahanan Pangan di Era Industri 4.0", "url": "https://agribiznetwork.com/transformasi-digital-dalam-pertanian-nusantara-membangun-ketahanan-pangan-di-era-industri-4-0/", "img": "https://agribiznetwork.com/wp-content/uploads/2024/08/Transformasi-Digital-dalam-Pertanian-Nusantara-digitalbisa.id_-850x496.png", "summary": "Transformasi Digital dalam Pertanian Nusantara: Membangun Ketahanan Pangan di Era Industri 4.0. Di era Industri 4.0, transformasi digital telah menjadi kunci kemajuan di berbagai sektor, …", "category": "AGRIBISNIS"}, {"title": "Pertanian Vertikal: Solusi Inovatif untuk Mengatasi Keterbatasan Lahan di Perkotaan", "url": "https://agribiznetwork.com/pertanian-vertikal-solusi-inovatif-untuk-mengatasi-keterbatasan-lahan-di-perkotaan/", "img": "https://agribiznetwork.com/wp-content/uploads/2024/07/Pertanian-Vertikal-Modern-850x236.png", "summary": "Pertanian Vertikal: Solusi Inovatif untuk Mengatasi Keterbatasan Lahan di Perkotaan. Di era modern ini, populasi manusia terus bertumbuh pesat, terutama di wilayah perkotaan. Hal ini …", "category": "AGRIBISNIS"}, {"title": "Menjadi Petani Sukses yang Menggabungkan Kearifan Lokal dan Teknologi Terbaru", "url": "https://agribiznetwork.com/petani-sukses-yang-menggabungkan-kearifan-lokal-dan-teknologi-terbaru/", "img": "https://agribiznetwork.com/wp-content/uploads/2024/07/Petani-Sukses-yang-Menggabungkan-Kearifan-Lokal-dan-Teknologi-Terbaru-pekanbarukini.com_-850x552.png", "summary": "Petani Sukses yang Menggabungkan Kearifan Lokal dan Teknologi Terbaru. Di era modern ini, sektor pertanian dihadapkan pada berbagai tantangan dan peluang baru. Di satu sisi, …", "category": "AGRIBISNIS"}, {"title": "Pertanian Berbasis Data: Menjawab Tantangan Masa Kini", "url": "https://agribiznetwork.com/pertanian-berbasis-data-menjawab-tantangan-masa-kini/", "img": "https://agribiznetwork.com/wp-content/uploads/2024/07/Pertanian-Berbasis-Data-Menjawab-Tantangan-Masa-Kini.png", "summary": "Pertanian Berbasis Data: Menjawab Tantangan Masa Kini. Di era digital ini, sektor pertanian dihadapkan pada berbagai tantangan, seperti perubahan iklim, hama dan penyakit, keterbatasan sumber …", "category": "AGRIBISNIS"}, {"title": "Pertanian Berkelanjutan: Langkah Baru untuk Indonesia", "url": "https://agribiznetwork.com/pertanian-berkelanjutan-langkah-baru-untuk-indonesia/", "img": "https://agribiznetwork.com/wp-content/uploads/2024/07/Pertanian-Berkelanjutan-Langkah-Baru-untuk-Indonesia.png", "summary": "Pertanian Berkelanjutan: Langkah Baru untuk Indonesia. Di tengah krisis pangan global dan perubahan iklim, pertanian berkelanjutan menjadi kunci untuk masa depan Indonesia. Pertanian berkelanjutan menggabungkan …", "category": "AGRIBISNIS"}, {"title": "COMPANY PROFILE PT GALLUS INDONESIA UTAMA", "url": "https://agribiznetwork.com/company-profile-pt-gallus-indonesia-utama/", "img": "https://agribiznetwork.com/wp-content/uploads/2024/07/FOTO-ANNUAL-MEETING-SINGAPORE.jpg", "summary": "Baca selengkapnya artikel terbaru seputar agribisnis, budidaya, dan ekonomi pertanian.", "category": "PROFIL USAHA"}, {"title": "Digitalisasi Pertanian: Langkah Menuju Produktivitas Tinggi", "url": "https://agribiznetwork.com/digitalisasi-pertanian-langkah-menuju-produktivitas-tinggi/", "img": "https://agribiznetwork.com/wp-content/uploads/2024/07/Digitalisasi-Pertanian-Langkah-Menuju-Produktivitas-Tinggi.png", "summary": "Digitalisasi Pertanian: Langkah Menuju Produktivitas Tinggi. Di era modern ini, sektor pertanian dihadapkan pada berbagai tantangan, seperti perubahan iklim, hama dan penyakit tanaman, serta keterbatasan …", "category": "AGRIBISNIS"}, {"title": "Biofertilizer: Alternatif Ramah Lingkungan untuk Meningkatkan Kesuburan Tanah", "url": "https://agribiznetwork.com/biofertilizer-alternatif-ramah-lingkungan-untuk-meningkatkan-kesuburan-tanah/", "img": "https://agribiznetwork.com/wp-content/uploads/2024/07/Biofertilizer-Alternatif-Ramah-Lingkungan-untuk-Meningkatkan-Kesuburan-Tanah.png", "summary": "Biofertilizer: Alternatif Ramah Lingkungan untuk Meningkatkan Kesuburan Tanah. Di tengah isu krisis pupuk kimia dan kerusakan lingkungan akibat penggunaannya yang berlebihan, biofertilizer hadir sebagai alternatif …", "category": "BUDIDAYA"}, {"title": "Tips Bertani Hodroponik yang Menguntungkan", "url": "https://agribiznetwork.com/tips-bertani-hodroponik-yang-menguntungkan/", "img": "https://agribiznetwork.com/wp-content/uploads/2024/07/Bagaimana-cara-mengatur-nutrisi-pada-sistem-hidroponik-850x204.png", "summary": "Tips Bertani Hodroponik yang Menguntungkan. Bertani hidroponik adalah metode budidaya tanaman yang tidak menggunakan tanah sebagai media tumbuh. Sebagai gantinya, tanaman ditanam dalam larutan nutrisi …", "category": "AGRIBISNIS"}]

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Agribiz Network — Portal Agribisnis &amp; Budidaya</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Lato:wght@400;700;900&family=Merriweather:wght@700;900&display=swap" rel="stylesheet" />
  <style>
    :root {
      --bg: #f4f6f5;
      --surface: #ffffff;
      --ink: #162019;
      --muted: #5c6b61;
      --line: #e2e8e4;
      --accent: #1f6f43;
      --accent-dark: #154e2e;
      --tag-bg: #eaf5ee;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: "Lato", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      background: var(--bg);
      color: var(--ink);
      line-height: 1.6;
    }
    a { color: inherit; text-decoration: none; }
    .topbar {
      background: var(--accent-dark);
      color: #fff;
      font-size: 13px;
      padding: 8px 16px;
    }
    .topbar-inner, .container {
      max-width: 1160px;
      margin: 0 auto;
    }
    .topbar-inner {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      flex-wrap: wrap;
    }
    header.site-header {
      background: var(--surface);
      border-bottom: 1px solid var(--line);
      position: sticky;
      top: 0;
      z-index: 20;
    }
    .header-main {
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 18px 16px;
      gap: 16px;
      flex-wrap: wrap;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 12px;
    }
    .brand-logo {
      width: 44px;
      height: 44px;
      border-radius: 10px;
      object-fit: cover;
      border: 1px solid var(--line);
    }
    .brand-title {
      font-family: "Merriweather", Georgia, serif;
      font-size: 22px;
      font-weight: 900;
      color: var(--accent-dark);
      letter-spacing: -0.02em;
    }
    .brand-sub {
      font-size: 12px;
      color: var(--muted);
    }
    .search-box {
      display: flex;
      gap: 8px;
      min-width: 240px;
    }
    .search-box input {
      padding: 9px 12px;
      border: 1px solid #cbd5cf;
      border-radius: 8px;
      font-size: 14px;
      width: 220px;
    }
    .nav-bar {
      background: #fafcfb;
      border-top: 1px solid var(--line);
      padding: 0 16px;
    }
    .nav-list {
      display: flex;
      gap: 6px;
      list-style: none;
      overflow-x: auto;
      padding: 10px 0;
    }
    .nav-btn {
      background: transparent;
      border: 1px solid transparent;
      padding: 6px 14px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      cursor: pointer;
      color: var(--muted);
      white-space: nowrap;
      transition: all 0.15s ease;
    }
    .nav-btn:hover, .nav-btn.active {
      background: var(--accent);
      color: #fff;
    }
    .layout {
      display: grid;
      grid-template-columns: minmax(0, 1fr) 310px;
      gap: 28px;
      padding: 28px 16px 48px;
    }
    @media (max-width: 900px) {
      .layout { grid-template-columns: 1fr; }
      .search-box input { width: 100%; }
    }
    .posts-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 20px;
    }
    @media (max-width: 640px) {
      .posts-grid { grid-template-columns: 1fr; }
    }
    .card {
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 12px;
      overflow: hidden;
      display: flex;
      flex-direction: column;
      transition: transform 0.15s ease, box-shadow 0.15s ease;
    }
    .card:hover {
      transform: translateY(-2px);
      box-shadow: 0 10px 24px rgba(22, 32, 25, 0.06);
    }
    .card-thumb {
      width: 100%;
      aspect-ratio: 16 / 10;
      object-fit: cover;
      background: #e6ece8;
    }
    .card-body {
      padding: 16px;
      display: flex;
      flex-direction: column;
      flex: 1;
      gap: 10px;
    }
    .badge {
      display: inline-block;
      background: var(--tag-bg);
      color: var(--accent-dark);
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.05em;
      padding: 3px 9px;
      border-radius: 999px;
      align-self: flex-start;
    }
    .card-title {
      font-family: "Merriweather", Georgia, serif;
      font-size: 16px;
      line-height: 1.4;
    }
    .card-title a:hover { color: var(--accent); }
    .card-summary {
      font-size: 14px;
      color: var(--muted);
      flex: 1;
    }
    .read-link {
      font-size: 13px;
      font-weight: 700;
      color: var(--accent);
      margin-top: 4px;
    }
    .pagination-bar {
      margin-top: 24px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 12px;
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 12px 16px;
      font-size: 13px;
      color: var(--muted);
    }
    .page-links {
      display: flex;
      gap: 6px;
      align-items: center;
    }
    .page-pill {
      padding: 4px 10px;
      border-radius: 6px;
      border: 1px solid var(--line);
      background: #fff;
      color: var(--ink);
      font-weight: 700;
      font-size: 12px;
    }
    .page-pill.current {
      background: var(--accent);
      color: #fff;
      border-color: var(--accent);
    }
    .sidebar {
      display: flex;
      flex-direction: column;
      gap: 20px;
    }
    .widget {
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 12px;
      padding: 18px;
    }
    .widget-title {
      font-family: "Merriweather", Georgia, serif;
      font-size: 15px;
      margin-bottom: 12px;
      padding-bottom: 8px;
      border-bottom: 2px solid var(--accent);
    }
    .recent-list {
      list-style: none;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .recent-list li a {
      font-size: 13.5px;
      color: var(--ink);
      display: block;
    }
    .recent-list li a:hover { color: var(--accent); }
    .cal-table {
      width: 100%;
      border-collapse: collapse;
      font-size: 12px;
      text-align: center;
    }
    .cal-table caption {
      font-weight: 700;
      margin-bottom: 8px;
      color: var(--accent-dark);
    }
    .cal-table th, .cal-table td {
      padding: 5px 2px;
      border: 1px solid #eef2ef;
    }
    .cal-table th {
      background: var(--bg);
      color: var(--muted);
      font-weight: 700;
    }
    .cal-today {
      background: var(--accent);
      color: #fff;
      font-weight: 900;
      border-radius: 4px;
    }
    .stats-box {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 10px;
      text-align: center;
    }
    .stat-item {
      background: var(--bg);
      padding: 12px 8px;
      border-radius: 8px;
    }
    .stat-num {
      font-weight: 900;
      font-size: 16px;
      color: var(--accent-dark);
    }
    .stat-label {
      font-size: 11px;
      color: var(--muted);
      text-transform: uppercase;
    }
    footer.site-footer {
      background: var(--surface);
      border-top: 1px solid var(--line);
      padding: 20px 16px;
      text-align: center;
      font-size: 13px;
      color: var(--muted);
    }
  </style>
</head>
<body>
  <div class="topbar">
    <div class="topbar-inner">
      <span>Agribisnis, Budidaya, Ekonomi Pertanian &amp; Inspirasi</span>
      <span>Edisi Desember 2026</span>
    </div>
  </div>

  <header class="site-header">
    <div class="header-main container">
      <a class="brand" href="./">
        <img class="brand-logo" src="https://agribiznetwork.com/wp-content/uploads/2023/05/cropped-cropped-logo-agribis-network-small1-192x192.jpg" alt="Agribiz Network" />
        <div>
          <div class="brand-title">Agribiz Network</div>
          <div class="brand-sub">Portal Informasi Agribisnis &amp; Ketahanan Pangan</div>
        </div>
      </a>
      <div class="search-box">
        <input id="searchInput" type="search" placeholder="Cari artikel..." aria-label="Cari artikel" />
      </div>
    </div>
    <nav class="nav-bar" aria-label="Kategori">
      <ul class="nav-list container" id="categoryNav"></ul>
    </nav>
  </header>

  <main class="container layout">
    <section>
      <div class="posts-grid" id="postsGrid"></div>
      <div class="pagination-bar" aria-label="Navigasi halaman">
        <span>Halaman <strong>1</strong> dari <strong>224</strong> arsip (12 artikel unggulan)</span>
        <div class="page-links">
          <span class="page-pill current">1</span>
          <a class="page-pill" href="https://agribiznetwork.com/page/2/" target="_blank" rel="noopener">2</a>
          <span>&hellip;</span>
          <a class="page-pill" href="https://agribiznetwork.com/page/224/" target="_blank" rel="noopener">224</a>
          <a class="page-pill" href="https://agribiznetwork.com/page/2/" target="_blank" rel="noopener">Next &rarr;</a>
        </div>
      </div>
    </section>

    <aside class="sidebar">
      <div class="widget">
        <h3 class="widget-title">Data Bisnis Peternakan</h3>
        <a href="https://data.agribiznetwork.com/" target="_blank" rel="noopener">
          <img src="https://agribiznetwork.com/wp-content/uploads/2023/05/banner-data.agribiznetwork-ok-300x300.jpeg" alt="Data Bisnis Peternakan" style="width:100%;border-radius:8px;display:block;" />
        </a>
      </div>

      <div class="widget">
        <h3 class="widget-title">Artikel Terbaru</h3>
        <ul class="recent-list" id="recentList"></ul>
      </div>

      <div class="widget">
        <h3 class="widget-title">Kalender</h3>
        <table class="cal-table">
          <caption>December 2026</caption>
          <thead>
            <tr><th>M</th><th>T</th><th>W</th><th>T</th><th>F</th><th>S</th><th>S</th></tr>
          </thead>
          <tbody>
            <tr><td></td><td>1</td><td>2</td><td>3</td><td>4</td><td>5</td><td><span class="cal-today">6</span></td></tr>
            <tr><td>7</td><td>8</td><td>9</td><td>10</td><td>11</td><td>12</td><td>13</td></tr>
            <tr><td>14</td><td>15</td><td>16</td><td>17</td><td>18</td><td>19</td><td>20</td></tr>
            <tr><td>21</td><td>22</td><td>23</td><td>24</td><td>25</td><td>26</td><td>27</td></tr>
            <tr><td>28</td><td>29</td><td>30</td><td>31</td><td></td><td></td><td></td></tr>
          </tbody>
        </table>
      </div>

      <div class="widget">
        <h3 class="widget-title">Statistik Pembaca</h3>
        <div class="stats-box">
          <div class="stat-item">
            <div class="stat-num">1.285.963</div>
            <div class="stat-label">Total Views</div>
          </div>
          <div class="stat-item">
            <div class="stat-num">672.028</div>
            <div class="stat-label">Total Visitors</div>
          </div>
        </div>
      </div>
    </aside>
  </main>

  <footer class="site-footer">
    <div class="container">&copy; 2026 Agribiz Network. Seluruh hak cipta dilindungi.</div>
  </footer>

  <script>
    const ARTICLES = __ARTICLES_JSON__;
    const categories = ["SEMUA", ...Array.from(new Set(ARTICLES.map(a => a.category)))];
    let activeCategory = "SEMUA";
    let searchQuery = "";

    const navEl = document.getElementById("categoryNav");
    const gridEl = document.getElementById("postsGrid");
    const recentEl = document.getElementById("recentList");
    const searchEl = document.getElementById("searchInput");

    function renderNav() {
      navEl.innerHTML = categories.map(cat => `
        <li>
          <button class="nav-btn ${cat === activeCategory ? "active" : ""}" data-cat="${cat}">${cat}</button>
        </li>
      `).join("");
      navEl.querySelectorAll(".nav-btn").forEach(btn => {
        btn.addEventListener("click", () => {
          activeCategory = btn.dataset.cat;
          renderNav();
          renderPosts();
        });
      });
    }

    function renderPosts() {
      const q = searchQuery.trim().toLowerCase();
      const filtered = ARTICLES.filter(item => {
        const matchCat = activeCategory === "SEMUA" || item.category === activeCategory;
        const matchText = !q || item.title.toLowerCase().includes(q) || item.summary.toLowerCase().includes(q);
        return matchCat && matchText;
      });

      if (!filtered.length) {
        gridEl.innerHTML = `<p style="grid-column:1/-1;color:#5c6b61;">Tidak ada artikel yang cocok dengan filter saat ini.</p>`;
        return;
      }

      gridEl.innerHTML = filtered.map(post => `
        <article class="card">
          ${post.img ? `<img class="card-thumb" src="${post.img}" alt="${post.title}" loading="lazy" />` : ""}
          <div class="card-body">
            <span class="badge">${post.category}</span>
            <h2 class="card-title"><a href="${post.url}" target="_blank" rel="noopener">${post.title}</a></h2>
            <p class="card-summary">${post.summary}</p>
            <a class="read-link" href="${post.url}" target="_blank" rel="noopener">Baca selengkapnya &rarr;</a>
          </div>
        </article>
      `).join("");
    }

    function renderRecent() {
      recentEl.innerHTML = ARTICLES.slice(0, 8).map(post => `
        <li><a href="${post.url}" target="_blank" rel="noopener">${post.title}</a></li>
      `).join("");
    }

    searchEl.addEventListener("input", (e) => {
      searchQuery = e.target.value;
      renderPosts();
    });

    renderNav();
    renderPosts();
    renderRecent();
  </script>
</body>
</html>
"""

def build_static(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    rendered = HTML_TEMPLATE.replace("__ARTICLES_JSON__", json.dumps(ARTICLES, ensure_ascii=False))
    index_path = out_dir / "index.html"
    index_path.write_text(rendered, encoding="utf-8")
    print(f"Static site built successfully at: {index_path} ({len(ARTICLES)} articles)")

def main() -> None:
    parser = argparse.ArgumentParser(description="Member portal static generator & server.")
    parser.add_argument("--build-static", action="store_true", help="Build static site into dist/")
    parser.add_argument("--out-dir", default="dist", help="Output directory for static build")
    parser.add_argument("--serve", action="store_true", help="Run local Flask dev server")
    parser.add_argument("--port", type=int, default=5000, help="Port for local server")
    args = parser.parse_args()

    if args.build_static:
        build_static(Path(args.out_dir))
        return

    if args.serve:
        try:
            from flask import Flask, send_from_directory
        except ImportError:
            print("Flask belum terpasang. Jalankan: pip install flask", file=sys.stderr)
            sys.exit(1)

        out_dir = Path(args.out_dir)
        build_static(out_dir)
        app = Flask(__name__, static_folder=str(out_dir.resolve()), static_url_path="")

        @app.route("/")
        def root():
            return send_from_directory(str(out_dir.resolve()), "index.html")

        app.run(host="127.0.0.1", port=args.port, debug=False)
        return

    build_static(Path(args.out_dir))

if __name__ == "__main__":
    main()
