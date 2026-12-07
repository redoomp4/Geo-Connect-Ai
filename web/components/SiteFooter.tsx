import Link from "next/link";

export function SiteFooter() {
  return (
    <footer className="site-footer">
      <div className="container footer-inner">
        <span>GeoConnect-AI v0.5.0 | Lisensi GPL-2.0 untuk QGIS 3 dan QGIS 4</span>
        <nav className="footer-links" aria-label="Tautan bawah">
          <Link href="/">Beranda</Link>
          <Link href="/sukses-bayar">Aktivasi Lisensi</Link>
          <a href="/assets/geoconnect_ai.zip" download>
            Unduh ZIP Plugin
          </a>
          <a href="/api/health">Status API (/api/health)</a>
        </nav>
      </div>
    </footer>
  );
}
