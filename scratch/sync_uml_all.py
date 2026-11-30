"""Sinkronisasi penuh seluruh diagram di UML.drawio.html (visual label/value + plantUmlData)
agar 100% sesuai dengan GeoConnect-AI v0.3.0:
- Tidak ada fitur Deteksi/Penyambungan Dangling Line
- 5 Layer input: Gardu, APP, Tiang TR, JTR, SLTR (+ Filter Kode Gardu)
- 3 Parameter toleransi: JTR->Gardu (50m), APP Cover (0.5m), Maks Usulan SLTR (50m) + CRS Kerja
- Output 5 Layer di grup <Master>_done:
  3 Titik (APP Anomali, Tiang TR, Gardu Distribusi) + 2 Garis (SLTR Terbaru, JTR Terbaru)
- Sinkronisasi T-junction antara SLTR Terbaru dan JTR Terbaru serta proteksi anti-collapse JTR
- Simbol Tematik: Gardu (Segitiga Kerucut Biru), Tiang TR (Titik Hitam), APP (Hijau/Merah)
"""

import html
import json
import re
import xml.etree.ElementTree as ET

with open("UML.drawio.html", "r", encoding="utf-8") as f:
    content = f.read()

m = re.search(r'data-mxgraph="([^"]+)"', content)
if not m:
    raise RuntimeError("data-mxgraph tidak ditemukan")

data_obj = json.loads(html.unescape(m.group(1)))
root = ET.fromstring(data_obj["xml"])

