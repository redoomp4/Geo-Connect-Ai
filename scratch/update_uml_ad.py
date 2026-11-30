"""
Inject updated Activity Diagram PUML into the AD pages.
AD diagrams store one plantUmlData per diagram block (1 UO with plantUmlData per AD),
then the visual cells (swimlane, decisions, etc.) are separate UserObjects without plantUmlData.
"""

import html
import json
import xml.etree.ElementTree as ET
import re

with open('UML.drawio.html', 'r', encoding='utf-8') as f:
    content = f.read()

m = re.search(r'data-mxgraph="([^"]+)"', content)
raw_json = html.unescape(m.group(1))
data_obj = json.loads(raw_json)
raw_xml = data_obj.get('xml', '')
root = ET.fromstring(raw_xml)

diagrams = root.findall('diagram')

AD_UPDATES = {}

AD_UPDATES["UC-02"] = """@startuml
title Activity Diagram UC-02 - Memilih Layer Sumber dan Filter Kode Gardu

|Operator PLN|
start
:Membuka dialog GeoConnect-AI;
:Memasukkan Kode Gardu (opsional);

|GeoConnect-AI|
if (Kode Gardu diisi?) then (YA)
    :Auto-select 5 Layer berbasis Kode;
    :Menampilkan Layer yang Cocok;
else (TIDAK)
    :Menampilkan semua Layer di Project;
endif

|Operator PLN|
:Memilih Layer Gardu (GARDU_DISTRIBUSI);
:Memilih Layer APP (kWh Meter);
:Memilih Layer Tiang TR (Opsional);
:Memilih Layer JTR (Jaringan Tegangan Rendah);
:Memilih Layer SLTR (Opsional);
:Memilih Sumber Data;

|GeoConnect-AI|
:Memeriksa Tipe Geometri Layer;

if (Geometri Valid?) then (YA)
    :Menyimpan Pilihan Layer;
    :Menampilkan Status Layer Siap;
else (TIDAK)
    :Menampilkan Peringatan Tipe Geometri;

    |Operator PLN|
    :Memilih Layer yang Benar;

    |GeoConnect-AI|
    :Memeriksa Ulang Geometri;
endif

|Operator PLN|
:Melihat Status Layer Terpilih;
stop
@enduml"""

AD_UPDATES["UC-03"] = """@startuml
title Activity Diagram UC-03 - Mengatur Toleransi Jarak dan CRS Kerja

|Operator PLN|
start
:Membuka Bagian Pengaturan Toleransi;
:Memasukkan Toleransi JTR->Gardu (default: 50.0 m);
:Memasukkan Toleransi Dangling Line (default: 8.0 m);
:Memasukkan Toleransi Coverage APP (default: 0.5 m);
:Memasukkan Jarak Maks Usulan SLTR (default: 50.0 m);
:Memilih CRS Kerja (Auto / UTM Zone terdekat);

|GeoConnect-AI|
:Memvalidasi Nilai Toleransi;

if (Ada Nilai Negatif / Nol?) then (YA)
    :Menampilkan Peringatan Nilai;

    |Operator PLN|
    :Memperbaiki Nilai Toleransi;

    |GeoConnect-AI|
    :Memvalidasi Ulang;
else (TIDAK)
    :Menyimpan Semua Nilai Toleransi;
    :Siap Digunakan pada Proses;
endif

stop
@enduml"""

AD_UPDATES["UC-08"] = """@startuml
title Activity Diagram UC-08 - Auto-Snapping JTR ke Gardu

|GeoConnect-AI|
start
:Memuat Data Gardu (koordinat, kode multi-kolom);
:Membangun Spatial Index Gardu;
:Mengambil Semua Endpoint JTR;

repeat
    :Ambil satu Endpoint JTR;
    :Cari Gardu Terdekat via Spatial Index;

    if (Jarak <= Toleransi 50.0 m?) then (YA)
        :Periksa Kecocokan Kode Gardu (Regex Multi-Kolom);

        if (Kode Cocok atau Tanpa Filter?) then (YA)
            if (Segmen JTR < 25m (Anti-Collapse)?) then (YA)
                if (Kedua Ujung = Gardu Sama?) then (YA)
                    :Snap HANYA ujung terdekat;
                else (TIDAK)
                    :Snap kedua ujung ke Gardu masing-masing;
                endif
            else (TIDAK)
                :Geser Endpoint ke Koordinat Gardu;
            endif
            :Tandai STATUS = SNAPPED;
            :Sisipkan T-Junction pada badan JTR;
        else (TIDAK)
            :Tandai STATUS = UTUH (kode tidak cocok);
        endif
    else (TIDAK)
        :Tandai STATUS = UTUH (jarak jauh);
    endif
repeat while (masih ada Endpoint JTR?)

:Mencatat Statistik Snapping;
stop
@enduml"""

