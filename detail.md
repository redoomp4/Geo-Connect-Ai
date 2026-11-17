# TUGAS: Bangun plugin QGIS "GeoConnect-AI" (PyQGIS)

## 0. Cara kerja yang saya minta darimu (agent)
1. **Mulai dengan rencana.** Buat implementation plan + task list dulu, baru coding. Kerjakan per milestone (lihat bagian 13), jangan lompat-lompat.
2. **Jangan berhenti untuk bertanya.** Kalau ada hal ambigu, ambil asumsi paling masuk akal, tulis di `ASSUMPTIONS.md`, lalu lanjut.
3. **Cek lingkungan dulu.** Cari instalasi QGIS di mesin ini (mis. `qgis_process`, `python-qgis.bat`/`python-qgis-ltr.bat`, atau path OSGeo4W/macOS/Linux). Jika QGIS tidak ada, tetap tulis kode secermat mungkin, jalankan unit test yang tidak butuh QGIS, dan **tuliskan jujur apa yang belum bisa diverifikasi**. Jangan mengklaim sesuatu sudah teruji kalau belum dijalankan.
4. Setelah tiap milestone: jalankan test, perbaiki yang gagal, baru lanjut.
5. Di akhir, berikan laporan singkat: apa yang selesai, apa yang diverifikasi, apa yang belum, dan cara menginstal.

## 1. Konteks & tujuan
Saya mahasiswa kerja praktik di **PT PLN (Persero) UID Kalimantan Timur dan Utara**. Pengolahan data jaringan tegangan rendah di QGIS masih manual: operator menempelkan ujung garis JTR ke Gardu satu per satu, menyambung garis JTR yang menggantung (dangling line), dan mencari titik APP (kWh meter) yang tidak tersambung jaringan (QGIS Topology Checker hanya mendeteksi, aturan "point not covered by segment", tidak memperbaiki). Data akan dipakai sebagai masukan simulasi aliran daya PSS SINCAL, jadi topologinya harus bersih.

**Tujuan:** plugin QGIS bernama **GeoConnect-AI** yang menjalankan seluruh rangkaian pembersihan dan deteksi dalam **satu klik (one-click action)**, menampilkan hasil sebagai layer baru yang rapi, **tanpa pernah mengubah data asli**. Operator tetap meninjau hasilnya; semua perbaikan berstatus **usulan**.

Objek data:
- **Gardu** (titik): gardu distribusi, acuan snapping JTR.
- **JTR** (garis): Jaringan Tegangan Rendah.
- **SLTR** (garis, opsional): saluran penghubung APP ke jaringan.
- **APP** (titik): kWh meter pelanggan.

Data umumnya berasal dari Excel hasil survei GPS atau File Geodatabase (.gdb), yang dimuat ke QGIS sebagai layer. Plugin bekerja di atas layer yang sudah ada di project.

## 2. Batasan teknis (WAJIB dipatuhi)
- Target **QGIS 3.28 LTR dan 3.34 LTR** (Python 3.9+). Gunakan `from qgis.PyQt...` (bukan import PyQt5 langsung) agar kompatibel antar versi Qt. Hindari API yang sudah deprecated.
- **Dependensi hanya yang sudah bawaan QGIS:** library standar Python, `qgis.core`, `qgis.gui`, `qgis.PyQt`, dan `numpy` (opsional). **Jangan** mewajibkan `networkx`, `shapely`, `geopandas`, `pandas`, `openpyxl`, `scipy`. Pengguna tidak boleh perlu `pip install` apa pun.
- Karena itu, **connected components diimplementasikan sendiri dengan struktur Union-Find (DisjointSet)** di Python murni.
- Semua proses **non-destruktif**: layer sumber tidak boleh berubah (geometri maupun atribut). Hasil selalu ditulis ke layer baru (memory layer), bukan menimpa sumber.
- Out of scope (jangan dibuat): web app, database wajib, machine learning, simulasi aliran daya.
- UI, pesan, komentar, dan docstring dalam **Bahasa Indonesia**. Nama modul/fungsi memakai snake_case dengan nama seperti di bawah (agar sejajar dengan dokumentasi dan tabel test case saya).

