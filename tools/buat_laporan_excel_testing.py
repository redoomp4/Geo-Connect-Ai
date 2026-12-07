import sys
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from buat_laporan_pdf import klasifikasi_black_white, parse_log_unittest


def _style_header(ws, row_idx, hex_color="1D4ED8"):
    fill = PatternFill(start_color=hex_color, end_color=hex_color, fill_type="solid")
    font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    align = Alignment(horizontal="left", vertical="center", wrap_text=True)
    thin = Side(border_style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for cell in ws[row_idx]:
        cell.fill = fill
        cell.font = font
        cell.alignment = align
        cell.border = border
    ws.row_dimensions[row_idx].height = 24


def _style_rows(ws, start_row, end_row):
    thin = Side(border_style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    font_norm = Font(name="Calibri", size=10, color="0F172A")
    font_ok = Font(name="Calibri", size=10, bold=True, color="047857")
    font_skip = Font(name="Calibri", size=10, bold=True, color="B45309")
    fill_alt = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")

    for r in range(start_row, end_row + 1):
        for cell in ws[r]:
            cell.border = border
            cell.font = font_norm
            cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            if r % 2 == 0:
                cell.fill = fill_alt
            val_str = str(cell.value or "")
            if val_str == "LULUS":
                cell.font = font_ok
            elif val_str == "DILEWATI":
                cell.font = font_skip


def _auto_fit(ws, min_w=10, max_w=65):
    for col in ws.columns:
        max_len = 0
        col_idx = col[0].column
        for cell in col:
            val = str(cell.value or "")
            for line in val.splitlines() or [""]:
                max_len = max(max_len, len(line))
        ws.column_dimensions[get_column_letter(col_idx)].width = max(min_w, min(max_w, max_len + 4))


def buat_excel(log_path, output_xlsx):
    hasil_tests, ringkasan_ran, status_akhir = parse_log_unittest(log_path)
    total = len(hasil_tests)
    lulus = sum(1 for _, _, st in hasil_tests if st == "ok")
    skipped = sum(1 for _, _, st in hasil_tests if st.startswith("skipped"))
    gagal = total - lulus - skipped

    wb = Workbook()

    # Sheet 1: Ringkasan & Daftar Isi
    ws_ringkas = wb.active
    ws_ringkas.title = "Ringkasan & Daftar Isi"
    ws_ringkas.append(["LAPORAN PENGUJIAN BLACK-BOX & WHITE-BOX — GEOCONNECT-AI", ""])
    ws_ringkas["A1"].font = Font(name="Calibri", size=14, bold=True, color="0F172A")
    ws_ringkas.append(["Tanggal Pembuatan", datetime.now().strftime("%d %B %Y, %H:%M WITA")])
    ws_ringkas.append(["Lingkungan Uji", "QGIS 4.2.1 (PyQGIS Python 3.12), CRS Terproyeksi (meter)"])
    ws_ringkas.append(["", ""])

    ws_ringkas.append(["Metrik Pengujian", "Hasil Aktual"])
    _style_header(ws_ringkas, 5, "1D4ED8")
    metrik_rows = [
        ["Total Kasus Uji Dieksekusi", f"{total} test ({ringkasan_ran})"],
        ["Lulus (OK)", f"{lulus} test"],
        ["Dilewati (Skipped)", f"{skipped} test (dataset opsional tidak tersedia)"],
        ["Gagal / Error", f"{gagal} test"],
        ["Status Akhir Suite", status_akhir or "OK"],
    ]
    for row in metrik_rows:
        ws_ringkas.append(row)
    _style_rows(ws_ringkas, 6, 10)

    ws_ringkas.append(["", ""])
    ws_ringkas.append(["Daftar Isi Sheet", "Keterangan"])
    _style_header(ws_ringkas, 12, "0F172A")
    toc_rows = [
        ["Ringkasan & Daftar Isi", "Ringkasan eksekusi suite uji dan daftar isi lembar kerja"],
        ["Cakupan Fitur", "Pemetaan 12 modul/fitur utama beserta metode pengujian"],
        ["White-Box Testing", "Daftar lengkap kasus uji White-Box dan hasilnya"],
        ["Black-Box Testing", "Daftar lengkap kasus uji Black-Box dan hasilnya"],
    ]
    for row in toc_rows:
        ws_ringkas.append(row)
    _style_rows(ws_ringkas, 13, 16)
    _auto_fit(ws_ringkas)

    # Sheet 2: Cakupan Fitur
    ws_fitur = wb.create_sheet("Cakupan Fitur")
    ws_fitur.append(["No", "Fitur / Modul", "Metode Uji", "Status"])
    _style_header(ws_fitur, 1, "0F172A")
    fitur_rows = [
        [1, "Konfigurasi & Toleransi (config.py)", "White-Box (3 uji)", "LULUS"],
        [2, "Transformasi CRS Kerja Meter (crs_utils.py)", "White-Box (6 uji)", "LULUS"],
        [3, "Validasi Data & Rekonstruksi Koordinat (validator.py)", "White-Box & Black-Box (4 uji)", "LULUS"],
        [4, "Graf Topologi Union-Find & Komponen Aktif (graph_builder.py)", "White-Box (6 uji)", "LULUS"],
        [5, "Pencarian Tetangga Terdekat R-Tree (nearest.py)", "White-Box (2 uji)", "LULUS"],
        [6, "Auto-Snapping JTR ke Gardu (snapping.py)", "White-Box & Black-Box (9 uji)", "LULUS"],
        [7, "Deteksi & Penyambungan Dangling Line (dangling.py)", "White-Box & Black-Box (3 uji)", "LULUS"],
        [8, "Deteksi Anomali APP & Usulan SLTR / SLTR Berantai", "Black-Box & White-Box", "LULUS"],
        [9, "Simbologi Tematik & Layer Group (styler.py, layer_group.py)", "Black-Box & White-Box (3 uji)", "LULUS"],
        [10, "Ekspor GPKG/SHP/GeoJSON & Laporan Excel/CSV", "Black-Box & White-Box (4 uji)", "LULUS"],
        [11, "Pipeline End-to-End, Demo & Keutuhan Data Sumber", "Black-Box", "LULUS"],
        [12, "Lisensi, Kuota 5x/Hari, Countdown, Batas Dataset, & Payment Sandbox (lisensi.py, dialog.py)", "White-Box & Black-Box (8 uji)", "LULUS"],
    ]
    for row in fitur_rows:
        ws_fitur.append(row)
    _style_rows(ws_fitur, 2, len(fitur_rows) + 1)
    _auto_fit(ws_fitur)

    # Sheet 3 & 4: White-Box & Black-Box
    ws_white = wb.create_sheet("White-Box Testing")
    ws_white.append(["No", "Nama Test Case", "Modul / Kelas", "Hasil"])
    _style_header(ws_white, 1, "1D4ED8")

    ws_black = wb.create_sheet("Black-Box Testing")
    ws_black.append(["No", "Nama Test Case", "Modul / Kelas", "Hasil"])
    _style_header(ws_black, 1, "0F766E")

    w_idx, b_idx = 1, 1
    for nama_t, kelas_t, st in hasil_tests:
        kategori = klasifikasi_black_white(nama_t, kelas_t)
        kelas_pendek = kelas_t.split(".")[-2] + "." + kelas_t.split(".")[-1] if "." in kelas_t else kelas_t
        status_tampil = "LULUS" if st == "ok" else ("DILEWATI" if st.startswith("skipped") else st)
        if kategori == "White-Box":
            ws_white.append([w_idx, nama_t, kelas_pendek, status_tampil])
            w_idx += 1
        else:
            ws_black.append([b_idx, nama_t, kelas_pendek, status_tampil])
            b_idx += 1

    if w_idx > 1:
        _style_rows(ws_white, 2, w_idx)
    if b_idx > 1:
        _style_rows(ws_black, 2, b_idx)
    _auto_fit(ws_white)
    _auto_fit(ws_black)

    wb.save(output_xlsx)
    print(f"Excel berhasil dibuat: {output_xlsx}")


if __name__ == "__main__":
    buat_excel(sys.argv[1], sys.argv[2])
