import sys
import os

from qgis.core import QgsApplication, QgsProject, QgsVectorLayer
from qgis.PyQt.QtCore import Qt, QPointF
from qgis.PyQt.QtGui import QColor, QFont
from qgis.PyQt.QtWidgets import QApplication

# Initialize headless QGIS App
qgs = QgsApplication([], False)
qgs.initQgis()

# Create dummy in-memory layers so QgsMapLayerComboBox shows them
lyr_gardu = QgsVectorLayer("Point?crs=EPSG:32650", "GARDU_DISTRIBUSI_SBJ0056", "memory")
lyr_app = QgsVectorLayer("Point?crs=EPSG:32650", "APP_PELANGGAN_KWH_METER", "memory")
lyr_tiang = QgsVectorLayer("Point?crs=EPSG:32650", "TIANG_TR_DISTRIBUSI", "memory")
lyr_jtr = QgsVectorLayer("LineString?crs=EPSG:32650", "JTR_JARINGAN_TEGANGAN_RENDAH", "memory")
lyr_sltr = QgsVectorLayer("LineString?crs=EPSG:32650", "SLTR_SAMBUNGAN_LUAR", "memory")

QgsProject.instance().addMapLayers([lyr_gardu, lyr_app, lyr_tiang, lyr_jtr, lyr_sltr])

from geoconnect_ai.ui.dialog import GeoConnectAIDialog

dlg = GeoConnectAIDialog(None, None)

# Populate widgets with realistic PLN data
dlg.txt_filter_kode.setText("SBJ0056")
dlg.cbo_gardu.setLayer(lyr_gardu)
dlg.cbo_app.setLayer(lyr_app)
dlg.cbo_tiang.setLayer(lyr_tiang)
dlg.cbo_jtr.setLayer(lyr_jtr)
dlg.cbo_sltr.setLayer(lyr_sltr)

# Set tolerances
dlg.spin_jtr_gardu.setValue(50.0)
dlg.spin_dangling.setValue(10.0)
dlg.spin_app_cover.setValue(0.5)
dlg.spin_usulan_maks.setValue(50.0)

# Check all process options
dlg.chk_snapping.setChecked(True)
dlg.chk_dangling.setChecked(True)
dlg.chk_anomali.setChecked(True)
dlg.chk_styling.setChecked(True)
dlg.chk_group.setChecked(True)
dlg.chk_sltr_berantai.setChecked(True)

# Set logs
dlg.txt_log.clear()
logs = [
    ("[03:20:01] Membaca layer APP, Tiang TR, Gardu, dan JTR/SLTR dari GDB Master...", "#CBD5E1"),
    ("[03:20:02] Memvalidasi 4.812 titik APP, 1.240 Tiang TR, 86 Gardu, 3.120 segmen JTR.", "#CBD5E1"),
    ("[03:20:04] Graf topologi terbentuk: 86 komponen aktif, 2 komponen terisolasi.", "#CBD5E1"),
    ("[03:20:06] Auto-snapping JTR ke Gardu (toleransi 50.0 m): 84 endpoint berhasil terhubung.", "#CBD5E1"),
    ("[03:20:07] Filter sambungan tiang aktif. 0 sambungan gardu keliru terdeteksi.", "#38BDF8"),
    ("[03:20:08] Deteksi dangling line: 28 titik ditemukan, 26 berhasil tersambung tegak lurus.", "#CBD5E1"),
    ("[03:20:10] Deteksi anomali APP: 58 pelanggan belum terhubung ke jaringan aktif.", "#CBD5E1"),
    ("[03:20:12] SLTR Berantai usulan dibuat: 58 sambungan baru (maks 5 APP per tiang).", "#CBD5E1"),
    ("[03:20:13] Menggabungkan JTR & SLTR ke 1 Layer Terpadu (topologi T-junction tersambung).", "#A78BFA"),
    ("[03:20:14] Simbologi diterapkan: Segitiga Biru (Gardu), Titik Hitam (Tiang TR).", "#CBD5E1"),
    ("[03:20:14] Selesai. Siap untuk ditinjau dan diekspor ke format simulasi PSS SINCAL.", "#4ADE80"),
]
for t, c in logs:
    dlg.txt_log.appendHtml(f"<span style='color: {c}; font-family: Consolas, monospace; font-size: 11px;'>{t}</span>")

dlg.lbl_status.setText("Status: Proses selesai — 58 anomali ditemukan, 58 usulan dibuat, JTR & SLTR terpadu siap untuk SINCAL")
dlg.lbl_status.setStyleSheet("font-weight: 600; color: #059669; font-size: 11px;")

# Ensure proper sizing
dlg.resize(1180, 880)
dlg.show()
QApplication.processEvents()

# Save dialog grab directly
temp_path = "scratch/temp_dialog.png"
dlg.grab().save(temp_path, "PNG")
print(f"Dialog grabbed to {temp_path}")
qgs.exitQgis()

# Now use PIL to compose the modern window frame
from PIL import Image, ImageDraw, ImageFont

dialog_img = Image.open(temp_path)
dw, dh = dialog_img.size

titlebar_h = 36
border = 2
fw = dw + 2 * border
fh = dh + titlebar_h + border

framed = Image.new("RGBA", (fw, fh), (30, 41, 59, 255))
draw = ImageDraw.Draw(framed)

# Titlebar buttons
draw.ellipse([fw - 68, 12, fw - 56, 24], fill=(239, 68, 68))
draw.ellipse([fw - 48, 12, fw - 36, 24], fill=(234, 179, 8))
draw.ellipse([fw - 28, 12, fw - 16, 24], fill=(34, 197, 94))

# Title text
try:
    font = ImageFont.truetype("segoeui.ttf", 13)
except Exception:
    font = ImageFont.load_default()

draw.text((16, 10), "GeoConnect-AI — Otomatisasi Topologi Jaringan APP-SLTR-JTR-Gardu (PT PLN UID Kaltimtara)", fill=(248, 250, 252), font=font)

# Paste dialog content
framed.paste(dialog_img, (border, titlebar_h))

framed.convert("RGB").save("geoconnect-ai-ui-mockup.png", "PNG")
print(f"Generated geoconnect-ai-ui-mockup.png ({fw}x{fh}) successfully!")
