import Link from "next/link";

export function SiteFooter() {
  return (
    <footer className="site-footer">
      <div className="container footer-inner">
        <span>GeoConnect-AI v0.5.0</span>
        <nav className="footer-links" aria-label="Tautan bawah">
          <Link href="/">Beranda</Link>
          <Link href="/#paket">Paket Lisensi</Link>
          <Link href="/#pasang">Cara Pasang</Link>
          <a href="/assets/geoconnect_ai.zip" download>
            Unduh Plugin
          </a>
        </nav>
      </div>
    </footer>
  );
}
