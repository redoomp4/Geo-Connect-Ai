import Link from "next/link";
import { LicenseVerifier } from "@/components/LicenseVerifier";
import { SiteFooter } from "@/components/SiteFooter";
import { SiteHeader } from "@/components/SiteHeader";

export default function HomePage() {
  return (
    <>
      <SiteHeader />

      <main>
        {/* 1. Pembuka Produk */}
        <section className="band">
          <div className="container hero-grid">
            <div>
              <p className="hero-kicker">Plugin QGIS 3 &amp; QGIS 4 | Arsitektur Full-Stack</p>
              <h1>Rapikan Jaringan JTR, Kawasan Gardu, dan Jalur SLTR Otomatis</h1>
              <p className="hero-lead">
                GeoConnect-AI mengotomatiskan perbaikan topologi jaringan distribusi listrik berbasis PyQGIS, Union-Find, indeks spasial R-Tree, serta manajemen lisensi dinamis 1 perangkat yang terintegrasi dengan Midtrans Sandbox.
              </p>

              <div className="action-row">
                <a className="btn-primary" href="/assets/geoconnect_ai.zip" download>
                  Unduh Plugin QGIS (.zip)
                </a>
                <Link className="btn-secondary" href="/bayar">
                  Coba Bayar Sandbox
                </Link>
              </div>

              <dl className="fact-strip">
                <div className="fact-item">
                  <dt>Suite Pengujian</dt>
                  <dd>86 Uji Otomatis (0 Gagal)</dd>
                </div>
                <div className="fact-item">
                  <dt>Algoritma Inti</dt>
                  <dd>Union-Find &amp; MST R-Tree</dd>
                </div>
                <div className="fact-item">
                  <dt>Format Output</dt>
                  <dd>GeoPackage, SHP, Excel</dd>
                </div>
              </dl>
            </div>

            <div className="media-frame">
              <img
                src="/assets/geoconnect-ai-ui-mockup.png"
                alt="Antarmuka dialog utama plugin GeoConnect-AI di QGIS"
                width={960}
                height={620}
              />
              <div className="media-caption">
                Antarmuka GeoConnect-AI di QGIS dengan pratinjau kanvas jaringan, log proses real-time, serta manajemen kuota harian.
              </div>
            </div>
          </div>
        </section>

        {/* 2. Bukti Hasil Peta & Algoritma Nyata */}
        <section id="hasil" className="band band-surface">
          <div className="container">
            <div className="section-head">
              <h2>Hasil Pemrosesan Spasial &amp; Cara Kerja Mesin</h2>
              <p className="section-desc">
                Seluruh geometri sumber diproses pada CRS terproyeksi berbasis meter tanpa merusak atau menimpa file asli.
              </p>
            </div>

            <div className="showcase-list">
              <article className="showcase-row">
                <div className="showcase-copy">
                  <h3>Auto-Snapping JTR ke Gardu Tanpa Tarikan V-Shape</h3>
                  <p>
                    Segmen JTR yang berhenti di dekat simbol gardu ditarik presisi ke titik simpul terdekat atau disambungkan menggunakan segmen penghubung lurus. Komponen terputus terhubung ulang ke gardu utama tanpa merusak kelurusan lintasan jalan.
                  </p>
                  <span className="tech-note">Modul: snapping.py + graph_builder.py</span>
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

              <article className="showcase-row is-reversed">
                <div className="showcase-copy">
                  <h3>Pembentukan Batas Kawasan Gardu &amp; Penyaringan Lintas Wilayah</h3>
                  <p>
                    Sistem mengelompokkan komponen graf yang terhubung secara topologis dengan setiap gardu, menyaring fitur salah wilayah pada dataset gabungan, serta memetakan area suplai tiap gardu secara terstruktur.
                  </p>
                  <span className="tech-note">Modul: kawasan.py + validator.py</span>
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

              <article className="showcase-row">
                <div className="showcase-copy">
                  <h3>SLTR Berantai Adaptif &amp; Deteksi Anomali APP</h3>
                  <p>
                    APP (kWh meter) terpencil disambungkan secara berantai menuju titik tiang terdekat menggunakan heuristik kemiringan, penalti sudut belok, dan bobot jarak yang menyesuaikan kerapatan jaringan secara otomatis.
                  </p>
                  <span className="tech-note">Modul: sltr_berantai.py + anomali_app.py</span>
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
            </div>
          </div>
        </section>

        {/* 3. Paket Lisensi Faktual (Gratis vs Pro 1 Perangkat) */}
        <section id="paket" className="band">
          <div className="container">
            <div className="section-head">
              <h2>Model Freemium &amp; Lisensi 1 Perangkat</h2>
              <p className="section-desc">
                Dirancang agar operator lapangan bisa langsung menguji data kecil secara gratis sebelum membuka kapasitas data master penuh.
              </p>
            </div>

            <div className="plans-grid">
              <div className="plan-card">
                <div>
                  <span className="plan-label">Paket Uji Coba Harian</span>
                  <h3 className="panel-title">Gratis (Default)</h3>
                  <p className="plan-price">Rp 0 / hari</p>
                  <ul className="plan-list">
                    <li>Kuota 5 kali eksekusi pipeline setiap hari</li>
                    <li>Pulih otomatis kembali ke 5 kuota pukul 00:00 waktu lokal</li>
                    <li>Mendukung dataset uji hingga 500 APP dan 50 Gardu</li>
                    <li>Ekspor lengkap ke GeoPackage, Shapefile, GeoJSON, dan Excel</li>
                  </ul>
                </div>
                <a className="btn-secondary" href="/assets/geoconnect_ai.zip" download>
                  Unduh &amp; Pakai Gratis
                </a>
              </div>

              <div className="plan-card is-pro">
                <div>
                  <span className="plan-label">Lisensi Penuh Terikat Perangkat</span>
                  <h3 className="panel-title">GeoConnect-AI Pro</h3>
                  <p className="plan-price">Akses Penuh (1 Device)</p>
                  <ul className="plan-list">
                    <li>Eksekusi pipeline tanpa batas kuota harian</li>
                    <li>Membuka pemrosesan data master berskala penuh (&gt; 500 APP / &gt; 50 Gardu)</li>
                    <li>Kode lisensi berubah acak tiap transaksi dan terkunci ke 1 ID perangkat</li>
                    <li>Verifikasi offline di QGIS maupun online melalui endpoint API Next.js</li>
                  </ul>
                </div>
                <div className="action-row">
                  <Link className="btn-primary" href="/bayar">
                    Bayar via Midtrans Sandbox
                  </Link>
                  <Link className="btn-secondary" href="/sukses-bayar">
                    Terbitkan Kode
                  </Link>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* 4. Arsitektur Backend Next.js & Uji API Interaktif */}
        <section id="api" className="band band-surface">
          <div className="container">
            <div className="section-head">
              <h2>Arsitektur Backend Lisensi &amp; Webhook Midtrans</h2>
              <p className="section-desc">
                Dibangun di atas Next.js App Router dan TypeScript dengan paritas kriptografi 100% terhadap modul <code>lisensi.py</code> di plugin QGIS.
              </p>
            </div>

            <div className="api-grid">
              <div className="endpoint-list">
                <div className="endpoint-card">
                  <div className="endpoint-head">
                    <span className="http-method">POST</span>
                    <span className="http-path">/api/midtrans/checkout</span>
                  </div>
                  <p>
                    Membuat sesi transaksi Midtrans Snap API dengan parameter <code>callbacks.finish</code> mengarah langsung ke <code>/sukses-bayar</code> beserta ID perangkat.
                  </p>
                </div>

                <div className="endpoint-card">
                  <div className="endpoint-head">
                    <span className="http-method">POST</span>
                    <span className="http-path">/api/license/generate</span>
                  </div>
                  <p>
                    Menerbitkan kode lisensi dinamis dengan token acak 4-hex per transaksi dan checksum/HMAC yang dikunci pada <code>deviceId</code>.
                  </p>
                </div>

                <div className="endpoint-card">
                  <div className="endpoint-head">
                    <span className="http-method">POST</span>
                    <span className="http-path">/api/license/verify</span>
                  </div>
                  <p>
                    Memvalidasi keaslian checksum/HMAC serta menolak kode apabila ID perangkat pengirim tidak sama dengan perangkat terdaftar.
                  </p>
                </div>

                <div className="endpoint-card">
                  <div className="endpoint-head">
                    <span className="http-method">POST</span>
                    <span className="http-path">/api/midtrans/webhook</span>
                  </div>
                  <p>
                    Menerima notifikasi server-to-server Midtrans dan memverifikasi tanda tangan <code>SHA-512</code> dengan <code>crypto.timingSafeEqual</code>.
                  </p>
                </div>

                <div className="endpoint-card">
                  <div className="endpoint-head">
                    <span className="http-method">GET</span>
                    <span className="http-path">/api/health</span>
                  </div>
                  <p>
                    Pemeriksaan kesehatan layanan dan daftar kapabilitas backend yang aktif.
                  </p>
                </div>
              </div>

              <LicenseVerifier />
            </div>
          </div>
        </section>

        {/* 5. Alur Pemasangan di QGIS */}
        <section className="band">
          <div className="container">
            <div className="section-head">
              <h2>Pemasangan Cepat pada QGIS yang Sudah Ada</h2>
              <p className="section-desc">
                Operator tidak perlu mengunduh ulang installer QGIS penuh; cukup pasang berkas plugin ZIP sebesar ~143 KB.
              </p>
            </div>

            <div className="steps-grid">
              <div className="step-card">
                <span className="step-num">01</span>
                <h3>Unduh Paket Plugin</h3>
                <p>
                  Unduh <code>geoconnect_ai.zip</code> langsung dari portal ini tanpa ekstrak manual.
                </p>
              </div>
              <div className="step-card">
                <span className="step-num">02</span>
                <h3>Pasang dari QGIS</h3>
                <p>
                  Buka <strong>Plugins &gt; Manage and Install Plugins &gt; Install from ZIP</strong> lalu pilih berkas yang diunduh.
                </p>
              </div>
              <div className="step-card">
                <span className="step-num">03</span>
                <h3>Jalankan atau Aktivasi Pro</h3>
                <p>
                  Gunakan 5x/hari secara gratis, atau bayar via Midtrans dan masukkan kode lisensi terikat perangkat.
                </p>
              </div>
            </div>
          </div>
        </section>

        {/* 6. Penutup */}
        <section className="band band-inverse">
          <div className="container closing-inner">
            <div>
              <h2>Siap Menguji Pipeline dan Alur Lisensi?</h2>
              <p>
                Pasang plugin di QGIS 3 atau QGIS 4 dan uji integrasi Midtrans Sandbox bersama backend Next.js ini.
              </p>
            </div>
            <div className="action-row">
              <a className="btn-primary" href="/assets/geoconnect_ai.zip" download>
                Unduh Plugin (.zip)
              </a>
              <Link className="btn-secondary" href="/sukses-bayar">
                Buka Generator Lisensi
              </Link>
            </div>
          </div>
        </section>
      </main>

      <SiteFooter />
    </>
  );
}