## 3. Struktur proyek
```
geoconnect_ai/
├── __init__.py                 # classFactory(iface)
├── metadata.txt                # name=GeoConnect-AI, qgisMinimumVersion=3.28, version=0.1.0, experimental=True, dll
├── geoconnect_ai.py            # class GeoConnectAI: initGui(), unload(), run()
├── icon.png
├── core/
│   ├── __init__.py
│   ├── config.py               # dataclass ToleransiConfig, PipelineConfig
│   ├── crs_utils.py            # pemilihan CRS kerja (meter)
│   ├── validator.py            # validasi_data()
│   ├── graph_builder.py        # DisjointSet, bangun_graf(), cari_connected_components(), tandai_komponen_aktif()
│   ├── nearest.py              # nearest_neighbor()
│   ├── snapping.py             # auto_snap_jtr_ke_gardu()
│   ├── dangling.py             # deteksi_dangling(), sambung_dangling()
│   ├── anomali_app.py          # deteksi_anomali_app()
│   ├── usulan.py               # tentukan_titik_penyambungan_app(), buat_sltr_usulan()
│   ├── styler.py               # styling layer hasil
│   ├── layer_group.py          # kelompokkan_layer()
│   ├── exporter.py             # ekspor ke GeoJSON/Shapefile/GPKG/GDB
│   ├── reporter.py             # ringkasan + laporan Excel
│   └── pipeline.py             # jalankan_pipeline()
├── ui/
│   ├── __init__.py
│   └── dialog.py               # dialog utama
├── tests/
│   ├── test_unit_murni.py      # tanpa QGIS (union-find, kunci node, util)
│   ├── test_integrasi_qgis.py  # butuh QGIS Python
│   └── data_sintetis.py        # generator data uji sintetis
├── tools/
│   ├── buat_data_uji.py        # menulis GeoPackage uji + skenario rusak
│   ├── benchmark.py            # ukur waktu proses 1k/5k/10k APP
│   └── buat_zip.py             # paket zip untuk "Install from ZIP"
├── README.md                   # instalasi + cara pakai (Indonesia)
└── ASSUMPTIONS.md
```

## 4. Keputusan desain (ikuti ini)
**CRS kerja (meter).** Jarak harus dalam meter. Jika CRS layer geografis (derajat), transformasikan ke CRS proyeksi otomatis: UTM zona dari bujur titik tengah extent (`zona = floor((lon+180)/6)+1`; EPSG = 32600+zona untuk lintang utara, 32700+zona untuk lintang selatan; contoh Balikpapan = EPSG:32750). Jika sudah terproyeksi, pakai CRS JTR. Semua layer input ditransformasikan ke CRS kerja (`QgsCoordinateTransform`). Beri opsi override CRS di UI. Layer hasil memakai CRS kerja.

**Operasi pada salinan.** Salin fitur sumber ke struktur internal; layer sumber tidak disentuh. Pecah geometri multipart menjadi single-part dan simpan `fid` asal.

**Aturan batas.** "Memenuhi toleransi" berarti `jarak <= toleransi` (sama dengan toleransi dianggap memenuhi).

**Kunci node.** Titik ujung dibulatkan ke grid `epsilon_node_m` (default 0.05 m) untuk dijadikan kunci node graf, supaya ujung yang "praktis berimpit" dianggap satu node.

**Definisi jaringan aktif.** Komponen terhubung dianggap **aktif** jika mengandung/menyentuh minimal satu Gardu (setelah snapping). Jika tidak ada komponen yang menyentuh Gardu, fallback ke komponen terbesar dan catat peringatan di log. Penyambungan hanya boleh mengarah ke jaringan aktif.