# =====================================================================
# 1. PEMETAAN PENGGANTIAN TEKS VISUAL (label & value) SECARA GLOBAL/PER-KONTEN
# =====================================================================
# Urutan sangat penting: frasa panjang terlebih dahulu!
REPLACEMENTS = [
    # Judul & Nama Layer / Fitur Utama
    ("UC-02\nMemilih Layer APP, SLTR dan Gardu", "UC-02\nMemilih Layer Gardu, APP, Tiang, JTR dan SLTR"),
    ("UC-02\\nMemilih Layer APP, SLTR dan Gardu", "UC-02\\nMemilih Layer Gardu, APP, Tiang, JTR dan SLTR"),
    ("Activity Diagram UC-02 - Memilih Layer APP, SLTR dan Gardu", "Activity Diagram UC-02 - Memilih Layer Gardu, APP, Tiang, JTR dan SLTR"),
    ("Activity Diagram UC-03 - Mengatur Toleransi Jarak", "Activity Diagram UC-03 - Mengatur Toleransi Jarak dan CRS Kerja"),
    ("UC-06\nMembentuk Graf Jaringan SLTR", "UC-06\nMembentuk Graf Jaringan JTR/SLTR"),
    ("UC-06\\nMembentuk Graf Jaringan SLTR", "UC-06\\nMembentuk Graf Jaringan JTR/SLTR"),
    ("Activity Diagram UC-06 - Membentuk Graf Jaringan SLTR", "Activity Diagram UC-06 - Membentuk Graf Jaringan JTR dan SLTR"),
    ("UC-08\nAuto-Snapping JTR ke Gardu", "UC-08\nAuto-Snapping JTR Terbaru ke Gardu (Anti-Collapse)"),
    ("UC-08\\nAuto-Snapping JTR ke Gardu", "UC-08\\nAuto-Snapping JTR Terbaru ke Gardu (Anti-Collapse)"),

    # UC-09 -> Pemetaan Tiang TR & Komponen Aktif (menggantikan Dangling Detection)
    ("Mendeteksi<br>Dangling Line", "Memetakan Tiang TR<br>dan Jaringan Aktif"),
    ("Menyambungkan<br>Dangling Line", "Sinkronisasi T-Junction<br>SLTR & JTR Terbaru"),
    ("Mendeteksi\\nDangling Line", "Memetakan Tiang TR\\ndan Jaringan Aktif"),
    ("Menyambungkan\\nDangling Line", "Sinkronisasi T-Junction\\nSLTR & JTR Terbaru"),
    ("UC-09\nMendeteksi Dangling Line", "UC-09\nPemetaan Tiang TR dan Jaringan Aktif"),
    ("UC-09\\nMendeteksi Dangling Line", "UC-09\\nPemetaan Tiang TR dan Jaringan Aktif"),
    ("Activity Diagram UC-09 - Mendeteksi Dangling Line", "Activity Diagram UC-09 - Pemetaan Tiang TR dan Jaringan Aktif"),
    ("Mengidentifikasi Dangling Line", "Memetakan Titik Tiang TR"),
    ("Mencatat Posisi Dangling Line", "Menghubungkan Tiang ke Jaringan Aktif"),
    ("Menyimpan Daftar Dangling Line", "Menyimpan Peta Jaringan Aktif"),
    ("Mendeteksi Dangling Line", "Memetakan Tiang TR ke Jaringan Aktif"),
    ("Ditemukan dangling line?", "Tersedia Layer Tiang TR?"),
    ("Mengidentifikasi posisi dangling", "Memetakan koordinat Tiang TR"),
    ("Mencatat posisi dangling", "Menghubungkan Tiang TR ke JTR terdekat"),
    ("Mencari jaringan di sekitar dangling", "Membangun Spatial Index Tiang TR"),
    ("Menyimpan daftar dangling", "Menyimpan indeks jaringan aktif"),
    ("Mencatat tidak terdapat dangling line", "Gunakan proyeksi langsung ke JTR Aktif"),
    ("Menjalankan deteksi dangling line", "Menjalankan pemetaan Tiang TR & jaringan aktif"),
    ("Melihat hasil deteksi dangling line", "Melihat status keterhubungan Tiang TR"),
    ("Tandai sebagai dangling line", "Tandai Tiang TR pada jaringan aktif"),
    ("Menampilkan daftar dangling line", "Menampilkan peta Tiang TR & komponen aktif"),
    ("Dangling line ditemukan?", "Tersedia Tiang TR / SLTR eksisting?"),
    ("Mendeteksi dangling line", "Memetakan Tiang TR & komponen aktif"),
    ("Mencatat tidak ada dangling line", "Gunakan mode langsung ke JTR aktif"),

    # UC-10 -> Sinkronisasi T-Junction SLTR Terbaru & JTR Terbaru (menggantikan Penyambungan Dangling)
    ("UC-10\nMenyambungkan Dangling Line ke JTR/SLTR", "UC-10\nSinkronisasi T-Junction SLTR Terbaru & JTR Terbaru"),
    ("UC-10\\nMenyambungkan Dangling Line ke JTR/SLTR", "UC-10\\nSinkronisasi T-Junction SLTR Terbaru & JTR Terbaru"),
    ("UC-10\nMenyambungkan Dangling Line", "UC-10\nSinkronisasi T-Junction SLTR & JTR Terbaru"),
    ("UC-10\\nMenyambungkan Dangling Line", "UC-10\\nSinkronisasi T-Junction SLTR & JTR Terbaru"),
    ("Activity Diagram UC-10 - Menyambungkan Dangling Line ke JTR", "Activity Diagram UC-10 - Sinkronisasi T-Junction SLTR Terbaru & JTR Terbaru"),
    ("Menerima Data Dangling Line", "Menerima Layer SLTR Terbaru & JTR Terbaru"),
    ("Membaca Titik Dangling", "Membaca Ujung Pangkal SLTR Terbaru"),
    ("Menyambungkan Dangling Line", "Sinkronisasi T-Junction SLTR & JTR"),
    ("Mengambil daftar dangling", "Mengambil fitur SLTR Terbaru"),
    ("Cari dangling berikutnya", "Ambil segmen SLTR berikutnya"),
    ("Menghitung jarak dangling ke jaringan", "Menghitung jarak ujung SLTR ke badan JTR"),
    ("Masih ada dangling line?", "Masih ada segmen SLTR?"),
    ("Menjalankan penyambungan dangling line", "Menjalankan sinkronisasi T-junction SLTR-JTR"),
    ("Mencatat dangling tidak memenuhi toleransi", "Sisipkan vertex T-junction di badan JTR"),
    ("Melihat hasil penyambungan dangling line", "Memastikan topologi JTR & SLTR tersambung utuh"),
    ("[Untuk setiap dangling line]", "[Untuk setiap segmen SLTR Terbaru]"),
    ("Catat dangling line tidak tersambung", "Pertahankan koordinat APP tujuan"),
    ("Menampilkan hasil penyambungan dangling line", "Menampilkan jumlah titik T-junction tersinkron"),
    ("Menyambungkan dangling line", "Menyinkronkan T-junction SLTR ke JTR Terbaru"),
    ("Deteksi & sambungkan dangling line", "Sinkronisasi T-junction SLTR & JTR Terbaru"),
    ("Penyambungan dangling line", "Sinkronisasi T-junction SLTR-JTR"),
    ("Deteksi dangling line", "Pemetaan Tiang TR & Proteksi Anti-Collapse"),

    # UC-02 / UC-03 / Layer / Toleransi / CRS
    ("Memilih Layer SLTR/JTR", "Memilih Layer JTR, SLTR, Tiang TR"),
    ("Memilih layer SLTR/JTR", "Memilih layer JTR, SLTR & Tiang TR"),
    ("Memilih layer APP, JTR/SLTR, dan Gardu", "Memilih layer Gardu, APP, Tiang TR, JTR & SLTR"),
    ("Mengirim daftar layer (APP, JTR/SLTR, Gardu)", "Mengirim daftar layer (Gardu, APP, Tiang, JTR, SLTR)"),
    ("Membaca Data APP, SLTR/JTR dan Gardu", "Membaca Data Gardu, APP, Tiang TR, JTR & SLTR"),
    ("Meminta data Gardu, APP, JTR dan SLTR", "Meminta data Gardu, APP, Tiang TR, JTR dan SLTR"),
    ("Meminta data Gardu/APP/JTR/SLTR", "Meminta data Gardu/APP/Tiang/JTR/SLTR"),
    ("Data Gardu, APP, JTR, SLTR", "Data Gardu, APP, Tiang TR, JTR, SLTR"),
    ("Memasukkan Toleransi Penyambungan JTR", "Memasukkan Jarak Maks Usulan SLTR (50m) & Cover APP"),
    ("Memasukkan toleransi penyambungan JTR", "Memasukkan jarak maks usulan SLTR & CRS Kerja"),
    ("Memasukkan Toleransi JTR-Gardu", "Memasukkan Toleransi JTR-Gardu (default 50m)"),
    ("Memasukkan toleransi JTR-Gardu", "Memasukkan toleransi JTR-Gardu (default 50m)"),
    ("Memasukkan nilai toleransi (JTR-Gardu, penyambungan, APP-JTR)", "Memasukkan nilai toleransi (JTR-Gardu 50m, Cover APP, Usulan SLTR)"),

    # UC-13 / SLTR Final & Berantai Bercabang Pola Master + AI/ML
    ("Activity Diagram UC-13 - Membuat Geometri SLTR Usulan", "Activity Diagram UC-13 - Membuat SLTR Final (Bercabang Pola Master + AI ML)"),
    ("UC-13\nMembuat SLTR Terbaru (Berantai 1-In 1-Out)", "UC-13\nMembuat SLTR Final (Bercabang Pola Master + AI ML)"),
    ("UC-13\\nMembuat SLTR Terbaru (Berantai 1-In 1-Out)", "UC-13\\nMembuat SLTR Final (Bercabang Pola Master + AI ML)"),
    ("UC-13\nMembuat Geometri SLTR Usulan", "UC-13\nMembuat SLTR Final (Bercabang Pola Master + AI ML)"),
    ("UC-13\\nMembuat Geometri SLTR Usulan", "UC-13\\nMembuat SLTR Final (Bercabang Pola Master + AI ML)"),
    ("Menghitung Panjang SLTR Usulan", "Prediksi Sambungan AI/ML & Rute Bercabang Master"),
    ("Menyimpan Geometri SLTR Usulan", "Menyimpan 1 Layer SLTR Final (1 Simbol Hijau Gelap)"),
    ("Menyelesaikan pembuatan SLTR usulan", "Menyelesaikan SLTR Final (100% APP Hijau Tersambung)"),
    ("Menjalankan pembuatan SLTR usulan", "Menjalankan AI ML Link-Prediction SLTR Final"),
    ("Melihat SLTR usulan", "Melihat Layer SLTR Final & APP Hijau"),
    ("Membuat Geometri SLTR Usulan", "Membuat SLTR Final Bercabang (AI ML Link-Prediction)"),
    ("Membuat geometri SLTR usulan", "Membuat SLTR Final Bercabang & Perbarui APP Jadi Hijau"),
    ("Menentukan styling APP anomali", "Terapkan Simbol APP Hijau (100% Tersambung)"),
    ("Menentukan styling APP normal", "Terapkan 1 Simbol SLTR Final & JTR Final"),
    ("Memberikan Styling Tematik (Gardu Segitiga Biru, Tiang Hitam)", "Styling Tematik (APP Hijau, Tiang Hitam, Gardu Segitiga Biru, SLTR/JTR Final)"),
    ("Menyiapkan layer SLTR usulan", "Menyiapkan 2 layer garis: SLTR Terbaru & JTR Terbaru"),
    ("Memasukkan layer SLTR usulan", "Memasukkan SLTR Terbaru & JTR Terbaru"),
    ("Menampilkan SLTR Usulan", "Menampilkan SLTR Terbaru & JTR Terbaru"),
    ("Menampilkan hasil SLTR usulan", "Menampilkan Layer SLTR Terbaru"),
    ("Pembuatan SLTR usulan", "Pembentukan SLTR Terbaru Berantai"),
    ("Buat garis SLTR usulan", "Buat SLTR Terbaru Berantai & Sinkron T-Junction"),
    ("Menghitung jumlah SLTR usulan", "Menghitung statistik JTR & SLTR Terbaru"),
    ("Menghitung SLTR Usulan", "Menghitung SLTR Terbaru"),
    ("Menghitung Dangling Line", "Menghitung Titik T-Junction"),
    ("Menghitung jumlah dangling line", "Menghitung Tiang TR & T-Junction"),

    # UC-14 / UC-15 / UC-16 / SD-15..19
    ("UC-14\nMemberikan Styling APP Anomali", "UC-14\nMemberikan Styling Tematik PLN"),
    ("UC-14\\nMemberikan Styling APP Anomali", "UC-14\\nMemberikan Styling Tematik PLN"),
    ("Memberikan Styling APP Anomali", "Memberikan Styling Tematik (Gardu Segitiga Biru, Tiang Hitam)"),
    ("Activity Diagram UC-14 - Memberikan Styling APP Anomali", "Activity Diagram UC-14 - Memberikan Styling Tematik PLN"),
    ("Menerapkan styling APP anomali", "Menerapkan styling tematik 5 layer hasil"),
    ("Mengirim layer hasil (snapping, dangling, APP anomali, SLTR usulan)", "Mengirim 5 layer hasil (APP, Tiang, Gardu, SLTR Terbaru, JTR Terbaru)"),
    ('Membuat Layer Group "GeoConnect-AI - Hasil"', 'Membuat Layer Group "<Master>_done" (3 Titik + 2 Garis)'),
    ("Menampilkan ringkasan hasil (jumlah data, anomali, snapping, dangling, SLTR usulan)", "Menampilkan ringkasan hasil (data, JTR Terbaru, APP anomali, SLTR Terbaru)"),

    # DFD
    ("3.1 Auto-Snapping JTR ke Gardu", "3.1 Auto-Snapping JTR Terbaru ke Gardu (Anti-Collapse)"),
    ("3.2 Deteksi Dangling Line", "3.2 Pemetaan Tiang TR & Komponen Aktif"),
    ("3.3 Penyambungan Dangling Line", "3.3 Sinkronisasi T-Junction SLTR Terbaru & JTR Terbaru"),
    ("Hasil anomali APP dan SLTR usulan", "Hasil APP Anomali, Tiang TR & SLTR Terbaru"),
    ("Toleransi penyambungan", "Toleransi Cover APP & Maks SLTR"),
    ("D2 Jaringan Hasil Perbaikan", "D2 SLTR Terbaru & JTR Terbaru"),
    ("JTR hasil snapping", "JTR Terbaru (tersnapping & anti-collapse)"),
    ("Dangling line", "Titik T-junction & Tiang TR"),

    # ERD
    ("DANGLING_LINE", "TIANG_TR"),
    ("id_dangling", "id_tiang"),
    ("titik_dangling", "kode_tiang"),
    ("jarak_jaringan", "kapasitas_app"),
    ("status_dangling", "status_tiang"),
    ("PENYAMBUNGAN_DANGLING", "T_JUNCTION_SINKRON"),
    ("id_penyambungan", "id_sinkron"),
    ("id_jtr_tujuan", "id_jtr"),
    ("status_penyambungan", "status_koneksi"),
    ("SLTR_USULAN", "SLTR_TERBARU"),
    ("SNAPPING_JTR", "JTR_TERBARU"),
]


