"""
Render mockup dengan scroll sidebar penuh — gabungkan 2 screenshot:
1. Full dialog screenshot (ukuran layar penuh)
2. Left sidebar di-scroll ke bawah, grab sidebar saja
3. Stitch jadi satu gambar komposit yang menampilkan seluruh konten
"""
import sys
import os

from qgis.core import QgsApplication, QgsProject, QgsVectorLayer
from qgis.PyQt.QtCore import Qt, QPointF, QRect
from qgis.PyQt.QtGui import QColor, QFont
from qgis.PyQt.QtWidgets import QApplication

qgs = QgsApplication([], False)
qgs.initQgis()

lyr_gardu = QgsVectorLayer("Point?crs=EPSG:32650", "GARDU_DISTRIBUSI_SBJ0056", "memory")
lyr_app   = QgsVectorLayer("Point?crs=EPSG:32650", "APP_PELANGGAN_KWH_METER", "memory")
lyr_tiang = QgsVectorLayer("Point?crs=EPSG:32650", "TIANG_TR_DISTRIBUSI", "memory")
lyr_jtr   = QgsVectorLayer("LineString?crs=EPSG:32650", "JTR_JARINGAN_TEGANGAN_RENDAH", "memory")
lyr_sltr  = QgsVectorLayer("LineString?crs=EPSG:32650", "SLTR_SAMBUNGAN_LUAR", "memory")
QgsProject.instance().addMapLayers([lyr_gardu, lyr_app, lyr_tiang, lyr_jtr, lyr_sltr])

from geoconnect_ai.ui.dialog import GeoConnectAIDialog

dlg = GeoConnectAIDialog(None, None)

dlg.txt_filter_kode.setText("SBJ0056")
dlg.cbo_gardu.setLayer(lyr_gardu)
dlg.cbo_app.setLayer(lyr_app)
dlg.cbo_tiang.setLayer(lyr_tiang)
dlg.cbo_jtr.setLayer(lyr_jtr)
dlg.cbo_sltr.setLayer(lyr_sltr)
dlg.spin_jtr_gardu.setValue(50.0)
dlg.spin_dangling.setValue(10.0)
dlg.spin_app_cover.setValue(0.5)
dlg.spin_usulan_maks.setValue(50.0)
dlg.chk_snapping.setChecked(True)
dlg.chk_dangling.setChecked(True)
dlg.chk_anomali.setChecked(True)
dlg.chk_styling.setChecked(True)
dlg.chk_group.setChecked(True)
dlg.chk_sltr_berantai.setChecked(True)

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

# --- Screenshot 1: Dialog normal tampilan atas (1180x880) ---
dlg.resize(1180, 880)
dlg.show()
QApplication.processEvents()

# Scroll sidebar ke atas dulu  
scroll_left = dlg.findChild(type(dlg), None)

# Find the scroll area
from qgis.PyQt.QtWidgets import QScrollArea
scroll_areas = dlg.findChildren(QScrollArea)
if scroll_areas:
    sb = scroll_areas[0].verticalScrollBar()
    sb.setValue(0)
    QApplication.processEvents()

shot1 = dlg.grab()
shot1.save("scratch/mockup_top.png", "PNG")
print(f"Shot 1 (top): {shot1.width()}x{shot1.height()}")

# --- Screenshot 2: Scroll sidebar ke bawah  ---
if scroll_areas:
    sb = scroll_areas[0].verticalScrollBar()
    sb.setValue(sb.maximum())
    QApplication.processEvents()

shot2 = dlg.grab()
shot2.save("scratch/mockup_bottom.png", "PNG")
print(f"Shot 2 (scrolled): {shot2.width()}x{shot2.height()}")

qgs.exitQgis()

# Compose gabungan dengan PIL
from PIL import Image, ImageDraw, ImageFont

img1 = Image.open("scratch/mockup_top.png")
img2 = Image.open("scratch/mockup_bottom.png")

W1, H1 = img1.size
W2, H2 = img2.size

# Determine left sidebar width from the splitter (roughly 40% of dialog width)
# Left panel is about 440px at 1180px dialog width
LEFT_PANEL_W = int(W1 * 0.4)

# Extract bottom of sidebar from shot2 
# The sidebar is the left portion of the screenshot
sidebar_bottom = img2.crop((0, 0, LEFT_PANEL_W, H2))

# Compose: shot1 (full dialog) + sidebar bottom strip  
# The sidebar bottom shows content below what was visible in shot1

# Final: Create annotated composite
# Shot1 on top, then a strip showing only the sidebar bottom section
STRIP_H = int(H1 * 0.5)  # show about half-height strip for sidebar bottom
sidebar_strip = img2.crop((0, int(H2 * 0.5), LEFT_PANEL_W, H2))
strip_w, strip_h = sidebar_strip.size

# Create composite: full screenshot + below is zoomed sidebar
total_h = H1 + strip_h + 10
composite = Image.new("RGB", (W1, total_h), (241, 245, 249))
composite.paste(img1, (0, 0))

# Dark divider
draw = ImageDraw.Draw(composite)
draw.rectangle([0, H1, W1, H1 + 10], fill=(30, 41, 59))

try:
    font = ImageFont.truetype("segoeui.ttf", 11)
except Exception:
    font = ImageFont.load_default()

draw.text((8, H1 + 1), "▼  Bagian Bawah Panel Kiri (Scroll)", fill=(203, 213, 225), font=font)
composite.paste(sidebar_strip, (0, H1 + 10))

# Add titlebar frame using PIL
titlebar_h = 36
fw = W1 + 2
fh = total_h + titlebar_h + 1
framed = Image.new("RGBA", (fw, fh), (30, 41, 59, 255))
draw2 = ImageDraw.Draw(framed)

draw2.ellipse([fw - 68, 12, fw - 56, 24], fill=(239, 68, 68))
draw2.ellipse([fw - 48, 12, fw - 36, 24], fill=(234, 179, 8))
draw2.ellipse([fw - 28, 12, fw - 16, 24], fill=(34, 197, 94))

try:
    font_title = ImageFont.truetype("segoeui.ttf", 12)
except Exception:
    font_title = ImageFont.load_default()

draw2.text((16, 11), "GeoConnect-AI — Otomatisasi Topologi Jaringan APP-SLTR-JTR-Gardu (PT PLN UID Kaltimtara)", fill=(248, 250, 252), font=font_title)
framed.paste(composite, (1, titlebar_h))

framed.convert("RGB").save("geoconnect-ai-ui-mockup.png", "PNG")
print(f"Final composite mockup saved: {fw}x{fh}")