**Dua toleransi untuk APP.** (a) `app_cover_m` (default 0.5): APP dianggap `ADA` jika jaraknya ke garis JTR/SLTR terdekat <= nilai ini, replikasi "point not covered by segment". (b) `app_usulan_maks_m` (default 50): jarak maksimum untuk membuat usulan SLTR; jika lebih jauh, APP tetap `TIDAK ADA` tetapi tanpa usulan dan dicatat.

**Toleransi lain (default, bisa diubah di UI):** `jtr_gardu_m=10.0`, `dangling_m=8.0`.

**Gotcha nearest neighbor.** Untuk fitur garis, `QgsSpatialIndex.nearestNeighbor` bisa memakai jarak bounding box. Ambil k kandidat (k≥8), hitung jarak eksak ke geometri (`QgsGeometry.nearestPoint` / `shortestLine`), lalu pilih minimum. Jika tersedia (`hasattr`), boleh pakai flag `FlagStoreFeatureGeometries`. Tie-break: ID terkecil.

## 5. Spesifikasi modul

**`validator.validasi_data(layer, jenis)`** → `HasilValidasi(valid, bermasalah)`. Periksa: geometri null/kosong, tipe geometri tidak sesuai (Gardu/APP harus titik, JTR/SLTR harus garis), geometri tidak valid, garis panjang nol, duplikat (geometri sama + ID sama), ID kosong. Data bermasalah **dicatat dengan alasan dan dikeluarkan dari proses**, bukan dihapus dari sumber.

**`graph_builder`**
- `DisjointSet` (union-find dengan path compression + union by size).
- `bangun_graf(segmen, gardu, epsilon)`: node = kunci ujung (dan titik Gardu), edge = segmen JTR.
- `cari_connected_components(graf)` → daftar komponen (set node, daftar segmen).
- `tandai_komponen_aktif(graf, gardu)` → set id komponen aktif (aturan di bagian 4).
- Graf dibangun ulang setelah snapping dan setelah penyambungan dangling, karena konektivitas berubah.

**`snapping.auto_snap_jtr_ke_gardu(jtr, gardu, toleransi_m)`**: bangun indeks spasial titik Gardu. Untuk **setiap ujung** tiap segmen JTR, cari Gardu terdekat; jika `jarak <= toleransi`, geser vertex ujung ke koordinat Gardu; jika tidak, biarkan dan catat "tidak ter-snap". Hasil: geometri baru + log per ujung (jarak, Gardu tujuan, status). Sumber tidak diubah.

**`dangling.deteksi_dangling(...)`**: ujung dianggap dangling jika (1) tidak berimpit (dalam epsilon) dengan ujung/vertex segmen JTR lain, (2) tidak terletak di badan segmen lain (dalam epsilon), dan (3) tidak berada di Gardu. Hindari O(n²): pakai indeks spasial dengan pencarian bounding box radius epsilon.

**`dangling.sambung_dangling(dangling, jtr, toleransi_m)`**: untuk tiap ujung dangling, cari segmen JTR **lain** terdekat (kecualikan fitur dirinya sendiri) dalam toleransi. Jika ada, buat **garis penghubung** dari ujung dangling ke titik terdekat pada segmen tetangga (layer baru, status `TERSAMBUNG`). Jika tidak ada, status `TIDAK TERSAMBUNG` dan tetap dicatat. Jika segmen terdekat berada di komponen yang sama, catat di log (kemungkinan membentuk loop), tetapi tetap boleh diusulkan.

**`anomali_app.deteksi_anomali_app(app, jaringan, app_cover_m)`**: untuk tiap APP hitung jarak ke garis terdekat dari gabungan JTR+SLTR. `status = "ADA"` jika jarak <= `app_cover_m`, selain itu `"TIDAK ADA"`. Simpan `JARAK_M` dan ID garis terdekat.