def apply_replacements(text: str) -> str:
    res = text
    for old, new in REPLACEMENTS:
        if old in res:
            res = res.replace(old, new)
    # Fallback regex untuk sisa kata 'dangling' dengan tag <br> atau \n di tengahnya
    res = re.sub(r'(?i)mendeteksi(?:\s|<br>|\\n)+dangling(?:\s|<br>|\\n)+line', 'Memetakan Tiang TR dan Jaringan Aktif', res)
    res = re.sub(r'(?i)menyambungkan(?:\s|<br>|\\n)+dangling(?:\s|<br>|\\n)+line', 'Sinkronisasi T-Junction SLTR dan JTR Terbaru', res)
    res = re.sub(r'(?i)dangling(?:\s|<br>|\\n)+line', 'T-Junction SLTR-JTR', res)
    res = re.sub(r'(?i)\bdangling\b', 'T-Junction', res)
    res = res.replace("SLTR Terbaru", "SLTR Final").replace("JTR Terbaru", "JTR Final")
    res = res.replace("SLTR_TERBARU", "SLTR_FINAL").replace("JTR_TERBARU", "JTR_FINAL")
    return res


# =====================================================================
# 2. PLANTUML UPDATES UNTUK SD 1-20 DAN UC / AD YANG MASIH PERLU DISINKRONKAN
# =====================================================================
SD_UPDATES = {
    "SD-02": """@startuml
skinparam backgroundColor white
skinparam sequence {
    ArrowColor black
    ActorBorderColor black
    ActorFontColor black
    ActorBackgroundColor white
    LifeLineBorderColor black
    LifeLineBackgroundColor white
    ParticipantBorderColor black
    ParticipantBackgroundColor white
    ParticipantFontColor black
}
actor "Operator PLN" as Op
participant "GeoConnect-AI" as GC
participant "QGIS" as QG

Op -> GC : Membuka panel pemilihan layer & filter kode gardu
activate GC
GC -> QG : Meminta daftar layer pada workspace
activate QG
QG --> GC : Mengirim daftar layer (Gardu, APP, Tiang TR, JTR, SLTR)
deactivate QG
Op -> GC : Memilih 5 layer sumber (atau auto-select via kode gardu)
GC -> GC : Memvalidasi tipe geometri layer
GC --> Op : Menampilkan status kesiapan layer
deactivate GC
@enduml""",
    "SD-03": """@startuml
skinparam backgroundColor white
skinparam sequence {
    ArrowColor black
    ActorBorderColor black
    ActorFontColor black
    ActorBackgroundColor white
    LifeLineBorderColor black
    LifeLineBackgroundColor white
    ParticipantBorderColor black
    ParticipantBackgroundColor white
    ParticipantFontColor black
}
actor "Operator PLN" as Op
participant "GeoConnect-AI" as GC

Op -> GC : Memasukkan toleransi (JTR-Gardu 50m, Cover APP 0.5m, Maks SLTR 50m) & CRS Kerja
activate GC
GC -> GC : Memvalidasi nilai toleransi & zona UTM
GC --> Op : Nilai toleransi dan CRS tersimpan ke QgsSettings
deactivate GC
@enduml""",
    "SD-09": """@startuml
skinparam backgroundColor white
skinparam sequence {
    ArrowColor black
    ActorBorderColor black
    ActorFontColor black
    ActorBackgroundColor white
    LifeLineBorderColor black
    LifeLineBackgroundColor white
    ParticipantBorderColor black
    ParticipantBackgroundColor white
    ParticipantFontColor black
}
actor "Operator PLN" as Op
participant "GeoConnect-AI" as GC

Op -> GC : Memetakan Tiang TR & komponen aktif jaringan
activate GC
GC -> GC : Menelusuri komponen JTR yang terhubung ke Gardu / Tiang TR
GC -> GC : Membangun spatial index jaringan aktif
GC --> Op : Daftar segmen jaringan aktif & posisi Tiang TR siap
deactivate GC
@enduml""",
    "SD-10": """@startuml
skinparam backgroundColor white
skinparam sequence {
    ArrowColor black
    ActorBorderColor black
    ActorFontColor black
    ActorBackgroundColor white
    LifeLineBorderColor black
    LifeLineBackgroundColor white
    ParticipantBorderColor black
    ParticipantBackgroundColor white
    ParticipantFontColor black
}
actor "Operator PLN" as Op
participant "GeoConnect-AI" as GC

Op -> GC : Menjalankan sinkronisasi T-junction SLTR Terbaru & JTR Terbaru
activate GC
GC -> GC : Mencari titik proyeksi pangkal SLTR Terbaru pada badan JTR Terbaru
GC -> GC : Menyisipkan vertex T-junction ke geometri JTR Terbaru
GC --> Op : Menampilkan jumlah titik temu T-junction tersinkron
deactivate GC
@enduml""",
    "SD-15": """@startuml
skinparam backgroundColor white
skinparam sequence {
    ArrowColor black
    ActorBorderColor black
    ActorFontColor black
    ActorBackgroundColor white
    LifeLineBorderColor black
    LifeLineBackgroundColor white
    ParticipantBorderColor black
    ParticipantBackgroundColor white
    ParticipantFontColor black
}
actor "Operator PLN" as Op
participant "GeoConnect-AI" as GC
participant "QGIS" as QG

Op -> GC : Meminta hasil proses ditampilkan
activate GC
GC -> QG : Mengirim 5 layer hasil (APP Anomali, Tiang TR, Gardu Distribusi, SLTR Terbaru, JTR Terbaru)
activate QG
QG -> QG : Memuat ke grup <Master>_done pada kanvas QGIS
QG --> Op : Menampilkan hasil visual pada kanvas
deactivate QG
deactivate GC
@enduml""",
    "SD-20": """@startuml
skinparam backgroundColor white
skinparam sequence {
    ArrowColor black
    ActorBorderColor black
    ActorFontColor black
    ActorBackgroundColor white
    LifeLineBorderColor black
    LifeLineBackgroundColor white
    ParticipantBorderColor black
    ParticipantBackgroundColor white
    ParticipantFontColor black
}
actor "Operator PLN" as Op
participant "GeoConnect-AI" as GC
participant "QGIS" as QG
participant "Database PLN" as DB

Op -> GC : Menjalankan proses otomatis
activate GC
GC -> QG : Mengambil data layer (Excel/GDB/GPKG)
activate QG
QG --> GC : Mengirim data Gardu, APP, Tiang TR, JTR, SLTR
deactivate QG
GC -> GC : Validasi data & proyeksi ke CRS kerja UTM
GC -> GC : Auto-snapping JTR Final ke Gardu (50m) & auto-rapat celah JTR
GC -> GC : Membentuk graf jaringan & identifikasi komponen aktif
GC -> GC : Deteksi awal anomali APP & AI ML Link-Prediction SLTR Final (Bercabang Pola Master)
GC -> GC : Sinkronisasi T-junction SLTR Final & JTR Final + perbarui status APP jadi Hijau
GC -> QG : Terapkan 1 simbol tunggal SLTR Final & JTR Final, APP Hijau, Tiang Hitam, Gardu Segitiga Biru
activate QG
QG --> Op : Menampilkan 5 layer hasil di kanvas QGIS
deactivate QG
GC --> Op : Menampilkan ringkasan hasil proses
deactivate GC
@enduml""",
}

