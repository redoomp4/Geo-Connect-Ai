"""
Pembaruan UML.drawio.html agar sesuai program GeoConnect-AI v0.2.0.

Perubahan utama vs versi lama:
1. UC-02: Layer sekarang ada 5 (Gardu, APP, Tiang TR, JTR, SLTR) + Filter Kode Gardu + Sumber Data
2. UC-03: Toleransi sekarang 4 parameter (JTR-Gardu, Dangling, APP-Cover, Usulan Maks) + CRS Kerja
3. UC-04: Format data termasuk .gpkg; sumber dari QGIS layer, Folder/GDB, Excel/CSV
4. UC-08: Anti-Collapse (segmen JTR pendek tidak menyusut ke 0 meter) + multi-kolom kode gardu
5. UC-09/10: Filter SAMBUNG_TIANG & GARIS_BARU_GARDU dari deteksi dangling
6. UC-10: Tersambung menggunakan tegak lurus ke segmen terdekat (bukan hanya ujung)
7. UC-13: SLTR Berantai 1-input 1-output (maks 5 APP per tiang, konfigurabel)
8. UC-14: Styling: Segitiga Kerucut Biru (Gardu), Titik Hitam (Tiang TR), Neon Mint/Sian JTR
9. UC-15/16: Layer Terpadu "JTR & SLTR Terpadu" menggantikan layer terpisah
10. UC-20: Pipeline gabung JTR+SLTR ke 1 layer terpadu, T-junction disisipkan
"""

import html
import json
import xml.etree.ElementTree as ET
import re
import copy

with open('UML.drawio.html', 'r', encoding='utf-8') as f:
    content = f.read()

m = re.search(r'data-mxgraph="([^"]+)"', content)
if not m:
    print("ERROR: Cannot find data-mxgraph")
    exit()

raw_json = html.unescape(m.group(1))
data = json.loads(raw_json)
raw_xml = data.get('xml', '')
root = ET.fromstring(raw_xml)

diagrams = root.findall('diagram')
print(f"Found {len(diagrams)} diagram pages")

# =====================================================================
# PUML BARU UNTUK SETIAP USE CASE YANG BERUBAH
# =====================================================================

PUML_UPDATES = {}

# UC-02: Layer Sumber (5 layer + filter kode + sumber data)
PUML_UPDATES["UC-02"] = """@startuml
left to right direction
skinparam shadowing false
skinparam actorStyle awesome

actor "Operator PLN" as Operator
actor "QGIS" as QGIS

rectangle "UC-02\\nMemilih Layer Sumber dan Filter Kode Gardu" {
    usecase "Memasukkan\\nKode Gardu (Filter)" as A0
    usecase "Memilih Layer Gardu\\n(GARDU_TRAFO)" as A1
    usecase "Memilih Layer APP\\n(kWh Meter)" as A2
    usecase "Memilih Layer Tiang TR\\n(Opsional)" as A3
    usecase "Memilih Layer JTR\\n(Jaringan Tegangan Rendah)" as A4
    usecase "Memilih Layer SLTR\\n(Saluran Luar - Opsional)" as A5
    usecase "Memilih Sumber Data\\n(Project QGIS / Folder / Excel)" as A6
    usecase "Auto-Select 5 Layer\\nberbasis Kode Gardu" as A7
    usecase "Memeriksa Tipe Geometri" as A8
    usecase "Memeriksa Ketersediaan Data" as A9
    usecase "Menyimpan Pilihan Layer" as A10
    usecase "Menampilkan Status Layer" as A11
}

Operator --> A0
Operator --> A1
Operator --> A2
Operator --> A3
Operator --> A4
Operator --> A5
Operator --> A6

A0 ..> A7 : <<include>>

QGIS --> A7
QGIS --> A8
QGIS --> A9
QGIS --> A10
QGIS --> A11
@enduml"""

# UC-03: Toleransi (4 parameter + CRS)
PUML_UPDATES["UC-03"] = """@startuml
left to right direction
skinparam shadowing false
skinparam actorStyle awesome

actor "Operator PLN" as Operator

rectangle "UC-03\\nMengatur Toleransi Jarak dan CRS Kerja" {
    usecase "Memasukkan Toleransi\\nJTR-Gardu (default 50.0 m)" as A1
    usecase "Memasukkan Toleransi\\nDangling Line (default 8.0 m)" as A2
    usecase "Memasukkan Toleransi\\nCoverage APP (default 0.5 m)" as A3
    usecase "Memasukkan Jarak Maks\\nUsulan SLTR (default 50.0 m)" as A4
    usecase "Memilih CRS Kerja\\n(Auto / UTM Zone)" as A5
    usecase "Memeriksa Nilai Toleransi" as A6
    usecase "Memeriksa Nilai Negatif" as A7
    usecase "Menyimpan Nilai Toleransi" as A8
    usecase "Menggunakan Toleransi\\npada Proses" as A9
}

Operator --> A1
Operator --> A2
Operator --> A3
Operator --> A4
Operator --> A5
Operator --> A8

A6 ..> A7 : <<include>>
A1 ..> A6 : <<include>>
A8 ..> A9 : <<include>>
@enduml"""