AD_UPDATES["UC-09"] = """@startuml
title Activity Diagram UC-09 - Mendeteksi Dangling Line

|GeoConnect-AI|
start
:Membaca Semua Endpoint Jaringan JTR;
:Membangun Graf Koneksi Simpul;

repeat
    :Periksa Derajat Simpul Endpoint;

    if (Derajat Simpul = 1?) then (YA)
        :Cek Atribut METODE Fitur;

        if (METODE = SAMBUNG_TIANG atau GARIS_BARU_GARDU?) then (YA)
            :Abaikan - Bukan Dangling;
        else (TIDAK)
            :Hitung Jarak ke JTR Terdekat;

            if (Jarak <= Toleransi Dangling?) then (YA)
                :Tandai sebagai Dangling Line Valid;
            else (TIDAK)
                :Abaikan - Terlalu Jauh;
            endif
        endif
    else (TIDAK)
        :Simpul Terhubung Normal;
    endif
repeat while (masih ada Endpoint?)

:Mencatat Jumlah Dangling Line Valid;
stop
@enduml"""

AD_UPDATES["UC-10"] = """@startuml
title Activity Diagram UC-10 - Menyambungkan Dangling Line ke JTR

|GeoConnect-AI|
start
:Ambil Daftar Dangling Line Valid;

repeat
    :Ambil satu Endpoint Dangling;
    :Cari Segmen JTR/SLTR Terdekat;
    :Hitung Titik Proyeksi Tegak Lurus pada Badan Segmen;
    :Periksa Jarak Proyeksi vs Toleransi;

    if (Dalam Toleransi?) then (YA)
        :Buat Garis Penyambung (Endpoint -> Titik Proyeksi);
        :Sisipkan T-Junction pada Badan Segmen JTR;
        :Tandai Metode = DANGLING_TERSAMBUNG;
    else (TIDAK)
        :Catat sebagai Dangling Tidak Terjangkau;
    endif
repeat while (masih ada Dangling?)

:Mencatat Statistik Penyambungan;
stop
@enduml"""

AD_UPDATES["UC-13"] = """@startuml
title Activity Diagram UC-13 - Membuat SLTR Berantai Usulan

|GeoConnect-AI|
start
:Ambil Daftar APP Anomali (belum terhubung);

if (Ada Layer Tiang TR?) then (YA)
    :Gunakan Mode SLTR Berantai;
    :Bangun Spatial Index Tiang TR;

    repeat
        :Ambil satu APP Anomali;
        :Cari Tiang TR Terdekat pada Jaringan Aktif;

        if (Tiang ditemukan dan <= Jarak Maks?) then (YA)
            if (Kapasitas Tiang Tersedia (maks 5)?) then (YA)
                :Buat Garis SLTR APP -> Tiang;
                :Tambah Counter Kapasitas Tiang;
                :Tandai STATUS = USULAN;
                :Sisipkan T-Junction ke Jaringan;
            else (TIDAK)
                :Cari Tiang Berikutnya;
            endif
        else (TIDAK)
            :Buat SLTR Langsung ke JTR Aktif;
            :Tandai STATUS = USULAN;
        endif
    repeat while (masih ada APP Anomali?)
else (TIDAK)
    :Gunakan Mode Langsung ke JTR;
    :Buat Garis SLTR APP -> Titik JTR Terdekat;
endif

:Mencatat Statistik SLTR Usulan;
stop
@enduml"""

AD_UPDATES["UC-14"] = """@startuml
title Activity Diagram UC-14 - Memberikan Styling Visual Tematik

|GeoConnect-AI|
start
:Memeriksa Status setiap Fitur;

|QGIS|
:Terapkan Styling Gardu: Segitiga Kerucut Biru;
:Terapkan Styling Tiang TR: Titik Hitam Sederhana;
:Terapkan Styling APP Normal: Titik Hijau;
:Terapkan Styling APP Anomali: Titik Merah Besar;
:Terapkan Styling JTR SNAPPED: Garis Neon Mint;
:Terapkan Styling JTR UTUH: Garis Sian Elektrik;
:Terapkan Styling SLTR ASLI: Garis Hijau Hutan Solid;
:Terapkan Styling SLTR USULAN: Garis Merah Bata Putus-Putus;
:Terapkan Styling Dangling: Garis Ungu Dash;
:Memperbarui Tampilan Layer;
stop
@enduml"""

AD_UPDATES["UC-15"] = """@startuml
title Activity Diagram UC-15 - Menampilkan Layer Hasil Terpadu

|GeoConnect-AI|
start
:Siapkan Segmen JTR Snapped dan Utuh;
:Siapkan Sambungan Dangling Valid;
:Siapkan SLTR Asli dan Usulan;
:Gabungkan ke 1 Layer Terpadu (JTR dan SLTR Terpadu);
:Sisipkan T-Junction di Titik Percabangan;
:Siapkan Layer Tiang TR Hasil;
:Siapkan Layer Gardu Distribusi;
:Siapkan Layer APP Anomali;

|QGIS|
:Muat Semua 4 Layer ke Project;
:Tampilkan pada Kanvas QGIS;

|Operator PLN|
:Memeriksa Hasil Secara Visual;

if (Hasil Sudah Benar?) then (YA)
    :Lanjut ke Ekspor;
else (TIDAK)
    :Sesuaikan Parameter;
    :Jalankan Ulang Proses;
endif

stop
@enduml"""

