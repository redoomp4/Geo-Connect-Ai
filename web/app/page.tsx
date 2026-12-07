import Link from "next/link";
import { Reveal } from "@/components/Reveal";
import { SiteFooter } from "@/components/SiteFooter";
import { SiteHeader } from "@/components/SiteHeader";

const FAQ_ITEMS = [
  {
    q: "Apakah perlu mengunduh ulang aplikasi QGIS untuk memakai plugin ini?",
    a: "Jika di komputer sudah terpasang QGIS 3.28 hingga QGIS 4, tidak perlu install ulang. Jika belum memiliki QGIS sama sekali, unduh terlebih dahulu dari situs resmi qgis.org/download, lalu pasang geoconnect_ai.zip (~143 KB) lewat Plugins > Manage and Install Plugins > Install from ZIP.",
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
            <div className="hero-enter">
              <h1>Sambung JTR ke Gardu dan SLTR ke Pelanggan dalam Satu Klik</h1>
              <p className="hero-lead">
                Berhenti merapikan ujung garis putus-putus dan mengecek titik pelanggan satu per satu secara manual. Pasang file ZIP ringan ini langsung di QGIS yang sudah ada, bersihkan topologi per gardu dalam hitungan detik, lalu simpan hasilnya tanpa mengubah data asli.
              </p>

              <div className="action-row">
                <a className="btn-primary" href="/assets/geoconnect_ai.zip" download>
                  Unduh Plugin (.zip)
                </a>
                <Link className="btn-secondary" href="/#pasang">
                  Lihat Cara Pasang
                </Link>
              </div>

              <dl className="fact-strip">
                <div className="fact-item">
                  <dt>Pemasangan Praktis</dt>
                  <dd>Pasang ZIP ~143 KB di QGIS</dd>
                </div>
                <div className="fact-item">
                  <dt>Data Tetap Aman</dt>
                  <dd>File asli tidak berubah</dd>
                </div>
                <div className="fact-item">
                  <dt>Langsung Dicoba</dt>
                  <dd>Gratis 5x proses tiap hari</dd>
                </div>
              </dl>
            </div>

            <div className="media-frame hero-enter">
              <img
                src="/assets/geoconnect-ai-ui-mockup.png?v=2"
                alt="Tampilan dialog GeoConnect-AI di QGIS bersama peta pratinjau dan log proses"
                width={1470}
                height={975}
              />
              <div className="media-caption">
                Pilih layer gardu hingga APP di sebelah kiri, pantau peta jaringan di kanan, lalu ekspor hasil bersihnya ke GeoPackage atau Excel.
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
                    <h3>Ujung JTR Menempel Presisi ke Gardu Tanpa Sudut V</h3>
                    <p>
                      Garis JTR yang hampir menyentuh gardu ditarik lurus ke titik simpulnya tanpa menarik bagian jalan di belakangnya, dan jalur yang terputus disambungkan kembali tanpa membuat belokan patah.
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
                    <h3>Aset Wilayah Tetangga Tidak Lagi Ikut Terbawa</h3>
                    <p>
                      Pada file proyek gabungan yang memuat banyak gardu, fitur yang berada di luar kawasan fisik gardu tujuan disaring keluar dan dikelompokkan rapi ke dalam Layer Group masing-masing.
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
                    <h3>Pelanggan Terpencil Tersambung Rapi Mengikuti Arah Tiang</h3>
                    <p>
                      Titik kWh meter yang masih merah otomatis dicarikan rute SLTR menuju tiang terdekat secara berantai, menghindari garis menyilang dan langsung menandai pelanggan yang berhasil tersambung hijau.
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
                    <span className="plan-label">Pemakaian Harian</span>
                    <h3 className="panel-title">Gratis (Default)</h3>
                    <p className="plan-price">Rp 0 / hari</p>
                    <ul className="plan-list">
                      <li>Kuota 5 kali proses setiap hari</li>
                      <li>Pulih kembali menjadi 5/5 setiap pukul 00:00</li>
                      <li>Cocok untuk uji per gardu hingga 500 APP dan 50 Gardu</li>
                      <li>Ekspor ke GeoPackage, Shapefile, GeoJSON, dan Excel</li>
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
                    <span className="plan-label">Sekali Bayar per Perangkat</span>
                    <h3 className="panel-title">GeoConnect-AI Pro</h3>
                    <p className="plan-price">Akses Penuh (1 Device)</p>
                    <ul className="plan-list">
                      <li>Proses berulang kali tanpa batas kuota harian</li>
                      <li>Bebas memproses data master besar (&gt; 500 APP / &gt; 50 Gardu)</li>
                      <li>Kode lisensi unik per transaksi dan terikat pada 1 ID perangkat</li>
                      <li>Pembayaran langsung dari dialog plugin lewat Midtrans Sandbox</li>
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
                    situs resmi QGIS (qgis.org/download)
                  </a>
                  . Jika sudah terpasang, lanjutkan pemasangan plugin di bawah ini.
                </p>
              </div>
            </Reveal>

            <div className="steps-grid">
              <Reveal className="reveal-fill">
                <div className="step-card">
                  <span className="step-num">01</span>
                  <h3>Siapkan QGIS &amp; Unduh ZIP</h3>
                  <p>
                    Pastikan QGIS 3.28 hingga QGIS 4 sudah terpasang, lalu unduh <code>geoconnect_ai.zip</code> tanpa mengekstrak isinya.
                  </p>
                </div>
              </Reveal>
              <Reveal delayMs={70} className="reveal-fill">
                <div className="step-card">
                  <span className="step-num">02</span>
                  <h3>Install dari Menu QGIS</h3>
                  <p>
                    Buka <strong>Plugins &gt; Manage and Install Plugins &gt; Install from ZIP</strong> lalu pilih berkas yang baru diunduh.
                  </p>
                </div>
              </Reveal>
              <Reveal delayMs={140} className="reveal-fill">
                <div className="step-card">
                  <span className="step-num">03</span>
                  <h3>Pilih Layer &amp; Jalankan</h3>
                  <p>
                    Buka ikon GeoConnect-AI di toolbar, ketik kode gardu atau pilih layer aktif, lalu klik <strong>Jalankan Proses</strong>.
                  </p>
                </div>
              </Reveal>
            </div>
          </div>
        </section>

        {/* 5. Pertanyaan Umum (FAQ) */}
        <section id="faq" className="band">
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
                    Unduh file ZIP pluginnya, pasang di QGIS yang sudah ada, dan uji langsung hasilnya pada layer jaringan Anda.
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
            </Reveal>
          </div>
        </section>
      </main>

      <SiteFooter />
    </>
  );
}