# UC-08: Auto-Snapping dengan Anti-Collapse & Multi-kolom kode
PUML_UPDATES["UC-08"] = """@startuml
left to right direction
skinparam shadowing false
skinparam actorStyle awesome

actor "GeoConnect-AI" as System

rectangle "UC-08\\nAuto-Snapping JTR ke Gardu" {
    usecase "Mengambil Data Gardu\\n(kode, koordinat)" as A1
    usecase "Parsing Kode Gardu\\n(Multi-Kolom: kode_gardu,\\nnama_gardu, description)" as A2
    usecase "Mengambil Endpoint JTR" as A3
    usecase "Mencari Gardu Terdekat\\n(Spatial Index)" as A4
    usecase "Memeriksa Toleransi Jarak\\n(default 50.0 m)" as A5
    usecase "Memeriksa Kecocokan\\nKode Gardu (Regex)" as A6
    usecase "Proteksi Anti-Collapse:\\nSegmen JTR Pendek <25m" as A7
    usecase "Geser Endpoint JTR\\nke Koordinat Gardu" as A8
    usecase "Tandai Status SNAPPED" as A9
    usecase "Sisipkan T-Junction\\npada Badan JTR" as A10
    usecase "Mencatat Hasil Snapping" as A11
}

System --> A1
System --> A2
System --> A3
System --> A4
System --> A5
System --> A6
System --> A7
System --> A8
System --> A9
System --> A10
System --> A11

A2 ..> A6 : <<include>>
A5 ..> A7 : <<include>>
A8 ..> A9 : <<include>>
@enduml"""

# UC-09: Deteksi Dangling dengan filter
PUML_UPDATES["UC-09"] = """@startuml
left to right direction
skinparam shadowing false
skinparam actorStyle awesome

actor "GeoConnect-AI" as System

rectangle "UC-09\\nMendeteksi Dangling Line" {
    usecase "Memeriksa Jumlah Koneksi\\npada setiap Endpoint" as A1
    usecase "Memfilter Endpoint\\ndengan Derajat Simpul = 1" as A2
    usecase "Mengabaikan Endpoint\\nSAMBUNG_TIANG" as A3
    usecase "Mengabaikan Endpoint\\nGARIS_BARU_GARDU" as A4
    usecase "Memeriksa Jarak ke\\nJaringan Terdekat" as A5
    usecase "Menandai sebagai\\nDangling Line Valid" as A6
    usecase "Mencatat Hasil Deteksi" as A7
}

System --> A1
System --> A2
System --> A3
System --> A4
System --> A5
System --> A6
System --> A7

A2 ..> A3 : <<exclude>>
A2 ..> A4 : <<exclude>>
A5 ..> A6 : <<include>>
@enduml"""

# UC-10: Penyambungan Dangling dengan tegak lurus
PUML_UPDATES["UC-10"] = """@startuml
left to right direction
skinparam shadowing false
skinparam actorStyle awesome

actor "GeoConnect-AI" as System

rectangle "UC-10\\nMenyambungkan Dangling Line ke JTR/SLTR" {
    usecase "Mengambil Daftar\\nDangling Line Valid" as A1
    usecase "Mencari Segmen JTR/SLTR\\nTerdekat (Spatial Index)" as A2
    usecase "Menghitung Titik Proyeksi\\nTegak Lurus ke Segmen" as A3
    usecase "Memeriksa Jarak Proyeksi\\nvs Toleransi Dangling" as A4
    usecase "Membuat Garis Penyambung\\n(Endpoint -> Titik Proyeksi)" as A5
    usecase "Menyisipkan T-Junction\\npada Badan Segmen" as A6
    usecase "Tandai Status\\nDANGLING_TERSAMBUNG" as A7
    usecase "Mencatat Hasil\\nPenyambungan" as A8
}

System --> A1
System --> A2
System --> A3
System --> A4
System --> A5
System --> A6
System --> A7
System --> A8

A3 ..> A4 : <<include>>
A5 ..> A6 : <<include>>
A5 ..> A7 : <<include>>
@enduml"""