# Ganti juga teks pada UC-09, UC-10, AD-09, AD-10, AD-20 agar plantUmlData konsisten
PUML_SPECIFIC_FIXES = {
    "UC-09": """@startuml
left to right direction
skinparam shadowing false
skinparam actorStyle awesome

actor "GeoConnect-AI" as System

rectangle "UC-09\\nPemetaan Tiang TR dan Jaringan Aktif" {
    usecase "Membaca Koordinat\\nTiang TR (jika ada)" as A1
    usecase "Membangun Spatial Index\\nGardu dan Tiang TR" as A2
    usecase "Menyaring Segmen\\nTerhubung Gardu" as A3
    usecase "Menyertakan Komponen\\nDekat Tiang TR / SLTR" as A4
    usecase "Menandai Jaringan Aktif" as A5
}

System --> A1
System --> A2
System --> A3
System --> A4
System --> A5
@enduml""",
    "UC-10": """@startuml
left to right direction
skinparam shadowing false
skinparam actorStyle awesome

actor "GeoConnect-AI" as System

rectangle "UC-10\\nSinkronisasi T-Junction SLTR Terbaru & JTR Terbaru" {
    usecase "Mengambil Layer\\nJTR Terbaru & SLTR Terbaru" as A1
    usecase "Mencari Segmen JTR\\nTerdekat dari Pangkal SLTR" as A2
    usecase "Menarik Ujung Pangkal SLTR\\nTepat ke Badan JTR" as A3
    usecase "Menyisipkan Vertex T-Junction\\npada Geometri JTR Terbaru" as A4
    usecase "Menyimpan Topologi Tersambung" as A5
}

System --> A1
System --> A2
System --> A3
System --> A4
System --> A5
@enduml""",
    "UC-15": """@startuml
left to right direction
skinparam shadowing false
skinparam actorStyle awesome

actor "Operator PLN" as Operator
actor "QGIS" as QGIS

rectangle "UC-15\\nMenampilkan 5 Layer Hasil (3 Titik + 2 Garis)" {
    usecase "Membuat Layer APP Anomali" as A1
    usecase "Membuat Layer Tiang TR" as A2
    usecase "Membuat Layer Gardu Distribusi" as A3
    usecase "Membuat Layer SLTR Terbaru" as A4
    usecase "Membuat Layer JTR Terbaru" as A5
    usecase "Menampilkan pada Kanvas QGIS" as A6
}

Operator --> A6
QGIS --> A1
QGIS --> A2
QGIS --> A3
QGIS --> A4
QGIS --> A5
QGIS --> A6
@enduml""",
    "UC-16": """@startuml
left to right direction
skinparam shadowing false
skinparam actorStyle awesome

actor "QGIS" as QGIS

rectangle "UC-16\\nMembentuk Layer Group <Master>_done" {
    usecase "Membuat Layer Group\\n<NamaMaster>_done" as A1
    usecase "Memasukkan Layer Titik:\\nAPP Anomali, Tiang TR, Gardu" as A2
    usecase "Memasukkan 2 Layer Garis:\\nSLTR Terbaru & JTR Terbaru" as A3
    usecase "Menempatkan Group\\ndi Posisi Teratas" as A4
}

QGIS --> A1
QGIS --> A2
QGIS --> A3
QGIS --> A4
@enduml""",
    "UC-20": """@startuml
left to right direction
skinparam shadowing false
skinparam actorStyle awesome

actor "Operator PLN" as Operator
actor "GeoConnect-AI" as System

rectangle "UC-20\\nMenjalankan Seluruh Proses Otomatis" {
    usecase "Menekan Tombol Proses Otomatis" as A1
    usecase "Membaca Data Gardu, APP, Tiang TR, JTR, SLTR" as A2
    usecase "Validasi & Proyeksi CRS Kerja UTM" as A3
    usecase "Auto-Snapping JTR Final ke Gardu & Auto-Rapat Celah JTR" as A4
    usecase "Membentuk Graf & Memetakan Jaringan Aktif" as A5
    usecase "AI ML Link-Prediction SLTR Final (Bercabang Pola Master)" as A6
    usecase "Sinkronisasi T-Junction & Pembaruan 100% APP Hijau" as A7
    usecase "Styling 1-Simbol & Membentuk Layer Group (5 Layer)" as A8
    usecase "Menampilkan Ringkasan & Memeriksa Hasil" as A9
}

Operator --> A1
Operator --> A9
System --> A2
System --> A3
System --> A4
System --> A5
System --> A6
System --> A7
System --> A8
System --> A9
@enduml""",
    "AD-09": """@startuml
title Activity Diagram UC-09 - Pemetaan Tiang TR dan Jaringan Aktif

|GeoConnect-AI|
start
:Membaca Koordinat Tiang TR dan Gardu;
:Membangun Spatial Index Referensi Jaringan;
:Menelusuri Connected Components pada Graf JTR;

repeat
    :Ambil satu Komponen Jaringan;
    if (Terhubung langsung ke Gardu?) then (YA)
        :Tandai Komponen sebagai Jaringan Aktif;
    else (TIDAK)
        if (Berada <= 10m dari Tiang TR / SLTR?) then (YA)
            :Sertakan sebagai Jaringan Aktif;
        else (TIDAK)
            :Tandai sebagai Komponen Terisolasi;
        endif
    endif
repeat while (Masih ada Komponen?)

:Menyimpan Daftar Segmen Jaringan Aktif;
stop
@enduml""",
    "AD-10": """@startuml
title Activity Diagram UC-10 - Sinkronisasi T-Junction SLTR Terbaru & JTR Terbaru

|GeoConnect-AI|
start
:Mengambil Layer JTR Terbaru dan SLTR Terbaru;
:Membangun Spatial Index Segmen JTR Terbaru;

repeat
    :Ambil satu Segmen SLTR Terbaru;
    :Periksa Ujung Pangkal terhadap JTR Terdekat;
    if (Jarak ke Badan JTR <= Toleransi Snap?) then (YA)
        :Tarik Ujung SLTR ke Titik Proyeksi JTR;
        :Sisipkan Vertex T-Junction ke Segmen JTR Terbaru;
    else (TIDAK)
        :Pertahankan Geometri SLTR;
    endif
repeat while (Masih ada Segmen SLTR?)

:Simpan Perubahan ke 2 Layer (SLTR Terbaru & JTR Terbaru);
stop
@enduml""",
    "AD-15": """@startuml
title Activity Diagram UC-15 - Menampilkan 5 Layer Hasil

|GeoConnect-AI|
start
:Siapkan 3 Layer Titik (APP Anomali, Tiang TR, Gardu Distribusi);
:Siapkan 2 Layer Garis (SLTR Terbaru, JTR Terbaru);

|QGIS|
:Muat Semua 5 Layer ke Project;
:Tampilkan pada Kanvas QGIS;

|Operator PLN|
:Memeriksa Hasil Secara Visual;
stop
@enduml""",
    "AD-16": """@startuml
title Activity Diagram UC-16 - Membentuk Layer Group Hasil

|GeoConnect-AI|
start
:Tentukan Nama Master dari Layer Sumber;
:Buat Grup <NamaMaster>_done;
:Tambahkan Layer APP Anomali, Tiang TR, Gardu Distribusi;
:Tambahkan Layer SLTR Terbaru dan JTR Terbaru;

|QGIS|
:Tempatkan Grup di Posisi Teratas Layer Panel;
:Render Semua Layer;
stop
@enduml""",
    "AD-20": """@startuml
title Activity Diagram UC-20 - Menjalankan Seluruh Proses Otomatis

|Operator PLN|
start
:Menekan tombol "Jalankan Proses";

|GeoConnect-AI|
:Membaca Data Gardu, APP, Tiang TR, JTR dan SLTR;
:Validasi Data & Proyeksi ke CRS Kerja UTM;

if (Data valid?) then (YA)
    :Auto-Snapping JTR Final ke Gardu & Auto-Rapat Celah JTR;
    :Membentuk Graf & Memetakan Jaringan Aktif;
    :Mendeteksi Anomali Awal APP;
    :AI ML Link-Prediction SLTR Final (Bercabang Pola Master);
    :Menyinkronkan T-Junction SLTR Final & JTR Final;
    :Perbarui Status 100% APP Menjadi Hijau (Tersambung SLTR);

    |QGIS|
    :Terapkan 1-Simbol SLTR Final & JTR Final, APP Hijau, Gardu Segitiga Biru;
    :Membentuk Layer Group (3 Titik + 2 Garis Final);
    :Menampilkan Hasil pada Kanvas;

    |GeoConnect-AI|
    :Menghitung Ringkasan Hasil;

    |Operator PLN|
    :Melihat Hasil Proses Otomatis;
else (TIDAK)
    |Operator PLN|
    :Melihat Peringatan Data Tidak Lengkap;
endif

stop
@enduml""",
}