**`usulan.tentukan_titik_penyambungan_app(...)`**: untuk APP `TIDAK ADA`, cari titik terdekat pada **jaringan aktif saja**; jika jarak <= `app_usulan_maks_m`, simpan titik sambung.
**`usulan.buat_sltr_usulan(...)`**: bentuk garis dari APP ke titik sambung, `STATUS="USULAN"`. Tidak menimpa SLTR asli.

**`styler`**: layer APP dengan `QgsCategorizedSymbolRenderer`: `ADA` = titik hijau kecil, `TIDAK ADA` = titik **merah** lebih besar. SLTR usulan = garis oranye putus-putus. Penghubung dangling = garis biru muda putus-putus. Panggil `triggerRepaint()` dan refresh legend.

**`layer_group.kelompokkan_layer`**: buat `QgsLayerTreeGroup` bernama `GeoConnect-AI - Hasil (HH:MM:SS)` di posisi teratas layer tree, berisi sub-layer: `JTR Snapping`, `Penyambungan Dangling`, `APP Anomali`, `SLTR Usulan`. Jangan menghapus group lama milik pengguna.

## 6. Urutan eksekusi pipeline (penting, jangan diubah)
```
Ambil layer → validasi → ubah ke CRS kerja → bangun graf awal →
auto-snapping JTR→Gardu → bangun ulang graf → deteksi dangling →
sambung dangling → bangun ulang graf + tandai komponen aktif →
deteksi anomali APP → titik sambung APP → SLTR usulan →
styling → layer group → ringkasan
```
Alasan urutan: deteksi anomali APP harus dijalankan **setelah** JTR dirapikan, supaya APP yang sebenarnya normal tidak salah ditandai anomali hanya karena JTR di sekitarnya belum menempel. Setiap tahap bisa dimatikan lewat checkbox di UI (tahap yang bergantung pada tahap lain otomatis memakai hasil terbaru atau data asli bila tahap sebelumnya dimatikan).

`jalankan_pipeline(config, progress_cb, cancel_cb) -> HasilPipeline` harus mendukung callback progres (persen + pesan) dan pembatalan di antara tahap/iterasi.

## 7. Layer hasil & atribut (nama field ≤10 karakter agar aman diekspor ke Shapefile)
| Layer | Geometri | Field utama |
|---|---|---|
| JTR Snapping | Garis | `ID_JTR`, `STATUS` (SNAPPED/UTUH), `ID_GARDU`, `JARAK_M` |
| Penyambungan Dangling | Garis | `ID_JTR`, `ID_TARGET`, `JARAK_M`, `STATUS` (TERSAMBUNG/TIDAK) |
| APP Anomali (berisi **semua** APP) | Titik | `ID_APP`, `STATUS` (ADA/TIDAK ADA), `JARAK_M`, `ID_TERDEKAT` |
| SLTR Usulan | Garis | `ID_APP`, `ID_TARGET`, `JARAK_M`, `STATUS`=USULAN |

Jika layer sumber punya field ID, pengguna memilihnya di UI (opsional); fallback ke `fid`.

## 8. UI (dialog di dalam QGIS)
Dialog 2 kolom bergaya form desktop QGIS (abu-abu netral, groupbox, widget native, bukan flat/web). Tata letak:
- **Title bar:** "GeoConnect-AI — Otomatisasi Topologi Jaringan APP-SLTR-JTR-Gardu". Strip info: nama project aktif.
- **Kolom kiri:**
  1. Groupbox **"Pilih Layer Sumber"**: `QgsMapLayerComboBox` untuk APP (titik), JTR (garis), SLTR (garis, opsional), Gardu (titik), difilter berdasarkan tipe geometri; combo field ID opsional; tombol bantu **"Muat dari Excel/CSV..."** (SHOULD: pilih file, petakan kolom X/Y/ID, pilih CRS, buat layer titik lewat `native:createpointslayerfromtable`).
  2. Groupbox **"Pengaturan Toleransi"**: `QDoubleSpinBox` untuk JTR→Gardu (10.0), Dangling (8.0), APP "ADA" (0.5), Jarak maks usulan APP (50.0), satuan meter; pilihan CRS kerja (otomatis/manual).
  3. Groupbox **"Proses yang Dijalankan"**: 5 checkbox (semua aktif): Auto-Snapping JTR ke Gardu; Deteksi & Sambung Dangling Line; Deteksi Anomali APP; Styling Visual APP Anomali; Kelompokkan ke Layer Group.
