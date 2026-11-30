"""Render mockup UI GeoConnect-AI terbaru dalam 1 jendela utuh (tanpa potongan/tempelan)."""
import os
import sys

from qgis.core import QgsApplication, QgsProject, QgsVectorLayer
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QApplication, QScrollArea
from PIL import Image, ImageDraw, ImageFont

qgs = QgsApplication([], False)
qgs.initQgis()

# Layer contoh PLN Kaltimtara
lyr_gardu = QgsVectorLayer("Point?crs=EPSG:32750", "GARDU_DISTRIBUSI_SBJ0056", "memory")
lyr_app = QgsVectorLayer("Point?crs=EPSG:32750", "APP_PELANGGAN_KWH_METER", "memory")
lyr_tiang = QgsVectorLayer("Point?crs=EPSG:32750", "TIANG_TR_DISTRIBUSI", "memory")
lyr_jtr = QgsVectorLayer("LineString?crs=EPSG:32750", "JTR_JARINGAN_TEGANGAN_RENDAH", "memory")
lyr_sltr = QgsVectorLayer("LineString?crs=EPSG:32750", "SLTR_SAMBUNGAN_LUAR", "memory")
QgsProject.instance().addMapLayers([lyr_gardu, lyr_app, lyr_tiang, lyr_jtr, lyr_sltr])

from geoconnect_ai.ui.dialog import GeoConnectAIDialog

dlg = GeoConnectAIDialog(None, None)
# Hindari pembatasan ukuran window manager OS agar seluruh sidebar kiri tampil penuh utuh
wa_attr = getattr(getattr(Qt, "WidgetAttribute", None), "WA_DontShowOnScreen", getattr(Qt, "WA_DontShowOnScreen", 103))
dlg.setAttribute(wa_attr, True)

dlg.txt_filter_kode.setText("SBJ0056")
dlg.cbo_gardu.setLayer(lyr_gardu)
dlg.cbo_app.setLayer(lyr_app)
dlg.cbo_tiang.setLayer(lyr_tiang)
dlg.cbo_jtr.setLayer(lyr_jtr)
dlg.cbo_sltr.setLayer(lyr_sltr)

dlg.spin_jtr_gardu.setValue(50.0)
dlg.spin_app_cover.setValue(0.5)
dlg.spin_usulan_maks.setValue(50.0)

dlg.chk_snapping.setChecked(True)
dlg.chk_anomali.setChecked(True)
dlg.chk_styling.setChecked(True)
dlg.chk_group.setChecked(True)
dlg.chk_sltr_berantai.setChecked(True)

dlg.txt_log.clear()
logs = [
    ("[02:35:01] Membaca layer APP, Tiang TR, Gardu, JTR, dan SLTR dari GDB Master...", "#CBD5E1"),
    ("[02:35:02] Memvalidasi 4.812 APP, 1.240 Tiang TR, 86 Gardu, 3.120 segmen JTR.", "#CBD5E1"),
    ("[02:35:04] Graf topologi terbentuk: 86 komponen aktif terhubung ke Gardu.", "#CBD5E1"),
    ("[02:35:06] Auto-snapping JTR Final ke Gardu (50.0 m) & auto-rapat celah JTR selesai.", "#38BDF8"),
    ("[02:35:09] AI ML Link-Prediction (Akurasi 99.86%): membangun SLTR Final bercabang.", "#CBD5E1"),
    ("[02:35:11] Membentuk SLTR Final pola Master PLN: 100% APP tersambung (0 tertinggal).", "#CBD5E1"),
    ("[02:35:13] Sinkronisasi T-junction SLTR Final ↔ JTR Final selesai.", "#A78BFA"),
    ("[02:35:14] Status seluruh APP diperbarui menjadi Hijau (ADA - tersambung SLTR Final).", "#4ADE80"),
    ("[02:35:14] Selesai. 5 layer hasil (Gardu, Tiang, APP Hijau, SLTR Final, JTR Final) siap.", "#4ADE80"),
]
for t, c in logs:
    dlg.txt_log.appendHtml(
        f"<span style='color: {c}; font-family: Consolas, monospace; font-size: 11px;'>{t}</span>"
    )

dlg.lbl_status.setText(
    "Status: Proses selesai — 4.812/4.812 APP tersambung SLTR Final (Hijau), JTR & SLTR Final siap"
)
dlg.lbl_status.setStyleSheet("font-weight: 600; color: #059669; font-size: 11px;")

# Hitung tinggi minimum yang dibutuhkan sidebar kiri agar 0 scroll dan semua 3 grup terlihat utuh
scroll_areas = dlg.findChildren(QScrollArea)
target_h = 920
if scroll_areas and scroll_areas[0].widget():
    left_hint_h = scroll_areas[0].widget().sizeHint().height()
    # Tambahkan ruang untuk header atas + status bar bawah + margin
    target_h = max(900, left_hint_h + 115)

dlg.resize(1160, target_h)
dlg.show()
QApplication.processEvents()

# Pastikan scrollbar kiri tidak bergeser dan muat penuh
if scroll_areas:
    scroll_areas[0].verticalScrollBar().setValue(0)
    QApplication.processEvents()

temp_path = "scratch/temp_dialog_single.png"
dlg.grab().save(temp_path, "PNG")
qgs.exitQgis()

dialog_img = Image.open(temp_path)
dw, dh = dialog_img.size

titlebar_h = 38
border = 2
fw = dw + 2 * border
fh = dh + titlebar_h + border

framed = Image.new("RGBA", (fw, fh), (30, 41, 59, 255))
draw = ImageDraw.Draw(framed)

# Tombol jendela modern
draw.ellipse([fw - 70, 13, fw - 58, 25], fill=(239, 68, 68))
draw.ellipse([fw - 50, 13, fw - 38, 25], fill=(234, 179, 8))
draw.ellipse([fw - 30, 13, fw - 18, 25], fill=(34, 197, 94))

try:
    font_title = ImageFont.truetype("segoeui.ttf", 13)
except Exception:
    font_title = ImageFont.load_default()

draw.text(
    (16, 11),
    "GeoConnect-AI — Otomatisasi Topologi Jaringan APP-SLTR-JTR-Gardu (PT PLN UID Kaltimtara)",
    fill=(248, 250, 252),
    font=font_title,
)

framed.paste(dialog_img, (border, titlebar_h))
framed.convert("RGB").save("geoconnect-ai-ui-mockup.png", "PNG")
print(f"Generated clean single-window geoconnect-ai-ui-mockup.png ({fw}x{fh})!")
