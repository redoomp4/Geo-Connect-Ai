import Link from "next/link";
import { Reveal } from "@/components/Reveal";
import { SiteFooter } from "@/components/SiteFooter";
import { SiteHeader } from "@/components/SiteHeader";

// Tempel link YouTube tutorial Anda di sini (mendukung youtu.be/... atau youtube.com/watch?v=...)
// Bisa juga diisi lewat environment variable NEXT_PUBLIC_TUTORIAL_YOUTUBE_URL di Vercel.
const TUTORIAL_YOUTUBE_URL =
  process.env.NEXT_PUBLIC_TUTORIAL_YOUTUBE_URL ?? "";

function extractYouTubeId(input: string): string | null {
  const trimmed = input.trim();
  if (!trimmed) return null;
  if (/^[a-zA-Z0-9_-]{11}$/.test(trimmed)) return trimmed;
  const match = trimmed.match(
    /(?:youtube\.com\/(?:watch\?v=|embed\/|shorts\/)|youtu\.be\/)([a-zA-Z0-9_-]{11})/
  );
  return match ? match[1] : null;
}

const FAQ_ITEMS = [
  {
    q: "Apakah perlu mengunduh ulang aplikasi QGIS untuk memakai plugin ini?",
    a: "Jika di komputer sudah terpasang QGIS 3.28 hingga QGIS 4, tidak perlu install ulang. Jika belum memiliki QGIS sama sekali, unduh terlebih dahulu dari situs resmi QGIS, lalu pasang geoconnect_ai.zip (~143 KB) lewat Plugins > Manage and Install Plugins > Install from ZIP.",
  },
  {
    q: "Bagaimana aturan pemakaian gratis 5x per hari dan apa bedanya dengan Pro?",
    a: "Pengguna baru otomatis mendapat kuota gratis 5 kali proses setiap hari untuk dataset uji hingga 500 APP dan 50 Gardu. Kuota gratis otomatis pulih kembali ke 5/5 pada pukul 00:00 waktu komputer. Paket Pro membuka batas kuota harian sekaligus membolehkan pemrosesan data master berskala besar.",
  },
  {
    q: "Apakah paket Pro memakai sistem langganan bulanan?",
    a: "Tidak. Model lisensi Pro adalah sekali bayar per 1 ID perangkat, bukan tagihan langganan berulang. Saat diaktifkan di QGIS, kode diverifikasi bersama ID perangkat komputer tersebut sehingga kode tidak dapat dipindahkan ke komputer lain.",
  },
  {
    q: "Apakah file sumber (.gdb, .gpkg, atau layer QGIS) akan ikut berubah atau rusak?",
    a: "Tidak. Seluruh proses GeoConnect-AI membaca layer input secara aman dan menyimpan hasilnya sebagai layer baru atau berkas GeoPackage terpisah tanpa menimpa file asli.",
  },
  {
    q: "Format data apa saja yang didukung untuk input dan ekspor hasil?",
    a: "GeoConnect-AI mendukung layer aktif QGIS, folder Shapefile (.shp), GeoPackage (.gpkg), File Geodatabase (.gdb), hingga data titik dari Excel atau CSV. Hasil perbaikan topologi dapat diekspor ke GeoPackage, Shapefile, GeoJSON, dan ringkasan laporan Excel.",
  },
];

