import Link from "next/link";
import { SiteFooter } from "@/components/SiteFooter";
import { SiteHeader } from "@/components/SiteHeader";

const FAQ_ITEMS = [
  {
    q: "Apakah perlu mengunduh ulang aplikasi QGIS untuk memakai plugin ini?",
    a: "Tidak. Jika di komputer sudah terpasang QGIS 3.28 hingga QGIS 4, cukup unduh geoconnect_ai.zip (~143 KB) lalu pasang lewat menu Plugins > Manage and Install Plugins > Install from ZIP tanpa hak Administrator.",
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
    a: "Tidak. Seluruh pipeline GeoConnect-AI bersifat non-destruktif: layer input hanya dibaca dan seluruh hasil perbaikan disimpan sebagai layer baru atau GeoPackage permanen tanpa menimpa file asli.",
  },
  {
    q: "Apakah simulasi pembayaran Midtrans Sandbox memakai uang sungguhan?",
    a: "Tidak. Mode Sandbox Midtrans hanya digunakan untuk simulasi dan demonstrasi menggunakan Virtual Account atau QRIS uji coba, sehingga tidak ada dana sungguhan yang terpotong.",
  },
];

export default function HomePage() {
  return (
    <>
      <SiteHeader />

      <main>
        {/* 1. Pembuka Produk */}
        <section className="band">
          <div className="container hero-grid">
            <div>
              <p className="hero-kicker">Plugin QGIS 3 &amp; QGIS 4 | Topologi Jaringan Listrik</p>
              <h1>Rapikan Jaringan JTR, Kawasan Gardu, dan Jalur SLTR Otomatis</h1>
              <p className="hero-lead">
                GeoConnect-AI mengotomatiskan perbaikan topologi jaringan distribusi listrik berbasis PyQGIS, Union-Find, indeks spasial R-Tree, serta lisensi dinamis 1 perangkat yang terintegrasi dengan Midtrans Sandbox.
              </p>

              <div className="action-row">
                <a className="btn-primary" href="/assets/geoconnect_ai.zip" download>
                  Unduh Plugin QGIS (.zip)
                </a>
                <Link className="btn-secondary" href="/#paket">
                  Lihat Paket Pro
                </Link>
              </div>

              <dl className="fact-strip">
                <div className="fact-item">
                  <dt>Suite Pengujian</dt>
                  <dd>87 Uji Otomatis (0 Gagal)</dd>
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
                Antarmuka GeoConnect-AI di QGIS dengan pratinjau peta Google Maps + layer aktif, log proses real-time, dan kontrol kuota harian.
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
                    APP (kWh meter) terpencil disambungkan secara berantai menuju titik tiang terdekat menggunakan model skor kemiringan, penalti sudut belok, dan bobot jarak yang menyesuaikan kerapatan jaringan secara otomatis.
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
                Operator dapat langsung menguji fitur pada dataset kecil secara gratis sebelum membuka kapasitas data master penuh.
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
                  <span className="plan-label">Sekali Bayar per Perangkat</span>
                  <h3 className="panel-title">GeoConnect-AI Pro</h3>
                  <p className="plan-price">Akses Penuh (1 Device)</p>
                  <ul className="plan-list">
                    <li>Eksekusi pipeline tanpa batas kuota harian</li>
                    <li>Membuka pemrosesan data master berskala penuh (&gt; 500 APP / &gt; 50 Gardu)</li>
                    <li>Kode lisensi berubah acak tiap transaksi dan terkunci ke 1 ID perangkat</li>
                    <li>Pembayaran terhubung langsung ke Midtrans Snap Sandbox</li>
                  </ul>
                </div>
                <div className="action-row">
                  <Link className="btn-primary" href="/#pasang">
                    Aktivasi dari Plugin QGIS
                  </Link>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* 4. Pemasangan Cepat pada QGIS yang Sudah Ada */}
        <section id="pasang" className="band band-surface">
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
                  Unduh <code>geoconnect_ai.zip</code> langsung dari portal ini tanpa perlu mengekstrak arsipnya secara manual.
                </p>
              </div>
              <div className="step-card">
                <span className="step-num">02</span>
                <h3>Pasang dari QGIS</h3>
                <p>
                  Buka <strong>Plugins &gt; Manage and Install Plugins &gt; Install from ZIP</strong> lalu pilih berkas yang baru diunduh.
                </p>
              </div>
              <div className="step-card">
                <span className="step-num">03</span>
                <h3>Jalankan atau Aktivasi Pro</h3>
                <p>
                  Gunakan 5x/hari secara gratis, atau klik <strong>Upgrade Pro</strong> di plugin untuk checkout via Midtrans dan mengaktifkan kode perangkat.
                </p>
              </div>
            </div>
          </div>
        </section>

        {/* 5. Pertanyaan Umum (FAQ) */}
        <section id="faq" className="band">
          <div className="container">
            <div className="section-head">
              <h2>Pertanyaan yang Sering Diajukan</h2>
              <p className="section-desc">
                Jawaban singkat mengenai pemasangan plugin, kuota harian, batas dataset, dan alur lisensi perangkat.
              </p>
            </div>

            <div className="faq-list">
              {FAQ_ITEMS.map((item) => (
                <details key={item.q} className="faq-item">
                  <summary className="faq-question">{item.q}</summary>
                  <p className="faq-answer">{item.a}</p>
                </details>
              ))}
            </div>
          </div>
        </section>

        {/* 6. Penutup */}
        <section className="band band-inverse">
          <div className="container closing-inner">
            <div>
              <h2>Siap Menguji GeoConnect-AI di QGIS Anda?</h2>
              <p>
                Pasang plugin di QGIS 3 atau QGIS 4 dalam hitungan detik, coba 5x gratis setiap hari, atau buka akses Pro untuk data master penuh.
              </p>
            </div>
            <div className="action-row">
              <a className="btn-primary" href="/assets/geoconnect_ai.zip" download>
                Unduh Plugin (.zip)
              </a>
              <Link className="btn-secondary" href="/#pasang">
                Cara Pasang di QGIS
              </Link>
            </div>
          </div>
        </section>
      </main>

      <SiteFooter />
    </>
  );
}
