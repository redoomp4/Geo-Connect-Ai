"use client";

import Link from "next/link";
import { useState } from "react";

export function SiteHeader() {
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <header className="site-header">
      <div className="container">
        <div className="header-inner">
          <Link className="brand-link" href="/" onClick={() => setMenuOpen(false)}>
            <img
              className="brand-icon"
              src="/assets/icon.png"
              alt="Logo GeoConnect-AI"
              width={28}
              height={28}
            />
            <span>GeoConnect-AI</span>
          </Link>

          <nav className="desktop-nav" aria-label="Navigasi utama">
            <Link className="nav-link" href="/#hasil">
              Hasil Peta
            </Link>
            <Link className="nav-link" href="/#paket">
              Paket Lisensi
            </Link>
            <Link className="nav-link" href="/#api">
              Arsitektur API
            </Link>
            <Link className="nav-link" href="/sukses-bayar">
              Terbitkan Lisensi
            </Link>
          </nav>

          <div className="header-actions">
            <a className="btn-primary btn-compact" href="/assets/geoconnect_ai.zip" download>
              Unduh Plugin (.zip)
            </a>
            <button
              type="button"
              className="mobile-menu-toggle"
              aria-expanded={menuOpen}
              aria-controls="mobile-nav-panel"
              onClick={() => setMenuOpen((prev) => !prev)}
            >
              {menuOpen ? "Tutup" : "Menu"}
            </button>
          </div>
        </div>

        {menuOpen ? (
          <nav id="mobile-nav-panel" className="mobile-menu-panel" aria-label="Navigasi seluler">
            <Link className="nav-link" href="/#hasil" onClick={() => setMenuOpen(false)}>
              Hasil Peta
            </Link>
            <Link className="nav-link" href="/#paket" onClick={() => setMenuOpen(false)}>
              Paket Lisensi
            </Link>
            <Link className="nav-link" href="/#api" onClick={() => setMenuOpen(false)}>
              Arsitektur API
            </Link>
            <Link className="nav-link" href="/sukses-bayar" onClick={() => setMenuOpen(false)}>
              Terbitkan Lisensi
            </Link>
          </nav>
        ) : null}
      </div>
    </header>
  );
}