export default function HomePage() {
  const youtubeId = extractYouTubeId(TUTORIAL_YOUTUBE_URL);
  const tutorialWatchUrl = youtubeId
    ? `https://www.youtube.com/watch?v=${youtubeId}`
    : "https://www.youtube.com/";

  return (
    <>
      <SiteHeader />

      <main>
        {/* 1. Pembuka Produk */}
        <section className="band band-hero">
          <div className="container hero-grid">
            <div className="hero-enter">
              <h1>Sambung JTR ke Gardu dan SLTR ke Pelanggan dalam Satu Klik</h1>
              <p className="hero-lead">
                Rapikan jalur JTR dan sambungan pelanggan per gardu tanpa edit manual. Pasang plugin ini langsung di QGIS yang sudah ada, data sumber tetap aman.
              </p>

              <div className="action-row">
                <a className="btn-primary" href="/assets/geoconnect_ai.zip" download>
                  Unduh Plugin
                </a>
                <Link className="btn-secondary" href="/#pasang">
                  Lihat Cara Pasang
                </Link>
              </div>

              <dl className="fact-strip">
                <div className="fact-item">
                  <dt>~143 KB</dt>
                  <dd>Plugin ringan QGIS</dd>
                </div>
                <div className="fact-item">
                  <dt>Non-destruktif</dt>
                  <dd>File sumber utuh</dd>
                </div>
                <div className="fact-item">
                  <dt>5x / hari</dt>
                  <dd>Gratis tanpa akun</dd>
                </div>
              </dl>
            </div>

            <div className="hero-stage hero-enter">
              <div className="hero-window">
                <img
                  src="/assets/geoconnect-ai-ui-mockup.png?v=3"
                  alt="Tampilan dialog GeoConnect-AI di QGIS bersama peta Google Maps dan log proses"
                  width={1453}
                  height={973}
                />
              </div>
            </div>
          </div>
        </section>

        {/* 2. Bukti Hasil Peta Nyata */}
        <section id="hasil" className="band band-surface">
          <div className="container">
            <Reveal>
              <div className="section-head">
                <h2>Masalah Peta Jaringan yang Langsung Beres</h2>
                <p className="section-desc">
                  Semua perbaikan jarak dihitung pada proyeksi meter sebelum hasil akhirnya ditulis ke layer baru.
                </p>
              </div>
            </Reveal>

            <div className="showcase-list">
              <Reveal>
                <article className="showcase-row">
                  <div className="showcase-copy">
                    <h3>Jalur JTR Menempel Rapi ke Gardu Tanpa Belokan Patah</h3>
                    <p>
                      Garis JTR yang terputus di dekat gardu langsung disambungkan presisi ke tiang atau gardu terdekat. Arah lintasan jalan tetap lurus tanpa tarikan miring berbentuk V.
                    </p>
                  </div>
                  <div className="media-frame showcase-media">
                    <img
                      src="/assets/hasil-jtr.png"
                      alt="Jalur JTR rapi tersambung ke Gardu tanpa tarikan berbentuk V"
                      width={900}
                      height={560}
                    />
                  </div>
                </article>
              </Reveal>

              <Reveal delayMs={60}>
                <article className="showcase-row is-reversed">
                  <div className="showcase-copy">
                    <h3>Batas Kawasan Per Gardu Terpisah Otomatis</h3>
                    <p>
                      Saat membuka file gabungan banyak wilayah, aset milik gardu tetangga tidak lagi ikut tercampur. Data per gardu langsung disaring dan dikelompokkan ke Layer Group masing-masing.
                    </p>
                  </div>
                  <div className="media-frame showcase-media">
                    <img
                      src="/assets/hasil-kawasan.png"
                      alt="Peta batas kawasan gardu otomatis hasil pengelompokan graf topologi"
                      width={900}
                      height={560}
                    />
                  </div>
                </article>
              </Reveal>

              <Reveal delayMs={100}>
                <article className="showcase-row">
                  <div className="showcase-copy">
                    <h3>Pelanggan Terpencil Tersambung ke Tiang Terdekat</h3>
                    <p>
                      Titik kWh meter yang masih merah otomatis mendapatkan jalur SLTR berantai mengikuti susunan tiang, bebas garis menyilang, dan langsung berubah hijau tanda siap ekspor.
                    </p>
                  </div>
                  <div className="media-frame showcase-media">
                    <img
                      src="/assets/hasil-sltr.png"
                      alt="Jalur sambungan SLTR bercabang rapi dan status seluruh APP menjadi hijau"
                      width={900}
                      height={560}
                    />
                  </div>
                </article>
              </Reveal>
            </div>
          </div>
        </section>

        {/* 3. Paket Lisensi Faktual (Gratis vs Pro 1 Perangkat) */}
        <section id="paket" className="band">
          <div className="container">
            <Reveal>
              <div className="section-head">
                <h2>Gratis untuk Uji Lapangan, Pro untuk Data Master Penuh</h2>
                <p className="section-desc">
                  Coba langsung di komputer kerja Anda tanpa registrasi akun, lalu aktifkan lisensi perangkat saat menangani data berukuran besar.
                </p>
              </div>
            </Reveal>

            <div className="plans-grid">
              <Reveal className="reveal-fill">
                <div className="plan-card">
                  <div>
                    <span className="plan-label">Mulai Gratis</span>
                    <h3 className="panel-title">Gratis (Default)</h3>
                    <p className="plan-price">Rp 0 / hari</p>
                    <ul className="plan-list">
                      <li>Bisa langsung dipakai 5 kali proses setiap hari</li>
                      <li>Kuota pulih otomatis menjadi 5/5 setiap pukul 00:00</li>
                      <li>Mendukung dataset uji hingga 500 APP dan 50 Gardu</li>
                      <li>Ekspor hasil rapi ke GeoPackage, Shapefile, GeoJSON, dan Excel</li>
                    </ul>
                  </div>
                  <a className="btn-secondary" href="/assets/geoconnect_ai.zip" download>
                    Unduh &amp; Pakai Gratis
                  </a>
                </div>
              </Reveal>

              <Reveal delayMs={80} className="reveal-fill">
                <div className="plan-card is-pro">
                  <div>
                    <span className="plan-label">Akses Penuh (1 Perangkat)</span>
                    <h3 className="panel-title">GeoConnect-AI Pro</h3>
                    <p className="plan-price">Aktivasi 1 Perangkat</p>
                    <ul className="plan-list">
                      <li>Jalankan proses berulang kali tanpa batas kuota harian</li>
                      <li>Bebas mengolah data master berskala besar (&gt; 500 APP / &gt; 50 Gardu)</li>
                      <li>Lisensi aktif permanen untuk 1 perangkat kerja Anda</li>
                      <li>Pembayaran aman dan terverifikasi otomatis lewat Midtrans</li>
                    </ul>
                  </div>
                  <div className="action-row">
                    <Link className="btn-primary" href="/#pasang">
                      Aktivasi dari Plugin QGIS
                    </Link>
                  </div>
                </div>
              </Reveal>
            </div>
          </div>
        </section>

        {/* 4. Pemasangan Cepat pada QGIS yang Sudah Ada */}
        <section id="pasang" className="band band-surface">
          <div className="container">
            <Reveal>
              <div className="section-head">
                <h2>Terpasang di QGIS Anda dalam Tiga Langkah</h2>
                <p className="section-desc">
                  Belum punya aplikasi QGIS di komputer? Unduh installer resmi gratisnya terlebih dahulu di{" "}
                  <a
                    className="inline-link"
                    href="https://qgis.org/download/"
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    situs resmi QGIS
                  </a>
                  . Jika sudah terpasang, lanjutkan pemasangan plugin di bawah ini.
                </p>
                <div className="section-actions">
                  <a
                    className="btn-secondary"
                    href="https://qgis.org/download/"
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    Unduh QGIS di Situs Resmi
                  </a>
                </div>
              </div>
            </Reveal>

            <div className="steps-grid">
              <Reveal className="reveal-fill">
                <div className="step-card">
                  <div className="step-top">
                    <div className="step-head">
                      <span className="step-icon" aria-hidden="true">
                        <svg width="22" height="22" viewBox="0 0 24 24" fill="none">
                          <path
                            d="M4 16v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"
                            stroke="#201f20"
                            strokeWidth="2"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                          />
                          <path
                            d="M12 4v11m0 0-4-4m4 4 4-4"
                            stroke="#2e5bff"
                            strokeWidth="2"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                          />
                        </svg>
                      </span>
                      <span className="step-num">01</span>
                    </div>
                    <h3>Siapkan QGIS &amp; Unduh Plugin</h3>
                    <p>
                      Pastikan QGIS 3.28 hingga QGIS 4 sudah terpasang, lalu unduh paket plugin <code>geoconnect_ai.zip</code> tanpa mengekstraknya.
                    </p>
                  </div>
                  <div className="step-meta">
                    <span className="step-tag">ZIP</span>
                    <span className="step-meta-code">geoconnect_ai.zip</span>
                    <span className="step-meta-note">~143 KB</span>
                  </div>
                </div>
              </Reveal>
              <Reveal delayMs={70} className="reveal-fill">
                <div className="step-card">
                  <div className="step-top">
                    <div className="step-head">
                      <span className="step-icon" aria-hidden="true">
                        <svg width="22" height="22" viewBox="0 0 24 24" fill="none">
                          <rect
                            x="3"
                            y="4"
                            width="18"
                            height="16"
                            rx="3"
                            stroke="#201f20"
                            strokeWidth="2"
                          />
                          <path
                            d="M3 9h18"
                            stroke="#201f20"
                            strokeWidth="2"
                          />
                          <path
                            d="M12 12v5m0 0-2.5-2.5M12 17l2.5-2.5"
                            stroke="#2e5bff"
                            strokeWidth="2"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                          />
                        </svg>
                      </span>
                      <span className="step-num">02</span>
                    </div>
                    <h3>Install dari Menu QGIS</h3>
                    <p>
                      Buka <strong>Plugins &gt; Manage and Install Plugins &gt; Install from ZIP</strong> lalu pilih berkas yang baru diunduh.
                    </p>
                  </div>
                  <div className="step-meta">
                    <span>Plugins</span>
                    <span className="step-meta-sep">&gt;</span>
                    <span>Manage &amp; Install</span>
                    <span className="step-meta-sep">&gt;</span>
                    <strong className="step-meta-accent">Install from ZIP</strong>
                  </div>
                </div>
              </Reveal>
              <Reveal delayMs={140} className="reveal-fill">
                <div className="step-card">
                  <div className="step-top">
                    <div className="step-head">
                      <span className="step-icon" aria-hidden="true">
                        <img
                          src="/assets/icon.png"
                          alt=""
                          width={26}
                          height={26}
                        />
                      </span>
                      <span className="step-num">03</span>
                    </div>
                    <h3>Pilih Layer &amp; Jalankan</h3>
                    <p>
                      Buka ikon GeoConnect-AI di toolbar, ketik kode gardu atau pilih layer aktif, lalu klik <strong>Jalankan Proses</strong>.
                    </p>
                  </div>
                  <div className="step-meta">
                    <span className="step-meta-brand">
                      <img
                        src="/assets/icon.png"
                        alt=""
                        width={16}
                        height={16}
                        aria-hidden="true"
                      />
                      GeoConnect-AI
                    </span>
                    <span className="step-run-chip">Jalankan Proses</span>
                  </div>
                </div>
              </Reveal>
            </div>
          </div>
        </section>

        {/* 5. Video Tutorial Pemakaian di QGIS */}
        <section id="tutorial" className="band">
          <div className="container">
            <Reveal>
              <div className="tutorial-grid">
                <div className="tutorial-copy">
                  <h2>Tutorial Pemakaian Langsung di QGIS</h2>
                  <p className="tutorial-desc">
                    Tonton panduan langkah demi langkah mulai dari memasang plugin, memilih layer gardu, hingga mengekspor hasil peta jaringan yang sudah rapi.
                  </p>
                  <a
                    className="btn-primary"
                    href={tutorialWatchUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    Tonton di YouTube
                  </a>
                </div>

                <div className="video-frame">
                  {youtubeId ? (
                    <iframe
                      className="video-iframe"
                      src={`https://www.youtube-nocookie.com/embed/${youtubeId}?rel=0`}
                      title="Tutorial Pemakaian GeoConnect-AI di QGIS"
                      allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                      referrerPolicy="strict-origin-when-cross-origin"
                      allowFullScreen
                      loading="lazy"
                    />
                  ) : (
                    <a
                      className="video-placeholder"
                      href={tutorialWatchUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      aria-label="Buka tutorial GeoConnect-AI di YouTube"
                    >
                      <img
                        src="/assets/geoconnect-ai-ui-mockup.png?v=3"
                        alt="Pratinjau video tutorial GeoConnect-AI di QGIS"
                        width={1453}
                        height={973}
                      />
                      <span className="video-placeholder-top">
                        Tutorial GeoConnect-AI di QGIS
                      </span>
                      <span className="video-play-btn" aria-hidden="true">
                        <svg width="68" height="48" viewBox="0 0 68 48">
                          <path
                            d="M66.52 7.74c-.78-2.93-2.49-5.41-5.42-6.19C55.79.13 34 0 34 0S12.21.13 6.9 1.55C3.97 2.33 2.27 4.81 1.48 7.74.06 13.05 0 24 0 24s.06 10.95 1.48 16.26c.78 2.93 2.49 5.41 5.42 6.19C12.21 47.87 34 48 34 48s21.79-.13 27.1-1.55c2.93-.78 4.64-3.26 5.42-6.19C67.94 34.95 68 24 68 24s-.06-10.95-1.48-16.26z"
                            fill="#ff0000"
                          />
                          <path d="M45 24 27 14v20" fill="#ffffff" />
                        </svg>
                      </span>
                      <span className="video-yt-badge">Tonton di YouTube</span>
                    </a>
                  )}
                </div>
              </div>
            </Reveal>
          </div>
        </section>

        {/* 6. Pertanyaan Umum (FAQ) */}
        <section id="faq" className="band band-surface">
          <div className="container">
            <Reveal>
              <div className="section-head">
                <h2>Pertanyaan yang Sering Diajukan</h2>
                <p className="section-desc">
                  Jawaban singkat mengenai pemasangan plugin, kuota harian, batas dataset, dan alur lisensi perangkat.
                </p>
              </div>
            </Reveal>

            <Reveal delayMs={60}>
              <div className="faq-list">
                {FAQ_ITEMS.map((item) => (
                  <details key={item.q} className="faq-item">
                    <summary className="faq-question">{item.q}</summary>
                    <p className="faq-answer">{item.a}</p>
                  </details>
                ))}
              </div>
            </Reveal>
          </div>
        </section>

        {/* 6. Penutup */}
        <section className="band band-inverse">
          <div className="container">
            <Reveal>
              <div className="closing-inner">
                <div>
                  <h2>Rapikan Data Peta Gardu Anda Hari Ini</h2>
                  <p>
                    Unduh paket pluginnya, pasang di QGIS yang sudah ada, dan uji langsung hasilnya pada layer jaringan Anda.
                  </p>
                </div>
                <div className="action-row">
                  <a className="btn-primary" href="/assets/geoconnect_ai.zip" download>
                    Unduh Plugin
                  </a>
                  <Link className="btn-secondary" href="/#pasang">
                    Cara Pasang di QGIS
                  </Link>
                </div>
              </div>
            </Reveal>
          </div>
        </section>
      </main>

      <SiteFooter />
    </>
  );
}