- **Kolom kanan:** groupbox **"Log Proses"** (`QPlainTextEdit` read-only, latar gelap, font monospace, baris bertimestamp, baris sukses hijau) dan `QProgressBar`. Pratinjau kanvas mini (`QgsMapCanvas`) bersifat COULD; hasil utama tampil di kanvas QGIS.
- **Bar bawah:** teks status (hijau jika sukses, merah jika gagal) + tombol **Jalankan Proses** (primer, biru), **Ekspor Hasil**, **Lihat Laporan**, **Batal/Tutup**.
- Tombol Jalankan dinonaktifkan jika layer wajib belum dipilih. Selama proses, UI tetap responsif (update progress + `QApplication.processEvents()`, atau `QgsTask` jika aman) dan tombol Batal berfungsi.
- Ingat pengaturan terakhir dengan `QgsSettings`.
- Plugin muncul sebagai ikon di toolbar dan menu `Plugins > GeoConnect-AI`.

## 9. Ekspor & laporan
- **Ekspor Hasil:** pengguna memilih format dan lokasi: GeoJSON, Shapefile, GeoPackage, dan **.gdb**. Tulis lewat `QgsVectorFileWriter`. Untuk .gdb, cek saat runtime apakah driver mendukung penulisan (OpenFileGDB tulis butuh GDAL ≥ 3.6); jika tidak, tampilkan pesan jelas dan tawarkan GeoPackage. Pilihan CRS ekspor (default: CRS asli layer JTR).
- **Laporan Excel:** buat tabel non-spasial (ringkasan + detail per APP/JTR/dangling) dan tulis ke `.xlsx` memakai driver OGR `XLSX` via `QgsVectorFileWriter` (tanpa dependensi tambahan). Jika driver tidak tersedia, fallback ke `.csv` dan beri tahu pengguna.
- **Ringkasan** (tampil di log setelah selesai dan masuk laporan): jumlah data diproses, jumlah valid, jumlah bermasalah, ujung JTR ter-snap, dangling terdeteksi, dangling tersambung, APP anomali, SLTR usulan dibuat, APP anomali tanpa usulan, waktu eksekusi.

## 10. Error handling, logging, performa
- Bungkus tiap tahap dengan try/except: kegagalan satu tahap dicatat jelas (log + `QgsMessageBar`), pipeline berhenti dengan rapi, hasil parsial tetap ditampilkan. Plugin **tidak boleh crash** dan tidak boleh membuat QGIS freeze/hang.
- Log ke panel UI **dan** `QgsMessageLog` dengan tag "GeoConnect-AI".
- Tangani kasus tepi: geometri null/multipart/invalid/Z-M, garis panjang nol, CRS berbeda antar layer, layer kosong, toleransi 0, beberapa Gardu berjarak sama, ujung dangling yang dekat banyak segmen, APP tepat di vertex garis, layer sumber sedang dalam mode edit.
- Pastikan **tidak ada kompleksitas O(n²)** pada data besar; gunakan indeks spasial.
- Target performa (ukur dan laporkan angka aktualnya, jangan mengarang): 10.000 APP + 5.000 segmen JTR selesai dalam ≤ 60 detik di laptop biasa. Sediakan `tools/benchmark.py` untuk 1k/5k/10k APP.

## 11. Pengujian
Tidak boleh memakai data nyata PLN (privasi). Buat **data sintetis** di sekitar Balikpapan (EPSG:32750) lewat `tools/buat_data_uji.py` ke satu GeoPackage, berisi Gardu, JTR, APP dengan sengaja disisipi: ujung JTR dekat Gardu (<toleransi), ujung JTR jauh (>toleransi), ujung tepat di batas toleransi, dangling line dalam dan luar toleransi, komponen JTR terisolasi, APP tepat di garis, APP jauh, APP yang paling dekat ke komponen terisolasi (harus tetap diarahkan ke komponen aktif), baris duplikat dan geometri kosong.