# UC-13: SLTR Berantai
PUML_UPDATES["UC-13"] = """@startuml
left to right direction
skinparam shadowing false
skinparam actorStyle awesome

actor "GeoConnect-AI" as System

rectangle "UC-13\\nMembuat SLTR Berantai Usulan (1-Input 1-Output)" {
    usecase "Mengambil Data APP Anomali" as A1
    usecase "Mengambil Data Tiang TR\\n(jika tersedia)" as A2
    usecase "Mencari Tiang Terdekat\\npada Jaringan Aktif" as A3
    usecase "Menghitung Rute Berantai\\n(APP -> Tiang 1 -> Tiang 2 ...)" as A4
    usecase "Membatasi Jumlah APP\\nper Tiang (Maks 5, default)" as A5
    usecase "Memeriksa Panjang SLTR\\nvs Jarak Maks Usulan" as A6
    usecase "Membuat Garis SLTR\\nke JTR Aktif" as A7
    usecase "Menandai Status USULAN" as A8
    usecase "Menyisipkan T-Junction\\npada Badan JTR" as A9
    usecase "Mencatat Hasil\\nSLTR Usulan" as A10
}

System --> A1
System --> A2
System --> A3
System --> A4
System --> A5
System --> A6
System --> A7
System --> A8
System --> A9
System --> A10

A3 ..> A4 : <<include>>
A4 ..> A5 : <<include>>
A7 ..> A8 : <<include>>
A7 ..> A9 : <<include>>
@enduml"""

# UC-14: Styling (simbol baru)
PUML_UPDATES["UC-14"] = """@startuml
left to right direction
skinparam shadowing false
skinparam actorStyle awesome

actor "QGIS" as QGIS

rectangle "UC-14\\nMemberikan Styling Visual Tematik" {
    usecase "Styling Gardu:\\nSegitiga Kerucut Biru (#1D4ED8)" as A1
    usecase "Styling Tiang TR:\\nTitik Hitam Sederhana (#111827)" as A2
    usecase "Styling APP Normal:\\nTitik Hijau (#16A34A)" as A3
    usecase "Styling APP Anomali:\\nTitik Merah Mencolok (#DC2626)" as A4
    usecase "Styling JTR SNAPPED:\\nGaris Neon Mint (#00E676)" as A5
    usecase "Styling JTR UTUH:\\nGaris Sian Elektrik (#00B8FF)" as A6
    usecase "Styling SLTR ASLI:\\nGaris Hijau Hutan Gelap (#14532D)" as A7
    usecase "Styling SLTR USULAN:\\nGaris Merah Bata Putus-Putus (#9A3412)" as A8
    usecase "Styling Dangling:\\nGaris Ungu Putus-Putus (#A855F7)" as A9
    usecase "Menerapkan Styling\\nke Layer" as A10
}

QGIS --> A1
QGIS --> A2
QGIS --> A3
QGIS --> A4
QGIS --> A5
QGIS --> A6
QGIS --> A7
QGIS --> A8
QGIS --> A9
QGIS --> A10
@enduml"""

# UC-15/16: Layer Terpadu
PUML_UPDATES["UC-15"] = """@startuml
left to right direction
skinparam shadowing false
skinparam actorStyle awesome

actor "Operator PLN" as Operator
actor "QGIS" as QGIS

rectangle "UC-15\\nMenampilkan Layer Hasil Terpadu" {
    usecase "Membuka Hasil Proses" as A1
    usecase "Membuat Layer JTR &\\nSLTR Terpadu (1 Layer)" as A2
    usecase "Memuat Layer Tiang TR" as A3
    usecase "Memuat Layer Gardu\\nDistribusi" as A4
    usecase "Memuat Layer APP Anomali" as A5
    usecase "Menyisipkan T-Junction\\npada Topologi JTR-SLTR" as A6
    usecase "Memuat Layer Terpadu\\nke QGIS" as A7
    usecase "Menampilkan pada Kanvas\\nQGIS" as A8
    usecase "Memeriksa Hasil\\nSecara Visual" as A9
}

Operator --> A1
Operator --> A9

QGIS --> A2
QGIS --> A3
QGIS --> A4
QGIS --> A5
QGIS --> A6
QGIS --> A7
QGIS --> A8

A2 ..> A6 : <<include>>
@enduml"""