AD_UPDATES["UC-16"] = """@startuml
title Activity Diagram UC-16 - Membentuk Layer Group Hasil

|GeoConnect-AI|
start

if (Layer JTR dan SLTR Terpadu Tersedia?) then (YA)
    :Buat Layer Group Mode Terpadu;
    :Tambahkan Layer APP Anomali;
    :Tambahkan Layer Tiang TR;
    :Tambahkan Layer Gardu Distribusi;
    :Tambahkan Layer JTR dan SLTR Terpadu;
else (TIDAK)
    :Buat Layer Group Mode Klasik;
    :Tambahkan Semua Layer Hasil Terpisah;
endif

|QGIS|
:Susun Urutan Layer;
:Pindahkan Group ke Posisi Teratas;
:Render Semua Layer;

|Operator PLN|
:Melihat Layer Group di Panel Layers;
stop
@enduml"""

AD_UPDATES["UC-20"] = """@startuml
title Activity Diagram UC-20 - Menjalankan Seluruh Proses Otomatis

|Operator PLN|
start
:Menekan tombol "Proses Otomatis";

|GeoConnect-AI|
:Membaca Data Gardu, APP, Tiang TR, JTR dan SLTR;

|Database PLN|
:Menyediakan data jaringan;

|GeoConnect-AI|
:Mengambil data jaringan;
:Melakukan validasi data;

if (Data valid?) then (YA)
    :Membentuk graf jaringan JTR/SLTR;
    :Mengidentifikasi connected components;
    :Melakukan Auto-Snapping JTR ke Gardu;
    :Mendeteksi Dangling Line (Filter SAMBUNG_TIANG);

    if (Dangling line ditemukan?) then (YA)
        :Menyambungkan dangling line tegak lurus;
    else (TIDAK)
        :Mencatat tidak ada dangling line;
    endif

    :Mendeteksi anomali APP;
    :Menentukan titik penyambungan APP;
    :Membuat SLTR Berantai Usulan;
    :Menggabungkan JTR dan SLTR ke 1 Layer Terpadu;

    |QGIS|
    :Membuat 4 Layer Hasil;
    :Menerapkan Styling Tematik;
    :Membentuk Layer Group;
    :Memuat layer hasil;

    |GeoConnect-AI|
    :Menghitung ringkasan hasil;

    |Operator PLN|
    :Melihat hasil proses otomatis;

else (TIDAK)
    |Operator PLN|
    :Melihat informasi data bermasalah;
    :Memperbaiki atau memilih data kembali;

    |GeoConnect-AI|
    :Mengambil data kembali;
    :Melakukan validasi ulang;

    if (Data sudah valid?) then (YA)
        :Melanjutkan proses otomatis;
    else (TIDAK)
        :Menghentikan proses;

        |Operator PLN|
        :Melihat status proses;
    endif
endif

stop
@enduml"""

print("AD PUML ready:", list(AD_UPDATES.keys()))

diagrams = root.findall('diagram')
modified_ad = 0

for d_idx, d in enumerate(diagrams):
    d_name = d.attrib.get('name', '')
    # Only process AD pages (index 2,3,8) and all pages
    user_objects = d.findall('.//UserObject')
    for uo in user_objects:
        puml_attr = uo.attrib.get('plantUmlData')
        if not puml_attr:
            continue
        try:
            pdata = json.loads(puml_attr)
        except Exception:
            continue
        ptext = pdata.get('data', '')
        for uc_code, new_puml in AD_UPDATES.items():
            if re.search(rf'title\s+Activity\s+Diagram\s+{re.escape(uc_code)}\b', ptext):
                pdata['data'] = new_puml
                uo.set('plantUmlData', json.dumps(pdata))
                modified_ad += 1
                print(f"  Updated AD {uc_code} in diagram '{d_name}' (d_idx={d_idx})")
                break

print(f"\nTotal AD modifications: {modified_ad}")

# Serialize back
new_xml = ET.tostring(root, encoding='unicode', xml_declaration=False)
data_obj['xml'] = new_xml
new_json_str = json.dumps(data_obj)
new_encoded = html.escape(new_json_str)

new_content = re.sub(
    r'(data-mxgraph=")[^"]+(">)',
    lambda mth: mth.group(1) + new_encoded + mth.group(2),
    content,
    count=1
)

with open('UML.drawio.html', 'w', encoding='utf-8') as f:
    f.write(new_content)

print(f"UML.drawio.html saved with AD updates! File size: {len(new_content):,} bytes")