Tulis test yang memetakan ke daftar berikut (kombinasi black box + white box):
- Baca Excel/.gdb jadi layer; validasi data kosong/duplikat tersaring dan tercatat.
- Snapping: dalam toleransi (5 m vs 10 m → menempel), di luar (50 m vs 10 m → tidak dipindah), **batas** (10 m vs 10 m → menempel).
- Dangling: ujung 1 koneksi terdeteksi, ujung >1 koneksi tidak; penyambungan dalam toleransi membentuk garis penghubung.
- Anomali APP: menyentuh JTR → `ADA`, tidak → `TIDAK ADA`; usulan terbentuk satu per APP anomali; usulan tidak pernah menuju komponen terisolasi.
- Graf: 2 komponen terpisah → hasil 2 kelompok; graf kosong → tidak error, hasil kosong; `nearest_neighbor` tanpa kandidat → mengembalikan "tidak ditemukan", bukan error.
- Styling: APP `TIDAK ADA` bergaya merah; Layer Group terbentuk dengan 4 sub-layer.
- **Keutuhan data asli:** bandingkan WKT + atribut layer sumber sebelum dan sesudah pipeline → harus identik.
- Ekspor menghasilkan berkas yang bisa dibaca ulang; laporan Excel/CSV terbentuk.
- Benchmark performa.

`test_unit_murni.py` harus bisa jalan tanpa QGIS (`python -m pytest`). `test_integrasi_qgis.py` jalan dengan Python bawaan QGIS (contoh Windows: `"C:\Program Files\QGIS 3.xx\bin\python-qgis-ltr.bat" -m pytest`). Dokumentasikan cara menjalankan keduanya.

## 12. Dokumentasi & packaging
- `README.md` (Indonesia): fungsi plugin, cara instal (Install from ZIP dan salin ke folder plugin), langkah pemakaian dengan contoh nilai toleransi, arti tiap layer hasil dan warna, keterbatasan, troubleshooting (mis. .gdb tidak bisa ditulis).
- `tools/buat_zip.py` menghasilkan `geoconnect_ai.zip` dengan folder `geoconnect_ai/` di dalamnya (tanpa `tests/` dan `__pycache__`), siap untuk Plugins > Manage and Install > Install from ZIP.
- Docstring tiap fungsi publik: tujuan, parameter, keluaran, contoh singkat.

## 13. Milestone & kriteria selesai
- **M0 Scaffold:** plugin termuat di QGIS, ikon + menu + dialog kosong terbuka. 
- **M1 Core dasar:** config, crs_utils, validator, utilitas + test murni hijau.
- **M2 Graf:** union-find, bangun graf, komponen aktif + test.
- **M3 Snapping & nearest neighbor** + test termasuk kasus batas.
- **M4 Dangling:** deteksi + penyambungan + test.
- **M5 Anomali APP & usulan SLTR** + test (usulan hanya ke jaringan aktif).
- **M6 Styler & Layer Group.**
- **M7 Exporter & reporter.**
- **M8 UI penuh + pipeline terhubung** (progress, batal, log, simpan pengaturan).
- **M9 Data uji, benchmark, README, zip, test integrasi.**

**Definition of done:** (1) satu klik menjalankan seluruh pipeline pada data uji sintetis dan menghasilkan 4 layer di dalam 1 Layer Group dengan APP anomali berwarna merah; (2) data sumber terbukti tidak berubah; (3) semua test yang bisa dijalankan hijau; (4) tidak ada dependensi di luar bawaan QGIS; (5) zip terpasang tanpa error; (6) laporan akhir menyebut jujur apa yang belum bisa diverifikasi.