PUML_UPDATES["UC-16"] = """@startuml
left to right direction
skinparam shadowing false
skinparam actorStyle awesome

actor "QGIS" as QGIS

rectangle "UC-16\\nMembentuk Layer Group Hasil" {
    usecase "Membuat Layer Group\\n'GeoConnect-AI - Hasil'" as A1
    usecase "Memasukkan Layer\\nAPP Anomali (Titik)" as A2
    usecase "Memasukkan Layer\\nTiang TR (Titik)" as A3
    usecase "Memasukkan Layer\\nGardu Distribusi (Titik)" as A4
    usecase "Memasukkan Layer\\nJTR & SLTR Terpadu (Garis)" as A5
    usecase "Mengatur Urutan Layer\\ndi Panel Layers" as A6
    usecase "Memindahkan Group\\nke Posisi Teratas" as A7
}

QGIS --> A1
QGIS --> A2
QGIS --> A3
QGIS --> A4
QGIS --> A5
QGIS --> A6
QGIS --> A7

A1 ..> A2 : <<include>>
A1 ..> A3 : <<include>>
A1 ..> A4 : <<include>>
A1 ..> A5 : <<include>>
@enduml"""

# UC-20: Pipeline lengkap v0.2.0
PUML_UPDATES["UC-20"] = """@startuml
left to right direction
skinparam shadowing false
skinparam actorStyle awesome

actor "Operator PLN" as Operator
actor "GeoConnect-AI" as System

rectangle "UC-20\\nMenjalankan Seluruh Proses Otomatis (v0.2.0)" {
    usecase "Menekan Tombol\\nProses Otomatis" as A1
    usecase "Membaca Data APP, Tiang TR,\\nSLTR/JTR dan Gardu" as A2
    usecase "Melakukan Validasi\\ndan Penyaringan Data" as A3
    usecase "Membentuk Graf\\nJaringan JTR/SLTR" as A4
    usecase "Mengidentifikasi\\nConnected Components" as A5
    usecase "Melakukan Auto-Snapping\\nJTR ke Gardu (Anti-Collapse)" as A6
    usecase "Mendeteksi Dangling Line\\n(Filter SAMBUNG_TIANG)" as A7
    usecase "Menyambungkan Dangling\\nLine Tegak Lurus" as A8
    usecase "Mendeteksi Anomali APP" as A9
    usecase "Menentukan Titik\\nPenyambungan APP" as A10
    usecase "Membuat SLTR Berantai\\nUsulan (1 Input, 1 Output)" as A11
    usecase "Menggabungkan JTR &\\nSLTR ke 1 Layer Terpadu" as A12
    usecase "Menyisipkan T-Junction\\npada Layer Terpadu" as A13
    usecase "Memberikan Styling\\nTematik per Kategori" as A14
    usecase "Membentuk Layer\\nGroup Hasil (4 Layer)" as A15
    usecase "Menampilkan Ringkasan\\nHasil Proses" as A16
    usecase "Memeriksa Hasil Proses" as A17
}

Operator --> A1
Operator --> A17

System --> A2
System --> A3
System --> A4
System --> A5
System --> A6
System --> A7
System --> A8
System --> A9
System --> A10
System --> A11
System --> A12
System --> A13
System --> A14
System --> A15
System --> A16

A6 ..> A7 : <<include>>
A11 ..> A12 : <<include>>
A12 ..> A13 : <<include>>
@enduml"""

print("New PUML definitions ready for:", list(PUML_UPDATES.keys()))
print("Proceeding to inject into XML...")

# Scan all diagrams and find UserObjects with plantUmlData for each UC
modified = 0
for d in diagrams:
    d_inner = ET.tostring(d, encoding='unicode')
    for uc_code, new_puml in PUML_UPDATES.items():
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
            # Match UC code in rectangle or title
            if re.search(rf'rectangle\s+"?{re.escape(uc_code)}\b', ptext) or re.search(rf'title\s+.*?{re.escape(uc_code)}\b', ptext):
                pdata['data'] = new_puml
                uo.set('plantUmlData', json.dumps(pdata))
                # Also update the label
                old_label = uo.attrib.get('label', '')
                # Keep UC code in label but update description
                new_desc_m = re.search(rf'"({re.escape(uc_code)}[^"]+)"', new_puml)
                if new_desc_m:
                    new_lbl = new_desc_m.group(1).replace('\\n', '\n')
                    uo.set('label', new_lbl)
                modified += 1
                print(f"  Updated {uc_code} in diagram '{d.attrib.get('name')}'")

print(f"\nTotal modifications: {modified}")

# Serialize back
new_xml = ET.tostring(root, encoding='unicode', xml_declaration=False)

data['xml'] = new_xml
new_json_str = json.dumps(data)
new_encoded = html.escape(new_json_str)

new_content = re.sub(
    r'(data-mxgraph=")[^"]+(">)',
    lambda mth: mth.group(1) + new_encoded + mth.group(2),
    content,
    count=1
)

with open('UML.drawio.html', 'w', encoding='utf-8') as f:
    f.write(new_content)

print("UML.drawio.html saved successfully!")
print(f"File size: {len(new_content):,} bytes")