count_visual_updates = 0
count_puml_updates = 0

for d in root.findall("diagram"):
    d_name = d.attrib.get("name", "")
    # 1) Update visual labels & values
    for elem in d.iter():
        for attr in ("label", "value"):
            val = elem.attrib.get(attr)
            if val:
                new_val = apply_replacements(val)
                if new_val != val:
                    elem.set(attr, new_val)
                    count_visual_updates += 1

        # 2) Update plantUmlData
        puml_attr = elem.attrib.get("plantUmlData")
        if puml_attr:
            try:
                pdata = json.loads(puml_attr)
                ptext = pdata.get("data", "")
            except Exception:
                continue

            updated = False
            # Cek kecocokan spesifik Use Case / AD
            for key, new_code in PUML_SPECIFIC_FIXES.items():
                prefix, num = key.split("-")
                if prefix == "UC" and re.search(rf'rectangle\s+"?UC-{num}\b', ptext):
                    pdata["data"] = new_code
                    updated = True
                    break
                if prefix == "AD" and re.search(rf'title\s+Activity\s+Diagram\s+UC-{num}\b', ptext):
                    pdata["data"] = new_code
                    updated = True
                    break

            # Cek Sequence Diagram berdasarkan keyword
            if not updated and "skinparam sequence" in ptext:
                if "pilihan layer" in ptext.lower() or "memilih layer" in ptext.lower():
                    pdata["data"] = SD_UPDATES["SD-02"]
                    updated = True
                elif "toleransi" in ptext.lower() and "validasi" in ptext.lower():
                    pdata["data"] = SD_UPDATES["SD-03"]
                    updated = True
                elif "deteksi dangling" in ptext.lower():
                    pdata["data"] = SD_UPDATES["SD-09"]
                    updated = True
                elif "penyambungan dangling" in ptext.lower():
                    pdata["data"] = SD_UPDATES["SD-10"]
                    updated = True
                elif "menampilkan layer" in ptext.lower() or "mengirim layer hasil" in ptext.lower():
                    pdata["data"] = SD_UPDATES["SD-15"]
                    updated = True
                elif "proses otomatis" in ptext.lower():
                    pdata["data"] = SD_UPDATES["SD-20"]
                    updated = True

            if not updated:
                # Lakukan pembersihan teks di plantUmlData juga
                new_ptext = apply_replacements(ptext)
                if new_ptext != ptext:
                    pdata["data"] = new_ptext
                    updated = True
            else:
                pdata["data"] = apply_replacements(pdata["data"])

            if updated:
                elem.set("plantUmlData", json.dumps(pdata))
                count_puml_updates += 1

print(f"Visual attribute updates: {count_visual_updates}")
print(f"PlantUML payload updates: {count_puml_updates}")

# Verifikasi sisa kata 'dangling'
remaining_dangling = []
for d in root.findall("diagram"):
    d_name = d.attrib.get("name", "")
    for elem in d.iter():
        for attr in ("label", "value", "plantUmlData"):
            val = elem.attrib.get(attr, "")
            if "dangling" in val.lower():
                remaining_dangling.append((d_name, attr, val[:90]))

print(f"Remaining 'dangling' occurrences across all diagrams: {len(remaining_dangling)}")
for rd in remaining_dangling[:10]:
    print("  ->", rd)

# Serialize back to UML.drawio.html
new_xml = ET.tostring(root, encoding="unicode", xml_declaration=False)
data_obj["xml"] = new_xml
new_encoded = html.escape(json.dumps(data_obj))

new_content = re.sub(
    r'(data-mxgraph=")[^"]+(">)',
    lambda mth: mth.group(1) + new_encoded + mth.group(2),
    content,
    count=1,
)

with open("UML.drawio.html", "w", encoding="utf-8") as f:
    f.write(new_content)

print(f"UML.drawio.html updated successfully! Size: {len(new_content):,} bytes")
