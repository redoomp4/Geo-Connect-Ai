"""Dialog antarmuka pengguna utama GeoConnect-AI.

Form 2-kolom native QGIS sesuai rancangan desain:
- Kolom Kiri: Pilih Layer Sumber, Pengaturan Toleransi, Proses yang Dijalankan
- Kolom Kanan: Pratinjau Kanvas QGIS (skema jaringan interaktif) & Log Proses
- Bar Bawah: Teks Status dinamis dan tombol aksi (Jalankan Proses, Ekspor, Laporan, Batal)
"""

from datetime import datetime, timedelta
import os
from typing import Optional

try:
    from qgis.core import (
        QgsCoordinateReferenceSystem,
        QgsCoordinateTransform,
        QgsFeature,
        QgsFeatureRequest,
        QgsField,
        QgsFields,
        QgsGeometry,
        QgsMapLayerProxyModel,
        QgsProject,
        QgsRasterLayer,
        QgsRectangle,
        QgsSettings,
        QgsVectorLayer,
        QgsWkbTypes,
    )
    from qgis.gui import (
        QgsFieldComboBox,
        QgsMapLayerComboBox,
    )
    try:
        from qgis.gui import QgsMapCanvas
    except ImportError:
        QgsMapCanvas = None
    from qgis.PyQt.QtCore import QPointF, QRectF, Qt, QCoreApplication, QTimer
    from qgis.PyQt.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPen, QPolygonF, QTextCharFormat
    from qgis.PyQt.QtWidgets import (
        QApplication,
        QCheckBox,
        QComboBox,
        QDialog,
        QDoubleSpinBox,
        QFileDialog,
        QFormLayout,
        QFrame,
        QGraphicsBlurEffect,
        QGridLayout,
        QGroupBox,
        QHBoxLayout,
        QHeaderView,
        QLabel,
        QLineEdit,
        QMessageBox,
        QPlainTextEdit,
        QProgressBar,
        QPushButton,
        QRadioButton,
        QScrollArea,
        QSplitter,
        QVBoxLayout,
        QWidget,
    )
except ImportError:
    pass

from ..core.config import PipelineConfig, ToleransiConfig
from ..core.crs_utils import pastikan_crs_layer
from ..core.lisensi import (
    BATAS_KUOTA_GRATIS,
    ManajerLisensi,
    ambil_url_pembayaran,
    buka_halaman_pembayaran,
)
from ..core.excel_importer import (
    baca_sheets_excel_csv,
    deteksi_kolom_koordinat,
    deteksi_peran_dari_kolom_master,
    deteksi_peran_dari_teks,
    impor_tabel_koordinat_otomatis,
    is_format_sincal,
)
from ..core.exporter import ekspor_semua_hasil
from ..core.pipeline import jalankan_pipeline
from ..core.reporter import buat_laporan_excel, buat_ringkasan_teks
from ..core.styler import terapkan_simbol_aset_pln
from ..core.validator import tambah_fitur_memori_aman


# Helper fungsi kompatibilitas PyQt5 vs PyQt6
def get_align_right():
    return getattr(getattr(Qt, "AlignmentFlag", None), "AlignRight", getattr(Qt, "AlignRight", 0x0002))


def get_align_left():
    return getattr(getattr(Qt, "AlignmentFlag", None), "AlignLeft", getattr(Qt, "AlignLeft", 0x0001))


def get_align_vcenter():
    return getattr(getattr(Qt, "AlignmentFlag", None), "AlignVCenter", getattr(Qt, "AlignVCenter", 0x0080))


def get_horizontal():
    return getattr(getattr(Qt, "Orientation", None), "Horizontal", getattr(Qt, "Horizontal", 1))


def get_hline():
    return getattr(getattr(QFrame, "Shape", None), "HLine", getattr(QFrame, "HLine", 4))


def get_sunken():
    return getattr(getattr(QFrame, "Shadow", None), "Sunken", getattr(QFrame, "Sunken", 0x0030))


def get_antialiasing():
    if hasattr(QPainter, "RenderHint") and hasattr(QPainter.RenderHint, "Antialiasing"):
        return QPainter.RenderHint.Antialiasing
    return getattr(QPainter, "Antialiasing", 1)


def get_dash_line():
    if hasattr(Qt, "PenStyle") and hasattr(Qt.PenStyle, "DashLine"):
        return Qt.PenStyle.DashLine
    return getattr(Qt, "DashLine", 2)


def get_no_pen():
    if hasattr(Qt, "PenStyle") and hasattr(Qt.PenStyle, "NoPen"):
        return Qt.PenStyle.NoPen
    return getattr(Qt, "NoPen", 0)


def get_pointing_cursor():
    if hasattr(Qt, "CursorShape") and hasattr(Qt.CursorShape, "PointingHandCursor"):
        return Qt.CursorShape.PointingHandCursor
    return getattr(Qt, "PointingHandCursor", 13)


_STYLE_INPUT_LISENSI = (
    "QLineEdit { background-color: #FFFFFF; color: #201F20; "
    "border: 1px solid #767574; border-radius: 6px; padding: 8px 10px; "
    "font-family: Consolas, 'Courier New', monospace; font-size: 12px; } "
    "QLineEdit:focus { border: 1.5px solid #2E5BFF; }"
)
_STYLE_BTN_BAYAR = (
    "QPushButton { background-color: #2E5BFF; color: #FCFCFD; font-weight: 600; "
    "padding: 8px 14px; border-radius: 6px; border: none; font-size: 12px; min-height: 22px; } "
    "QPushButton:hover { background-color: #1E44D8; } "
    "QPushButton:pressed { background-color: #1737B8; }"
)
_STYLE_BTN_AKTIVASI = (
    "QPushButton { background-color: #141314; color: #FCFCFD; font-weight: 600; "
    "padding: 8px 14px; border-radius: 6px; border: none; font-size: 12px; min-height: 22px; } "
    "QPushButton:hover { background-color: #2B2A2B; }"
)
_STYLE_BTN_OUTLINE = (
    "QPushButton { background-color: #FFFFFF; color: #201F20; font-weight: 600; "
    "padding: 6px 12px; border-radius: 6px; border: 1px solid #767574; font-size: 11px; } "
    "QPushButton:hover { background-color: #F7F6F6; }"
)


class PratinjauKanvasWidget(QWidget):
    """Widget kanvas peta QGIS + Google Maps untuk menampilkan lokasi dan hasil pipeline."""

    def __init__(self, parent=None, iface=None):
        super().__init__(parent)
        self._iface = iface
        self.data_hasil = None
        self.layer_gardu = None
        self._mode_basemap = "y"  # "y" = Satelit + label jalan, "m" = Peta Jalan Google Maps
        self._basemap_layer = None
        self._paksa_basemap_google = False

        self.setMinimumHeight(180)
        root_lay = QVBoxLayout(self)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(6)

        bar_lay = QHBoxLayout()
        bar_lay.setSpacing(6)

        self._lbl_info_peta = QLabel("Google Maps + Layer QGIS", self)
        self._lbl_info_peta.setStyleSheet("font-size: 11px; font-weight: 600; color: #494949;")
        bar_lay.addWidget(self._lbl_info_peta, 1)

        self.btn_mode_gmaps = QPushButton("Mode: Satelit", self)
        self.btn_mode_gmaps.setCursor(get_pointing_cursor())
        self.btn_mode_gmaps.setStyleSheet(_STYLE_BTN_OUTLINE)
        self.btn_mode_gmaps.clicked.connect(self._toggle_mode_google_maps)
        bar_lay.addWidget(self.btn_mode_gmaps)

        self.btn_sinkron_peta = QPushButton("Sinkron Peta", self)
        self.btn_sinkron_peta.setCursor(get_pointing_cursor())
        self.btn_sinkron_peta.setStyleSheet(_STYLE_BTN_OUTLINE)
        self.btn_sinkron_peta.clicked.connect(self.sinkronkan_dari_qgis)
        bar_lay.addWidget(self.btn_sinkron_peta)

        root_lay.addLayout(bar_lay)

        if QgsMapCanvas is not None:
            self._map_canvas = QgsMapCanvas(self)
            self._map_canvas.setCanvasColor(QColor("#F7F6F6"))
            self._map_canvas.enableAntiAliasing(True)
            self._map_canvas.setMinimumHeight(150)
            root_lay.addWidget(self._map_canvas, 1)
            self.sinkronkan_dari_qgis()
        else:
            self._map_canvas = None
            lbl_fb = QLabel("QgsMapCanvas tidak tersedia pada lingkungan ini.", self)
            lbl_fb.setStyleSheet(
                "background-color: #F7F6F6; color: #606060; border: 1px solid #E0E0DF; "
                "border-radius: 6px; padding: 16px; font-size: 11px;"
            )
            root_lay.addWidget(lbl_fb, 1)

    def _buat_layer_google_maps(self):
        """Membuat layer basemap XYZ Google Maps tanpa memasukkannya ke panel layer proyek."""
        uri = (
            f"type=xyz&url=https://mt1.google.com/vt/lyrs={self._mode_basemap}"
            "&x=%7Bx%7D&y=%7By%7D&z=%7Bz%7D&zmax=20&zmin=0"
        )
        nama = "Google Satellite" if self._mode_basemap == "y" else "Google Maps"
        lyr = QgsRasterLayer(uri, nama, "wms")
        if lyr is not None and lyr.isValid():
            return lyr
        return None

    def _ambil_layer_aktif_qgis(self):
        """Mengambil daftar layer aktif dari kanvas QGIS utama atau QgsProject."""
        if self._iface is not None and hasattr(self._iface, "mapCanvas"):
            try:
                canvas = self._iface.mapCanvas()
                if canvas is not None:
                    layers = [l for l in canvas.layers() if l is not None and l.isValid()]
                    if layers:
                        return layers
            except Exception:
                pass

        try:
            proj = QgsProject.instance()
            checked = list(proj.layerTreeRoot().checkedLayers()) if proj.layerTreeRoot() else []
            if checked:
                return [l for l in checked if l is not None and l.isValid()]
            return [l for l in proj.mapLayers().values() if l is not None and l.isValid()]
        except Exception:
            return []

    def _toggle_mode_google_maps(self):
        """Mengganti basemap Google Maps antara mode Satelit dan Peta Jalan."""
        self._mode_basemap = "m" if self._mode_basemap == "y" else "y"
        self._paksa_basemap_google = True
        self.btn_mode_gmaps.setText("Mode: Peta Jalan" if self._mode_basemap == "m" else "Mode: Satelit")
        if self.data_hasil is not None and getattr(self.data_hasil, "sukses", False):
            self.set_hasil(self.data_hasil, layer_gardu=self.layer_gardu)
        else:
            self.sinkronkan_dari_qgis()

    def _perbarui_kanvas_dengan_layer(self, layers_depan, paksa_extent=None):
        """Menampilkan layer aktif/hasil di atas basemap Google Maps pada QgsMapCanvas."""
        if self._map_canvas is None:
            return

        layers_valid = [l for l in layers_depan if l is not None and l.isValid()]
        sudah_ada_raster = any(isinstance(l, QgsRasterLayer) for l in layers_valid)

        if self._paksa_basemap_google:
            layers_vektor = [l for l in layers_valid if not isinstance(l, QgsRasterLayer)]
        else:
            layers_vektor = layers_valid

        self._basemap_layer = None
        layers_final = list(layers_vektor)
        if self._paksa_basemap_google or not sudah_ada_raster:
            gmaps = self._buat_layer_google_maps()
            if gmaps is not None:
                self._basemap_layer = gmaps
                layers_final.append(gmaps)

        target_crs = QgsCoordinateReferenceSystem("EPSG:3857")
        if self._iface is not None and hasattr(self._iface, "mapCanvas"):
            try:
                mc = self._iface.mapCanvas()
                if mc is not None and mc.mapSettings().destinationCrs().isValid():
                    target_crs = mc.mapSettings().destinationCrs()
            except Exception:
                pass

        try:
            self._map_canvas.setDestinationCrs(target_crs)
        except Exception:
            pass

        self._map_canvas.setLayers(layers_final)

        extent_tujuan = None
        if paksa_extent is not None and not paksa_extent.isEmpty():
            extent_tujuan = paksa_extent
        elif self._iface is not None and hasattr(self._iface, "mapCanvas"):
            try:
                mc = self._iface.mapCanvas()
                if mc is not None and not mc.extent().isEmpty():
                    ext_mc = mc.extent()
                    src_crs = mc.mapSettings().destinationCrs()
                    if src_crs.isValid() and src_crs != target_crs:
                        tr = QgsCoordinateTransform(src_crs, target_crs, QgsProject.instance())
                        ext_mc = tr.transformBoundingBox(ext_mc)
                    extent_tujuan = ext_mc
            except Exception:
                pass

        if extent_tujuan is None or extent_tujuan.isEmpty():
            layers_ukur = [l for l in layers_valid if not l.extent().isEmpty()]
            if layers_ukur:
                gabungan = QgsRectangle()
                for lyr in layers_ukur:
                    try:
                        ext_lyr = lyr.extent()
                        if lyr.crs().isValid() and lyr.crs() != target_crs:
                            tr = QgsCoordinateTransform(lyr.crs(), target_crs, QgsProject.instance())
                            ext_lyr = tr.transformBoundingBox(ext_lyr)
                        if gabungan.isEmpty():
                            gabungan = QgsRectangle(ext_lyr)
                        else:
                            gabungan.combineExtentWith(ext_lyr)
                    except Exception:
                        continue
                if not gabungan.isEmpty():
                    margin_x = max(gabungan.width() * 0.12, 25.0)
                    margin_y = max(gabungan.height() * 0.12, 25.0)
                    gabungan.grow(max(margin_x, margin_y))
                    extent_tujuan = gabungan

        if extent_tujuan is None or extent_tujuan.isEmpty():
            # Fallback area Balikpapan / Kalimantan Timur saat kanvas QGIS belum memiliki layer
            try:
                wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
                tr = QgsCoordinateTransform(wgs84, target_crs, QgsProject.instance())
                extent_tujuan = tr.transformBoundingBox(QgsRectangle(116.80, -1.30, 116.92, -1.20))
            except Exception:
                extent_tujuan = QgsRectangle(13002000.0, -145000.0, 13016000.0, -133000.0)

        self._map_canvas.setExtent(extent_tujuan)
        self._map_canvas.refresh()

        nama_mode = "Satelit" if self._mode_basemap == "y" else "Peta Jalan"
        self._lbl_info_peta.setText(f"Google Maps ({nama_mode}) + {len(layers_vektor)} layer")

    def sinkronkan_dari_qgis(self):
        """Menampilkan peta Google Maps beserta seluruh layer aktif yang saat ini terbuka di QGIS."""
        layers_qgis = self._ambil_layer_aktif_qgis()
        self._perbarui_kanvas_dengan_layer(layers_qgis)

    def set_hasil(self, hasil_pipeline, layer_gardu=None):
        """Memperbarui kanvas Google Maps dengan layer hasil topologi setelah pipeline dijalankan."""
        self.data_hasil = hasil_pipeline
        self.layer_gardu = layer_gardu
        if hasil_pipeline is None or not getattr(hasil_pipeline, "sukses", False):
            self.sinkronkan_dari_qgis()
            return

        kandidat_hasil = [
            getattr(hasil_pipeline, "layer_gardu_hasil", None) or layer_gardu,
            getattr(hasil_pipeline, "layer_app_anomali", None),
            getattr(hasil_pipeline, "layer_tiang_hasil", None),
            getattr(hasil_pipeline, "layer_sltr_usulan", None),
            getattr(hasil_pipeline, "layer_jtr_snapped", None),
        ]
        layers_hasil = [l for l in kandidat_hasil if l is not None and l.isValid() and l.featureCount() > 0]
        if not layers_hasil:
            self.sinkronkan_dari_qgis()
            return

        target_crs = QgsCoordinateReferenceSystem("EPSG:3857")
        if self._iface is not None and hasattr(self._iface, "mapCanvas"):
            try:
                mc = self._iface.mapCanvas()
                if mc is not None and mc.mapSettings().destinationCrs().isValid():
                    target_crs = mc.mapSettings().destinationCrs()
            except Exception:
                pass

        gabungan = QgsRectangle()
        for lyr in layers_hasil:
            try:
                ext_lyr = lyr.extent()
                if ext_lyr.isEmpty():
                    continue
                if lyr.crs().isValid() and lyr.crs() != target_crs:
                    tr = QgsCoordinateTransform(lyr.crs(), target_crs, QgsProject.instance())
                    ext_lyr = tr.transformBoundingBox(ext_lyr)
                if gabungan.isEmpty():
                    gabungan = QgsRectangle(ext_lyr)
                else:
                    gabungan.combineExtentWith(ext_lyr)
            except Exception:
                continue

        if not gabungan.isEmpty():
            gabungan.grow(max(gabungan.width() * 0.12, gabungan.height() * 0.12, 25.0))

        self._perbarui_kanvas_dengan_layer(layers_hasil, paksa_extent=gabungan if not gabungan.isEmpty() else None)

    def bersihkan(self):
        """Menghentikan rendering kanvas agar aman saat dialog ditutup."""
        if self._map_canvas is not None:
            try:
                self._map_canvas.stopRendering()
                self._map_canvas.setLayers([])
            except Exception:
                pass
        self._basemap_layer = None


class GeoConnectAIDialog(QDialog):
    """Dialog utama plugin GeoConnect-AI."""

    def __init__(self, parent=None, iface=None):
        super().__init__(parent)
        self.iface = iface
        self.settings = QgsSettings()
        self.manajer_lisensi = ManajerLisensi(self.settings, batas_gratis=BATAS_KUOTA_GRATIS)
        self.is_running = False
        self.cancel_requested = False
        self.hasil_pipeline = None
        self.last_source_dir: Optional[str] = None

        self.setWindowTitle("GeoConnect-AI — Otomatisasi Topologi Jaringan APP-SLTR-JTR-Gardu")

        # Sesuaikan ukuran awal dialog agar muat penuh pada layar laptop + scaling DPI Windows
        avail = None
        try:
            app = QApplication.instance()
            scr = self.screen() if hasattr(self, "screen") and self.screen() else (app.primaryScreen() if app else None)
            if scr is not None:
                avail = scr.availableGeometry()
        except Exception:
            avail = None

        target_w = min(980, int(avail.width() * 0.90)) if avail is not None else 940
        target_h = min(660, int(avail.height() * 0.88)) if avail is not None else 640
        self.setMinimumSize(min(740, target_w), min(500, target_h))
        self.resize(max(target_w, 740), max(target_h, 500))
        if avail is not None:
            self.move(
                avail.x() + max(0, (avail.width() - self.width()) // 2),
                avail.y() + max(0, (avail.height() - self.height()) // 2),
            )
        self.setStyleSheet(
            "QGroupBox { font-weight: bold; font-size: 11px; margin-top: 5px; padding-top: 6px; } "
            "QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; } "
            "QLabel { font-size: 11px; } "
            "QComboBox, QDoubleSpinBox, QLineEdit { min-height: 22px; padding: 1px 6px; font-size: 11px; } "
            "QPushButton { min-height: 24px; padding: 3px 10px; font-size: 11px; } "
            "QCheckBox { font-size: 11px; spacing: 6px; min-height: 18px; }"
        )

        self._setup_ui()
        self._muat_pengaturan()
        self._perbarui_tampilan_lisensi()
        self._validasi_input()

    def _setup_ui(self):
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        self._content_container = QWidget(self)
        outer_layout.addWidget(self._content_container)

        main_layout = QVBoxLayout(self._content_container)
        main_layout.setContentsMargins(10, 6, 10, 8)
        main_layout.setSpacing(4)

        header_widget = QWidget(self._content_container)
        header_layout = QHBoxLayout(header_widget)
        header_layout.setContentsMargins(4, 2, 4, 4)

        lbl_layer_title = QLabel("Layer Aktif QGIS:", header_widget)
        lbl_layer_title.setStyleSheet("font-weight: bold; color: #334155; font-size: 11px;")

        project_name = QgsProject.instance().baseName() or "project_jaringan_kaltimra.qgz"
        self.lbl_project = QLabel(project_name, header_widget)
        self.lbl_project.setStyleSheet("color: #475569; font-size: 11px;")

        header_layout.addWidget(lbl_layer_title)
        header_layout.addWidget(self.lbl_project)
        header_layout.addStretch()

        self.lbl_lisensi = QLabel("", header_widget)
        self.lbl_lisensi.setStyleSheet(
            "background-color: #F7F6F6; color: #201F20; border: 1px solid #E0E0DF; "
            "border-radius: 4px; padding: 3px 8px; font-weight: 600; font-size: 11px;"
        )
        header_layout.addWidget(self.lbl_lisensi)

        self.btn_bayar = QPushButton("Upgrade Pro", header_widget)
        self.btn_bayar.setCursor(get_pointing_cursor())
        self.btn_bayar.setStyleSheet(
            "QPushButton { background-color: #2E5BFF; color: #FCFCFD; font-weight: 600; "
            "padding: 4px 12px; border-radius: 6px; border: none; font-size: 11px; } "
            "QPushButton:hover { background-color: #1E44D8; } "
            "QPushButton:pressed { background-color: #1737B8; }"
        )
        self.btn_bayar.clicked.connect(self._buka_dialog_pembayaran)
        header_layout.addWidget(self.btn_bayar)

        main_layout.addWidget(header_widget)

        splitter = QSplitter(get_horizontal(), self)

        scroll_left = QScrollArea(splitter)
        scroll_left.setWidgetResizable(True)
        no_frame = getattr(getattr(QFrame, "Shape", None), "NoFrame", getattr(QFrame, "NoFrame", 0))
        scroll_left.setFrameShape(no_frame)
        scroll_left.setMinimumWidth(310)

        left_widget = QWidget(scroll_left)
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 6, 0)
        left_layout.setSpacing(5)

        gb_layer = QGroupBox("1. Pilih Layer Sumber", left_widget)
        self.gb_layer = gb_layer
        gb_layer_layout = QVBoxLayout(gb_layer)
        self.gb_layer_layout = gb_layer_layout
        gb_layer_layout.setContentsMargins(8, 8, 8, 8)
        gb_layer_layout.setSpacing(3)

        lbl_kode = QLabel("Kode Gardu / Filter Cepat (Auto-Select Layer)", gb_layer)
        self.txt_filter_kode = QLineEdit(gb_layer)
        self.txt_filter_kode.setPlaceholderText("Contoh: GD001 (otomatis pilih 5 layer)")
        self.txt_filter_kode.setClearButtonEnabled(True)
        self.txt_filter_kode.setMinimumHeight(24)
        self.txt_filter_kode.setToolTip(
            "Ketik kode gardu atau nama grup/layer (misal GD001) untuk memilih otomatis Layer Gardu, APP, Tiang, JTR, dan SLTR."
        )
        self.txt_filter_kode.textChanged.connect(self._filter_layer_dengan_kode)
        self.txt_filter_kode.returnPressed.connect(
            lambda: self._filter_layer_dengan_kode(self.txt_filter_kode.text())
        )
        gb_layer_layout.addWidget(lbl_kode)
        gb_layer_layout.addWidget(self.txt_filter_kode)

        lbl_gardu = QLabel("Layer Gardu (GARDU_TRAFO)", gb_layer)
        self.cbo_gardu = QgsMapLayerComboBox(gb_layer)
        try:
            self.cbo_gardu.setFilters(QgsMapLayerProxyModel.PointLayer | QgsMapLayerProxyModel.PolygonLayer)
        except Exception:
            self.cbo_gardu.setFilters(QgsMapLayerProxyModel.PointLayer)
        self.cbo_gardu.setMinimumHeight(24)
        if hasattr(self.cbo_gardu, "setAllowEmptyLayer"):
            self.cbo_gardu.setAllowEmptyLayer(True)
        gb_layer_layout.addWidget(lbl_gardu)
        gb_layer_layout.addWidget(self.cbo_gardu)

        lbl_app = QLabel("Layer APP (kWh meter)", gb_layer)
        self.cbo_app = QgsMapLayerComboBox(gb_layer)
        self.cbo_app.setFilters(QgsMapLayerProxyModel.PointLayer)
        self.cbo_app.setMinimumHeight(24)
        if hasattr(self.cbo_app, "setAllowEmptyLayer"):
            self.cbo_app.setAllowEmptyLayer(True)
        gb_layer_layout.addWidget(lbl_app)
        gb_layer_layout.addWidget(self.cbo_app)

        lbl_tiang = QLabel("Layer Tiang TR (Opsional)", gb_layer)
        self.cbo_tiang = QgsMapLayerComboBox(gb_layer)
        self.cbo_tiang.setFilters(QgsMapLayerProxyModel.PointLayer)
        self.cbo_tiang.setMinimumHeight(24)
        if hasattr(self.cbo_tiang, "setAllowEmptyLayer"):
            self.cbo_tiang.setAllowEmptyLayer(True)
        if hasattr(self.cbo_tiang, "setShowDefaultOption"):
            self.cbo_tiang.setShowDefaultOption(True)
        gb_layer_layout.addWidget(lbl_tiang)
        gb_layer_layout.addWidget(self.cbo_tiang)

        lbl_jtr = QLabel("Layer JTR (Jaringan Tegangan Rendah)", gb_layer)
        self.cbo_jtr = QgsMapLayerComboBox(gb_layer)
        self.cbo_jtr.setFilters(QgsMapLayerProxyModel.LineLayer)
        self.cbo_jtr.setMinimumHeight(24)
        if hasattr(self.cbo_jtr, "setAllowEmptyLayer"):
            self.cbo_jtr.setAllowEmptyLayer(True)
        gb_layer_layout.addWidget(lbl_jtr)
        gb_layer_layout.addWidget(self.cbo_jtr)

        lbl_sltr = QLabel("Layer SLTR (Saluran Luar - Opsional)", gb_layer)
        self.cbo_sltr = QgsMapLayerComboBox(gb_layer)
        self.cbo_sltr.setFilters(QgsMapLayerProxyModel.LineLayer)
        self.cbo_sltr.setMinimumHeight(24)
        if hasattr(self.cbo_sltr, "setAllowEmptyLayer"):
            self.cbo_sltr.setAllowEmptyLayer(True)
        if hasattr(self.cbo_sltr, "setShowDefaultOption"):
            self.cbo_sltr.setShowDefaultOption(True)
        gb_layer_layout.addWidget(lbl_sltr)
        gb_layer_layout.addWidget(self.cbo_sltr)

        lbl_sumber = QLabel("Sumber Data", gb_layer)
        self.cbo_sumber_data = QComboBox(gb_layer)
        self.cbo_sumber_data.setMinimumHeight(24)
        self.cbo_sumber_data.addItems([
            "Layer Aktif Project QGIS",
            "GeoPackage (*.gpkg)",
            "File Geodatabase (*.gdb)",
            "Shapefile (*.shp)",
            "Excel (.xlsx) / CSV (.csv)",
        ])
        sumber_btn_row = QHBoxLayout()
        self.btn_muat_folder = QPushButton("Muat Folder / GDB...", gb_layer)
        self.btn_muat_folder.setMinimumHeight(25)
        self.btn_muat_folder.setToolTip("Pilih folder dataset (.gdb/.gpkg/.shp/.geojson) untuk memuat otomatis layer dengan simbol PLN")
        self.btn_muat_folder.clicked.connect(self._muat_dataset_folder)

        self.btn_muat_tabel = QPushButton("Muat dari Excel/CSV...", gb_layer)
        self.btn_muat_tabel.setMinimumHeight(25)
        self.btn_muat_tabel.setToolTip("Impor tabel koordinat Excel/CSV menjadi layer titik di QGIS")
        self.btn_muat_tabel.clicked.connect(self._muat_dari_excel_csv)

        sumber_btn_row.addWidget(self.btn_muat_folder)
        sumber_btn_row.addWidget(self.btn_muat_tabel)
        gb_layer_layout.addWidget(lbl_sumber)
        gb_layer_layout.addWidget(self.cbo_sumber_data)
        gb_layer_layout.addLayout(sumber_btn_row)

        left_layout.addWidget(gb_layer)

        gb_toleransi = QGroupBox("2. Pengaturan Toleransi", left_widget)
        tol_layout = QVBoxLayout(gb_toleransi)
        tol_layout.setContentsMargins(8, 8, 8, 8)
        tol_layout.setSpacing(3)

        lbl_tol_jtr = QLabel("Toleransi JTR → Gardu", gb_toleransi)
        spin_row_1 = QHBoxLayout()
        self.spin_jtr_gardu = QDoubleSpinBox(gb_toleransi)
        self.spin_jtr_gardu.setMinimumHeight(24)
        self.spin_jtr_gardu.setRange(0.0, 500.0)
        self.spin_jtr_gardu.setValue(50.0)
        self.spin_jtr_gardu.setSingleStep(0.5)
        self.spin_jtr_gardu.setToolTip(
            "Jarak toleransi auto-snapping JTR ke Gardu (default 50 m). "
            "Gardu atau komponen JTR yang belum tersambung tetap dicoba dihubungkan otomatis hingga 150 m "
            "(atau 250 m bila kode Gardu cocok)."
        )
        lbl_m1 = QLabel("meter", gb_toleransi)
        spin_row_1.addWidget(self.spin_jtr_gardu, 1)
        spin_row_1.addWidget(lbl_m1)
        tol_layout.addWidget(lbl_tol_jtr)
        tol_layout.addLayout(spin_row_1)

        lbl_tol_app = QLabel("Toleransi APP → Jaringan (Cover)", gb_toleransi)
        spin_row_3 = QHBoxLayout()
        self.spin_app_cover = QDoubleSpinBox(gb_toleransi)
        self.spin_app_cover.setMinimumHeight(24)
        self.spin_app_cover.setRange(0.0, 100.0)
        self.spin_app_cover.setValue(0.5)
        self.spin_app_cover.setSingleStep(0.1)
        lbl_m3 = QLabel("meter", gb_toleransi)
        spin_row_3.addWidget(self.spin_app_cover, 1)
        spin_row_3.addWidget(lbl_m3)
        tol_layout.addWidget(lbl_tol_app)
        tol_layout.addLayout(spin_row_3)

        lbl_tol_usul = QLabel("Jarak Maksimal Usulan SLTR", gb_toleransi)
        spin_row_4 = QHBoxLayout()
        self.spin_usulan_maks = QDoubleSpinBox(gb_toleransi)
        self.spin_usulan_maks.setMinimumHeight(24)
        self.spin_usulan_maks.setRange(0.0, 1000.0)
        self.spin_usulan_maks.setValue(50.0)
        self.spin_usulan_maks.setSingleStep(5.0)
        lbl_m4 = QLabel("meter", gb_toleransi)
        spin_row_4.addWidget(self.spin_usulan_maks, 1)
        spin_row_4.addWidget(lbl_m4)
        tol_layout.addWidget(lbl_tol_usul)
        tol_layout.addLayout(spin_row_4)

        lbl_crs_kerja = QLabel("CRS Kerja (Meter)", gb_toleransi)
        self.cbo_crs_kerja = QComboBox(gb_toleransi)
        self.cbo_crs_kerja.setMinimumHeight(24)
        self.cbo_crs_kerja.addItems([
            "Otomatis (UTM / CRS Proyeksi Layer)",
            "EPSG:32750 — WGS 84 / UTM zone 50S (Kaltim)",
            "EPSG:32650 — WGS 84 / UTM zone 50N (Kaltara)",
            "EPSG:3857 — WGS 84 / Pseudo-Mercator",
        ])
        tol_layout.addWidget(lbl_crs_kerja)
        tol_layout.addWidget(self.cbo_crs_kerja)

        left_layout.addWidget(gb_toleransi)

        gb_proses = QGroupBox("3. Proses yang Dijalankan", left_widget)
        vbox_proses = QVBoxLayout(gb_proses)
        vbox_proses.setContentsMargins(8, 8, 8, 8)
        vbox_proses.setSpacing(3)

        self.chk_snapping = QCheckBox("Auto-Snapping JTR ke Gardu", gb_proses)
        self.chk_snapping.setChecked(True)
        self.chk_anomali = QCheckBox("Deteksi Anomali APP", gb_proses)
        self.chk_anomali.setChecked(True)
        self.chk_styling = QCheckBox("Styling Visual Tematik PLN", gb_proses)
        self.chk_styling.setChecked(True)
        self.chk_group = QCheckBox("Kelompokkan ke Layer Group", gb_proses)
        self.chk_group.setChecked(True)
        self.chk_sltr_berantai = QCheckBox("SLTR Berantai Bercabang AI (Pola Master PLN)", gb_proses)
        self.chk_sltr_berantai.setChecked(True)

        vbox_proses.addWidget(self.chk_snapping)
        vbox_proses.addWidget(self.chk_anomali)
        vbox_proses.addWidget(self.chk_styling)
        vbox_proses.addWidget(self.chk_group)
        vbox_proses.addWidget(self.chk_sltr_berantai)

        left_layout.addWidget(gb_proses)
        left_layout.addStretch()
        scroll_left.setWidget(left_widget)

        right_widget = QWidget(splitter)
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(8, 0, 0, 0)
        right_layout.setSpacing(8)

        gb_preview = QGroupBox("Pratinjau Kanvas QGIS", right_widget)
        vbox_preview = QVBoxLayout(gb_preview)
        vbox_preview.setContentsMargins(6, 6, 6, 6)

        self.kanvas_preview = PratinjauKanvasWidget(gb_preview, iface=self.iface)
        vbox_preview.addWidget(self.kanvas_preview)
        right_layout.addWidget(gb_preview, 5)

        gb_log = QGroupBox("Log Proses", right_widget)
        vbox_log = QVBoxLayout(gb_log)
        vbox_log.setContentsMargins(6, 6, 6, 6)

        self.txt_log = QPlainTextEdit(gb_log)
        self.txt_log.setReadOnly(True)
        self.txt_log.setMinimumHeight(110)
        self.txt_log.setStyleSheet(
            "background-color: #111827; color: #F3F4F6; "
            "font-family: Consolas, 'Courier New', monospace; "
            "font-size: 11px; padding: 8px; border-radius: 4px; border: 1px solid #374151;"
        )
        vbox_log.addWidget(self.txt_log)

        self._tampilkan_log_awal()

        self.progress_bar = QProgressBar(gb_log)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(6)
        self.progress_bar.setStyleSheet(
            "QProgressBar { background-color: #1E293B; border-radius: 3px; border: none; } "
            "QProgressBar::chunk { background-color: #10B981; border-radius: 3px; }"
        )
        vbox_log.addWidget(self.progress_bar)

        right_layout.addWidget(gb_log, 5)

        splitter.addWidget(scroll_left)
        splitter.addWidget(right_widget)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 6)
        main_layout.addWidget(splitter, 1)

        bottom_widget = QWidget(self._content_container)
        bottom_layout = QHBoxLayout(bottom_widget)
        bottom_layout.setContentsMargins(0, 4, 0, 0)

        self.lbl_status = QLabel("Status: Siap. Pilih layer dan klik Jalankan Proses.", bottom_widget)
        self.lbl_status.setStyleSheet("font-weight: 500; color: #059669; font-size: 11px;")
        bottom_layout.addWidget(self.lbl_status)
        bottom_layout.addStretch()

        self.btn_jalankan = QPushButton("Jalankan Proses", bottom_widget)
        self.btn_jalankan.setStyleSheet(
            "QPushButton { background-color: #0078D7; color: white; font-weight: bold; "
            "padding: 7px 18px; border-radius: 4px; border: 1px solid #005A9E; font-size: 12px; } "
            "QPushButton:hover { background-color: #106EBE; } "
            "QPushButton:disabled { background-color: #94A3B8; border-color: #CBD5E1; }"
        )
        self.btn_jalankan.clicked.connect(self._jalankan_proses)
        bottom_layout.addWidget(self.btn_jalankan)

        self.btn_ekspor = QPushButton("Ekspor Hasil", bottom_widget)
        self.btn_ekspor.setStyleSheet("padding: 7px 14px; border-radius: 4px; font-size: 12px;")
        self.btn_ekspor.clicked.connect(self._ekspor_hasil)
        bottom_layout.addWidget(self.btn_ekspor)

        self.btn_laporan = QPushButton("Lihat Laporan", bottom_widget)
        self.btn_laporan.setStyleSheet("padding: 7px 14px; border-radius: 4px; font-size: 12px;")
        self.btn_laporan.clicked.connect(self._lihat_laporan)
        bottom_layout.addWidget(self.btn_laporan)

        self.btn_batal = QPushButton("Batal", bottom_widget)
        self.btn_batal.setStyleSheet("padding: 7px 14px; border-radius: 4px; font-size: 12px;")
        self.btn_batal.clicked.connect(self._klik_batal_tutup)
        bottom_layout.addWidget(self.btn_batal)

        main_layout.addWidget(bottom_widget)

        self._bangun_overlay_pembayaran()

        self.cbo_gardu.layerChanged.connect(self._validasi_input)
        self.cbo_jtr.layerChanged.connect(self._validasi_input)
        self.cbo_app.layerChanged.connect(self._validasi_input)
        if hasattr(self, "cbo_sltr"):
            self.cbo_sltr.layerChanged.connect(self._validasi_input)

        self._auto_deteksi_layer_pln()

        try:
            QgsProject.instance().layersAdded.connect(self._saat_layer_ditambahkan)
        except Exception:
            pass

    def _saat_layer_ditambahkan(self, *args):
        """Callback saat layer baru masuk ke project: perbarui pilihan dropdown otomatis."""
        if self.is_running:
            return
        try:
            kode = self.txt_filter_kode.text().strip() if hasattr(self, "txt_filter_kode") else ""
            if kode:
                self._filter_layer_dengan_kode(kode)
            else:
                self._auto_deteksi_layer_pln()
            self._validasi_input()
        except RuntimeError:
            # Dialog sudah dihapus oleh Qt
            pass

    # Nama layer keluaran plugin sendiri — tidak boleh dipilih sebagai layer sumber
    NAMA_LAYER_HASIL = {
        "app anomali", "sltr usulan", "sltr berantai usulan", "sltr terbaru", "sltr final",
        "penyambungan dangling", "jtr snapping", "jtr terbaru", "jtr final", "jtr & sltr terpadu",
        "gardu distribusi", "tiang tr",
    }

    @staticmethod
    def _tipe_geom(lyr) -> int:
        """Mengembalikan tipe geometri layer sebagai int (0=titik, 1=garis, 2=poligon, -1=lainnya)."""
        if not hasattr(lyr, "geometryType"):
            return -1
        gt = lyr.geometryType()
        val = getattr(gt, "value", gt)
        try:
            return int(val)
        except (TypeError, ValueError):
            return -1

    @staticmethod
    def _nama_grup_layer(lyr) -> str:
        """Mengembalikan rantai nama grup parent pada Layer Tree QGIS untuk layer ini."""
        try:
            root = QgsProject.instance().layerTreeRoot()
            if root is None:
                return ""
            node = root.findLayer(lyr.id())
            names = []
            parent = node.parent() if node is not None else None
            while parent is not None and parent != root:
                nama = parent.name() if hasattr(parent, "name") else ""
                if nama:
                    names.append(nama)
                parent = parent.parent()
            return " / ".join(reversed(names))
        except Exception:
            return ""

    def _pilih_layer_dari_kandidat(
        self,
        layers: list,
        paksa: bool = False,
        kode_prioritas: str = "",
        kosongkan_jika_tidak_ketemu: bool = False,
    ) -> dict:
        """Memilih 5 dropdown layer sumber sesuai urutan Gardu, APP, Tiang, JTR, SLTR lintas skema wilayah."""
        p_app = ["app", "kwh", "pelanggan", "meter"]
        p_gardu = ["gardu", "trafo", "transformer"]
        p_jtr = ["jtr", "sutr", "lvcable", "lv_cable", "sktr", "tegangan_rendah", "low_voltage"]
        p_sltr = ["sltr", "stltr", "stl-tr", "stl_tr", "sambungan_luar", "sambungan_rumah"]
        p_tiang = ["tiang", "pole", "tumpu"]

        def ada(nama, pola):
            return any(k in nama for k in pola)

        def cek_app(n):
            return ada(n, p_app) and not ada(n, p_gardu) and not ada(n, p_tiang)

        def cek_gardu(n):
            return ada(n, p_gardu) and not ada(n, p_tiang)

        def cek_tiang(n):
            return ada(n, p_tiang)

        def cek_jtr(n):
            return ada(n, p_jtr) and not cek_sltr(n) and "jtm" not in n and "mvcable" not in n

        def cek_sltr(n):
            return (
                ada(n, p_sltr) or n.startswith("sr_") or "_sr" in n or n == "sr"
            ) and "stltm" not in n

        peran = [
            ("gardu", self.cbo_gardu, (0, 2), cek_gardu, False),
            ("app", self.cbo_app, (0,), cek_app, False),
            ("tiang", getattr(self, "cbo_tiang", None), (0,), cek_tiang, True),
            ("jtr", self.cbo_jtr, (1,), cek_jtr, False),
            ("sltr", getattr(self, "cbo_sltr", None), (1,), cek_sltr, True),
        ]

        kode_low = kode_prioritas.strip().lower()

        def _kunci_urut(lyr):
            nl = lyr.name().lower()
            geom_prio = 0 if self._tipe_geom(lyr) in (0, 1) else 1
            if not kode_low:
                return (0, geom_prio, nl)
            gl = self._nama_grup_layer(lyr).lower()
            sl = (lyr.source() or "").lower() if hasattr(lyr, "source") else ""
            if kode_low in nl:
                rank = 0
            elif kode_low in gl:
                rank = 1
            elif kode_low in sl:
                rank = 2
            else:
                rank = 3
            return (rank, geom_prio, nl)

        terpilih = {}
        for nama_peran, cbo, tipe_set, cek, opsional in peran:
            if cbo is None:
                continue
            sekarang = cbo.currentLayer()
            if (
                not paksa
                and sekarang is not None
                and sekarang.name().strip().lower() not in self.NAMA_LAYER_HASIL
                and cek(sekarang.name().lower())
            ):
                terpilih[nama_peran] = sekarang
                continue

            kandidat = sorted(
                [l for l in layers if self._tipe_geom(l) in tipe_set and cek(l.name().lower())],
                key=_kunci_urut,
            )
            if kandidat:
                cbo.setLayer(kandidat[0])
                terpilih[nama_peran] = kandidat[0]
            elif opsional or kosongkan_jika_tidak_ketemu:
                cbo.setLayer(None)
        return terpilih

    def _auto_deteksi_layer_pln(self, paksa: bool = False):
        """Mendeteksi dan memilih layer secara otomatis berdasarkan pola nama layer PLN."""
        try:
            layers = [
                l for l in QgsProject.instance().mapLayers().values()
                if self._tipe_geom(l) in (0, 1, 2)
                and l.name().strip().lower() not in self.NAMA_LAYER_HASIL
            ]
        except Exception:
            return
        self._pilih_layer_dari_kandidat(layers, paksa=paksa)

    def _filter_layer_dengan_kode(self, teks: str = ""):
        """Memilih otomatis 5 layer sumber (Gardu, APP, Tiang, JTR, SLTR) sesuai kode filter."""
        if self.is_running:
            return
        kode = (teks or "").strip()
        if not kode:
            self._auto_deteksi_layer_pln(paksa=True)
            self._validasi_input()
            return

        try:
            semua_layer = [
                l for l in QgsProject.instance().mapLayers().values()
                if self._tipe_geom(l) in (0, 1, 2)
                and l.name().strip().lower() not in self.NAMA_LAYER_HASIL
            ]
        except Exception:
            return

        kode_low = kode.lower()
        cocok = []
        for l in semua_layer:
            nama_l = l.name().lower()
            grup_l = self._nama_grup_layer(l).lower()
            sumber_l = (l.source() or "").lower() if hasattr(l, "source") else ""
            if kode_low in nama_l or kode_low in grup_l or kode_low in sumber_l:
                cocok.append(l)

        if not cocok:
            self._validasi_input()
            self.lbl_status.setText(f"Status: Tidak ditemukan layer dengan kode '{kode}'.")
            self.lbl_status.setStyleSheet("font-weight: 500; color: #B45309; font-size: 11px;")
            return

        terpilih = self._pilih_layer_dari_kandidat(
            cocok,
            paksa=True,
            kode_prioritas=kode,
            kosongkan_jika_tidak_ketemu=True,
        )
        # Jika sub-folder/kode belum memiliki layer SLTR khusus, fallback ke layer SLTR di MASTER
        if "sltr" not in terpilih and getattr(self, "cbo_sltr", None) is not None:
            kandidat_master_sltr = []
            for l in semua_layer:
                if self._tipe_geom(l) != 1:
                    continue
                nl = l.name().lower()
                gl = self._nama_grup_layer(l).lower()
                is_sltr_master = (
                    any(p in nl for p in ("sltr", "stltr", "stl-tr", "stl_tr", "sambungan_luar", "sambungan_rumah"))
                    or nl.startswith("sr_")
                    or "_sr" in nl
                    or nl == "sr"
                ) and "stltm" not in nl
                if is_sltr_master and (
                    "master" in gl or nl in ("sltr_p", "sltr", "sltr_exportfeatures")
                ):
                    kandidat_master_sltr.append((0 if "master" in gl else 1, nl, l))
            if kandidat_master_sltr:
                kandidat_master_sltr.sort(key=lambda x: (x[0], x[1]))
                master_sltr = kandidat_master_sltr[0][2]
                self.cbo_sltr.setLayer(master_sltr)
                terpilih["sltr"] = master_sltr

        if "jtr" not in terpilih and getattr(self, "cbo_jtr", None) is not None:
            kandidat_master_jtr = []
            for l in semua_layer:
                if self._tipe_geom(l) != 1:
                    continue
                nl = l.name().lower()
                gl = self._nama_grup_layer(l).lower()
                is_jtr_master = any(p in nl for p in ("jtr", "sutr", "jaringan_tr", "kabel_tr"))
                if is_jtr_master and ("master" in gl or nl in ("jtr", "sutr", "jtr_exportfeatures")):
                    kandidat_master_jtr.append((0 if "master" in gl else 1, nl, l))
            if kandidat_master_jtr:
                kandidat_master_jtr.sort(key=lambda x: (x[0], x[1]))
                master_jtr = kandidat_master_jtr[0][2]
                self.cbo_jtr.setLayer(master_jtr)
                terpilih["jtr"] = master_jtr

        if "tiang" not in terpilih and getattr(self, "cbo_tiang", None) is not None:
            kandidat_master_tiang = []
            for l in semua_layer:
                if self._tipe_geom(l) != 0:
                    continue
                nl = l.name().lower()
                gl = self._nama_grup_layer(l).lower()
                is_tiang_master = any(p in nl for p in ("tiang", "pole"))
                if is_tiang_master and ("master" in gl or nl in ("tiang", "tiang_tr", "tiang_exportfeatures")):
                    kandidat_master_tiang.append((0 if "master" in gl else 1, nl, l))
            if kandidat_master_tiang:
                kandidat_master_tiang.sort(key=lambda x: (x[0], x[1]))
                master_tiang = kandidat_master_tiang[0][2]
                self.cbo_tiang.setLayer(master_tiang)
                terpilih["tiang"] = master_tiang

        self._validasi_input()
        if hasattr(self, "lbl_project"):
            self.lbl_project.setText(kode.upper())
        if len(terpilih) >= 3 and self.btn_jalankan.isEnabled():
            self.lbl_status.setText(
                f"Status: Kode '{kode.upper()}' auto-select aktif ({len(terpilih)} layer dipilih)."
            )
            self.lbl_status.setStyleSheet("font-weight: 500; color: #059669; font-size: 11px;")

    @staticmethod
    def _klon_memori_jika_spx_rusak(lyr_ogr: QgsVectorLayer) -> QgsVectorLayer:
        """Mengonversi layer FileGDB ke memory layer berindeks sehat bila .spx bermasalah."""
        if lyr_ogr is None or not lyr_ogr.isValid():
            return lyr_ogr
        cnt = lyr_ogr.featureCount()
        if cnt <= 0:
            return lyr_ogr
        first_f = next(lyr_ogr.getFeatures(), None)
        if first_f is None or first_f.geometry() is None or first_f.geometry().isEmpty():
            return lyr_ogr
        test_rect = QgsRectangle(first_f.geometry().boundingBox())
        test_rect.grow(5.0)
        if next(lyr_ogr.getFeatures(QgsFeatureRequest().setFilterRect(test_rect)), None) is not None:
            return lyr_ogr

        wkb_str = QgsWkbTypes.displayString(lyr_ogr.wkbType())
        crs_auth = pastikan_crs_layer(lyr_ogr).authid() or "EPSG:3857"
        mem = QgsVectorLayer(f"{wkb_str}?crs={crs_auth}", lyr_ogr.name(), "memory")
        pr = mem.dataProvider()
        new_fields = []
        idx_map = []
        for si, sf in enumerate(lyr_ogr.fields()):
            s_low = sf.name().lower()
            t_low = (sf.typeName() or "").lower()
            if s_low == "fid" or any(b in t_low for b in ("binary", "blob", "bytearray")):
                continue
            nf = QgsField(sf)
            if not (nf.isNumeric() if hasattr(nf, "isNumeric") else False) and "date" not in t_low and "time" not in t_low:
                nf.setLength(0)
            new_fields.append(nf)
            idx_map.append(si)
        pr.addAttributes(new_fields)
        mem.updateFields()

        batch = []
        for f in lyr_ogr.getFeatures():
            nf = QgsFeature(mem.fields())
            if f.geometry() is not None and not f.geometry().isNull():
                nf.setGeometry(QgsGeometry(f.geometry()))
            nf.setAttributes([f.attribute(si) for si in idx_map])
            batch.append(nf)
        tambah_fitur_memori_aman(mem, batch)
        return mem

    def _muat_dataset_folder(self):
        """Memuat berkas spasial (.gdb / .gpkg / .shp / .geojson) beserta simbol PLN ke QGIS."""
        default_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        if not os.path.exists(default_dir):
            default_dir = os.path.expanduser("~")

        folder_path = QFileDialog.getExistingDirectory(
            self,
            "Pilih Folder Dataset Jaringan PLN / File Geodatabase (.gdb)",
            default_dir,
        )
        if not folder_path:
            return
        self.last_source_dir = folder_path

        # Deteksi jika pengguna memilih folder .gdb langsung atau folder pembungkus dataset .gdb
        gdb_dir = None
        if folder_path.lower().endswith(".gdb"):
            nested = os.path.join(folder_path, os.path.basename(folder_path))
            gdb_dir = nested if os.path.isdir(nested) and not any(f.endswith(".gdbtable") for f in os.listdir(folder_path)) else folder_path
        else:
            for item in sorted(os.listdir(folder_path)):
                cand = os.path.join(folder_path, item)
                if os.path.isdir(cand) and item.lower().endswith(".gdb"):
                    nested = os.path.join(cand, item)
                    gdb_dir = nested if os.path.isdir(nested) and not any(f.endswith(".gdbtable") for f in os.listdir(cand)) else cand
                    break

        prj = QgsProject.instance()
        root = prj.layerTreeRoot()
        dimuat = 0

        def _deteksi_peran_layer(lyr_obj):
            hdrs = [fld.name() for fld in lyr_obj.fields()] if hasattr(lyr_obj, "fields") else []
            return deteksi_peran_dari_teks(lyr_obj.name()) or deteksi_peran_dari_kolom_master(hdrs)

        if gdb_dir is not None:
            try:
                from osgeo import ogr
                ds = ogr.Open(gdb_dir)
            except Exception:
                ds = None
            if ds is not None:
                nama_gdb = os.path.splitext(os.path.basename(gdb_dir))[0]
                grup_master = f"{nama_gdb}_Master"
                grp_obj = root.findGroup(grup_master) if root is not None else None
                while grp_obj is not None:
                    for node in grp_obj.findLayers():
                        if node.layer() is not None:
                            prj.removeMapLayer(node.layer().id())
                    (grp_obj.parent() or root).removeChildNode(grp_obj)
                    grp_obj = root.findGroup(grup_master)
                grp_obj = root.insertGroup(0, grup_master) if root is not None else None

                sublayers = []
                for li in range(ds.GetLayerCount()):
                    l_ogr = ds.GetLayer(li)
                    if l_ogr is not None and l_ogr.GetFeatureCount() > 0:
                        sublayers.append(l_ogr.GetName())
                ds = None

                # Urutkan agar titik di atas garis
                def _prio_sub(nm):
                    p = deteksi_peran_dari_teks(nm)
                    return {"APP": 0, "TIANG": 1, "GARDU": 2, "SLTR": 3, "JTR": 4}.get(p or "", 5)

                for sub_name in sorted(sublayers, key=_prio_sub):
                    lyr = QgsVectorLayer(f"{gdb_dir}|layername={sub_name}", sub_name, "ogr")
                    if not lyr.isValid() or lyr.geometryType() not in (0, 1, 2):
                        continue
                    lyr = self._klon_memori_jika_spx_rusak(lyr)
                    peran_sub = _deteksi_peran_layer(lyr)
                    if peran_sub:
                        terapkan_simbol_aset_pln(lyr, peran_sub)
                    if grp_obj is not None:
                        prj.addMapLayer(lyr, False)
                        grp_obj.addLayer(lyr)
                    else:
                        prj.addMapLayer(lyr)
                    dimuat += 1

        if dimuat == 0:
            for fname in sorted(os.listdir(folder_path)):
                if not fname.lower().endswith((".gpkg", ".shp", ".geojson")):
                    continue
                fpath = os.path.join(folder_path, fname)
                layer_name = os.path.splitext(fname)[0]
                lyr = QgsVectorLayer(fpath, layer_name, "ogr")
                if lyr.isValid():
                    peran_f = _deteksi_peran_layer(lyr)
                    if peran_f:
                        terapkan_simbol_aset_pln(lyr, peran_f)
                    prj.addMapLayer(lyr)
                    dimuat += 1

        if dimuat > 0:
            self._catat_log(f"Berhasil memuat {dimuat} layer dari folder: {os.path.basename(folder_path)}", "SUCCESS")
            self.lbl_project.setText(os.path.basename(folder_path))
            self._auto_deteksi_layer_pln(paksa=True)
            self._validasi_input()
        else:
            QMessageBox.warning(
                self,
                "Tidak Ada Layer",
                f"Tidak ditemukan berkas/layer valid (.gdb/.gpkg/.shp/.geojson) di dalam folder:\n{folder_path}",
            )

    def _muat_dari_excel_csv(self):
        """Membuka dialog impor Excel (.xlsx/.csv) & SINCAL ke layer titik/garis bersimbol PLN."""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Pilih Berkas Koordinat Lapangan / Ekspor SINCAL (Excel / CSV)",
            os.path.expanduser("~"),
            "Tabel Koordinat (*.xlsx *.xlsm *.csv *.xls);;Semua Berkas (*.*)",
        )
        if not file_path:
            return
        self.last_source_dir = os.path.dirname(os.path.abspath(file_path))

        sheets = baca_sheets_excel_csv(file_path)
        if not sheets:
            QMessageBox.critical(
                self,
                "Gagal Membuka Berkas",
                f"Berkas tidak memiliki tabel atau tidak dapat dibaca:\n{file_path}",
            )
            return

        format_sincal = is_format_sincal(sheets)
        sheet_names = list(sheets.keys())

        dlg_imp = QDialog(self)
        dlg_imp.setWindowTitle("Impor Koordinat Excel/CSV ke Layer Simbol PLN")
        dlg_imp.resize(440, 260)
        form = QFormLayout(dlg_imp)

        info_teks = (
            "Terdeteksi format ekspor SINCAL multi-sheet (Node + Line). "
            "Mode Otomatis akan membuat 5 layer bersimbol (Gardu, APP, Tiang, JTR, SLTR)."
            if format_sincal
            else "Pilih mode Otomatis untuk memisahkan Gardu/Tiang/APP/JTR/SLTR beserta simbol PLN."
        )
        lbl_info = QLabel(info_teks, dlg_imp)
        lbl_info.setWordWrap(True)
        lbl_info.setStyleSheet("color: #0F766E; font-weight: 500;")
        form.addRow(lbl_info)

        cbo_sheet = QComboBox(dlg_imp)
        cbo_sheet.addItem("Otomatis Semua Sheet (Multi-Sheet / SINCAL / Split Aset)")
        for sn in sheet_names:
            cbo_sheet.addItem(sn)

        cbo_peran = QComboBox(dlg_imp)
        cbo_peran.addItems([
            "OTOMATIS (Deteksi Gardu / Tiang / APP / JTR / SLTR)",
            "GARDU (Simbol Segitiga Kerucut Biru)",
            "TIANG (Simbol Titik Hitam Sederhana)",
            "APP (Simbol Titik Pelanggan)",
            "JTR (Garis Terang Sian Elektrik)",
            "SLTR (Garis Gelap Sambungan Luar)",
        ])

        cbo_x = QComboBox(dlg_imp)
        cbo_y = QComboBox(dlg_imp)
        cbo_crs = QComboBox(dlg_imp)
        cbo_crs.addItems([
            "Otomatis (Deteksi dari Koordinat)",
            "EPSG:4326 (WGS 84 Derajat)",
            "EPSG:3857 (Pseudo-Mercator)",
            "EPSG:32750 (UTM 50S Meter)",
        ])

        def _segarkan_kolom_sheet():
            mode_auto = cbo_sheet.currentIndex() == 0
            cbo_x.clear()
            cbo_y.clear()
            cbo_x.setEnabled(not mode_auto)
            cbo_y.setEnabled(not mode_auto)
            if mode_auto:
                cbo_x.addItem("(Deteksi Otomatis per Sheet)")
                cbo_y.addItem("(Deteksi Otomatis per Sheet)")
                return
            sn = cbo_sheet.currentText()
            hdrs, _ = sheets.get(sn, ([], []))
            cbo_x.addItems(hdrs)
            cbo_y.addItems(hdrs)
            info_k = deteksi_kolom_koordinat(hdrs)
            if info_k["x"] and info_k["x"] in hdrs:
                cbo_x.setCurrentText(info_k["x"])
            if info_k["y"] and info_k["y"] in hdrs:
                cbo_y.setCurrentText(info_k["y"])

        cbo_sheet.currentIndexChanged.connect(_segarkan_kolom_sheet)
        _segarkan_kolom_sheet()

        form.addRow("Sumber Sheet:", cbo_sheet)
        form.addRow("Jenis Aset & Simbol:", cbo_peran)
        form.addRow("Kolom Bujur / X:", cbo_x)
        form.addRow("Kolom Lintang / Y:", cbo_y)
        form.addRow("CRS Koordinat:", cbo_crs)

        btn_row = QHBoxLayout()
        btn_ok = QPushButton("Buat Layer Bersimbol", dlg_imp)
        btn_cancel = QPushButton("Batal", dlg_imp)
        btn_ok.clicked.connect(dlg_imp.accept)
        btn_cancel.clicked.connect(dlg_imp.reject)
        btn_row.addWidget(btn_ok)
        btn_row.addWidget(btn_cancel)
        form.addRow(btn_row)

        eq_fn = getattr(dlg_imp, "exec", getattr(dlg_imp, "exec_", None))
        if not eq_fn or eq_fn() != getattr(QDialog, "Accepted", 1):
            return

        sheet_pilih = None if cbo_sheet.currentIndex() == 0 else cbo_sheet.currentText()
        col_x_ov = None if sheet_pilih is None else cbo_x.currentText()
        col_y_ov = None if sheet_pilih is None else cbo_y.currentText()
        crs_teks = cbo_crs.currentText()
        crs_ov = crs_teks.split(" ")[0] if crs_teks.startswith("EPSG:") else None
        peran_teks = cbo_peran.currentText().split(" ")[0].strip().upper()
        peran_ov = None if peran_teks == "OTOMATIS" else peran_teks

        layer_dibuat = impor_tabel_koordinat_otomatis(
            file_path=file_path,
            sheet_terpilih=sheet_pilih,
            col_x_override=col_x_ov,
            col_y_override=col_y_ov,
            crs_override=crs_ov,
            peran_override=peran_ov,
        )
        if not layer_dibuat:
            QMessageBox.warning(
                self,
                "Tidak Ada Koordinat Valid",
                "Tidak ditemukan kolom koordinat (LAT/LONG, X/Y, atau WKT) yang valid pada berkas Excel/CSV.",
            )
            return

        nama_dasar = os.path.splitext(os.path.basename(file_path))[0]
        prj = QgsProject.instance()
        root = prj.layerTreeRoot()
        nama_grup = f"{nama_dasar}_Excel"
        grup_lama = root.findGroup(nama_grup) if root is not None and hasattr(root, "findGroup") else None
        while grup_lama is not None:
            for node in grup_lama.findLayers():
                lyr_l = node.layer()
                if lyr_l is not None and lyr_l.providerType() == "memory":
                    prj.removeMapLayer(lyr_l.id())
            parent_g = grup_lama.parent() or root
            parent_g.removeChildNode(grup_lama)
            grup_lama = root.findGroup(nama_grup)

        grup_excel = root.insertGroup(0, nama_grup) if root is not None else None
        urutan_tampil = ["APP", "TIANG", "GARDU", "SLTR", "JTR"]
        kunci_urut = [k for k in urutan_tampil if k in layer_dibuat] + [
            k for k in layer_dibuat if k not in urutan_tampil
        ]
        ringkasan_impor = []
        for k in kunci_urut:
            lyr = layer_dibuat[k]
            if lyr is None or not lyr.isValid():
                continue
            if grup_excel is not None:
                prj.addMapLayer(lyr, False)
                grup_excel.addLayer(lyr)
            else:
                prj.addMapLayer(lyr)
            ringkasan_impor.append(f"- {lyr.name()} ({lyr.featureCount()} fitur)")

        peta_combo = {
            "GARDU": self.cbo_gardu,
            "APP": self.cbo_app,
            "TIANG": getattr(self, "cbo_tiang", None),
            "JTR": self.cbo_jtr,
            "SLTR": getattr(self, "cbo_sltr", None),
        }
        for k, cbo in peta_combo.items():
            if cbo is not None and k in layer_dibuat and layer_dibuat[k] is not None:
                cbo.setLayer(layer_dibuat[k])

        if hasattr(self, "lbl_project"):
            self.lbl_project.setText(nama_dasar)
        self._validasi_input()
        self._catat_log(
            f"Berhasil mengimpor {len(ringkasan_impor)} layer bersimbol dari '{os.path.basename(file_path)}': "
            + ", ".join(ringkasan_impor),
            "SUCCESS",
        )
        QMessageBox.information(
            self,
            "Impor Excel/CSV Selesai",
            f"Layer koordinat & simbol PLN berhasil dibuat ke grup '{nama_grup}':\n\n"
            + "\n".join(ringkasan_impor),
        )

    def _tampilkan_log_awal(self):
        """Menampilkan teks contoh alur log pada kotak log proses."""
        log_sample = [
            ("[12:04:01] Membaca layer APP, JTR/SLTR, Gardu...", "#F3F4F6"),
            ("[12:04:02] Memvalidasi data sumber non-destruktif...", "#F3F4F6"),
            ("[12:04:03] Validasi data selesai. 0 baris data bermasalah.", "#F3F4F6"),
            ("[12:04:05] Graf jaringan terbentuk. Komponen aktif terdeteksi.", "#F3F4F6"),
            ("[12:04:07] Auto-snapping JTR Final ke Gardu & rapatkan celah siap dijalankan.", "#F3F4F6"),
            ("[12:04:09] Deteksi anomali APP: verifikasi titik tidak terhubung.", "#F3F4F6"),
            ("[12:04:12] Pembentukan SLTR Final berantai ke jaringan aktif.", "#F3F4F6"),
            ("[12:04:13] Sinkronisasi T-junction JTR Final ↔ SLTR Final.", "#F3F4F6"),
            ("[12:04:14] Styling tematik & Layer Group siap dibentuk.", "#F3F4F6"),
            ("[12:04:14] Siap. Klik tombol 'Jalankan Proses' untuk memulai.", "#34D399"),
        ]
        self.txt_log.clear()
        for text, color in log_sample:
            self.txt_log.appendHtml(f"<span style='color: {color};'>{text}</span>")

    def _catat_log(self, pesan: str, level: str = "INFO"):
        """Menambahkan baris log bertimestamp ke area teks log."""
        timestamp = datetime.now().strftime("%H:%M:%S")
        prefix = f"[{timestamp}] "
        warna = "#F3F4F6"
        if level == "SUCCESS":
            warna = "#34D399"
        elif level == "WARNING":
            warna = "#FBBF24"
        elif level == "ERROR":
            warna = "#F87171"
        elif level == "INFO_HIGHLIGHT":
            warna = "#38BDF8"

        self.txt_log.appendHtml(
            f"<span style='color: #9CA3AF;'>{prefix}</span>"
            f"<span style='color: {warna};'>{pesan}</span>"
        )
        self.txt_log.verticalScrollBar().setValue(
            self.txt_log.verticalScrollBar().maximum()
        )

    def _validasi_input(self):
        """Memvalidasi kelengkapan layer wajib (Gardu, JTR, APP)."""
        layer_gardu = self.cbo_gardu.currentLayer()
        layer_jtr = self.cbo_jtr.currentLayer()
        layer_app = self.cbo_app.currentLayer()
        layer_sltr = self.cbo_sltr.currentLayer() if hasattr(self, "cbo_sltr") else None

        siap = (layer_gardu is not None) and (layer_app is not None) and ((layer_jtr is not None) or (layer_sltr is not None))
        if not self.is_running:
            self.btn_jalankan.setEnabled(siap)
            if siap and not self.manajer_lisensi.boleh_jalankan():
                sisa_waktu = self.manajer_lisensi.teks_waktu_tunggu_reset()
                self.lbl_status.setText(
                    f"Status: Kuota gratis {BATAS_KUOTA_GRATIS}x habis. Pulih dalam {sisa_waktu} lagi atau Upgrade Pro."
                )
                self.lbl_status.setStyleSheet("font-weight: 500; color: #DC2626; font-size: 11px;")
            elif siap:
                self.lbl_status.setText("Status: Layer wajib lengkap. Siap menjalankan pipeline.")
                self.lbl_status.setStyleSheet("font-weight: 500; color: #059669; font-size: 11px;")
            else:
                self.lbl_status.setText("Status: Harap pilih layer Gardu, APP, dan JTR.")
                self.lbl_status.setStyleSheet("font-weight: 500; color: #B45309; font-size: 11px;")

    def _perbarui_tampilan_lisensi(self):
        """Memperbarui badge kuota gratis (5x) atau status Lisensi Pro di header dialog."""
        if not hasattr(self, "lbl_lisensi"):
            return
        if self.manajer_lisensi.is_pro():
            pemilik = self.manajer_lisensi.pemilik_lisensi() or "Pro"
            self.lbl_lisensi.setText(f"Lisensi: PRO ({pemilik})")
            self.lbl_lisensi.setStyleSheet(
                "background-color: #EAF7F0; color: #0F6B3E; border: 1px solid #B8DFC9; "
                "border-radius: 4px; padding: 3px 8px; font-weight: 600; font-size: 11px;"
            )
            if hasattr(self, "btn_bayar"):
                self.btn_bayar.setText("Kelola Lisensi")
                self.btn_bayar.setStyleSheet(
                    "QPushButton { background-color: #FFFFFF; color: #201F20; font-weight: 600; "
                    "padding: 4px 12px; border-radius: 6px; border: 1px solid #767574; font-size: 11px; } "
                    "QPushButton:hover { background-color: #F7F6F6; }"
                )
        else:
            sisa = self.manajer_lisensi.sisa_kuota()
            if sisa > 1:
                bg, fg, bd = "#F7F6F6", "#201F20", "#E0E0DF"
            elif sisa == 1:
                bg, fg, bd = "#FFF3EB", "#9A3412", "#F0C3A5"
            else:
                bg, fg, bd = "#FEF2F2", "#991B1B", "#FECACA"
            self.lbl_lisensi.setText(f"Kuota Gratis: {sisa}/{BATAS_KUOTA_GRATIS} hari ini")
            self.lbl_lisensi.setStyleSheet(
                f"background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
                "border-radius: 4px; padding: 3px 8px; font-weight: 600; font-size: 11px;"
            )
            if hasattr(self, "btn_bayar"):
                self.btn_bayar.setText("Upgrade Pro")
                self.btn_bayar.setStyleSheet(
                    "QPushButton { background-color: #2E5BFF; color: #FCFCFD; font-weight: 600; "
                    "padding: 4px 12px; border-radius: 6px; border: none; font-size: 11px; } "
                    "QPushButton:hover { background-color: #1E44D8; } "
                    "QPushButton:pressed { background-color: #1737B8; }"
                )

        self._sinkronkan_overlay_blur()

    @staticmethod
    def _set_feedback_lisensi(lbl: QLabel, teks: str = "", is_error: bool = False) -> None:
        """Menampilkan umpan balik validasi lisensi secara inline tanpa pop-up berlebih."""
        if not teks:
            lbl.hide()
            lbl.setText("")
            return
        if is_error:
            bg, fg, bd = "#FEF2F2", "#991B1B", "#FECACA"
        else:
            bg, fg, bd = "#EAF7F0", "#0F6B3E", "#B8DFC9"
        lbl.setText(teks)
        lbl.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
            "border-radius: 6px; padding: 7px 10px; font-size: 11px; font-weight: 600;"
        )
        lbl.show()

    def _buat_baris_device_id(self, parent: QWidget) -> QHBoxLayout:
        """Membuat baris ID Perangkat (1 Device) beserta tombol salin inline."""
        dev_id = self.manajer_lisensi.id_perangkat()
        row_dev = QHBoxLayout()
        row_dev.setSpacing(8)

        lbl_dev = QLabel(
            f"ID Perangkat: <span style='font-family: Consolas, monospace; font-weight: 700;'>{dev_id}</span>",
            parent,
        )
        lbl_dev.setStyleSheet(
            "font-size: 11px; color: #201F20; background-color: #F7F6F6; "
            "border: 1px solid #E0E0DF; border-radius: 6px; padding: 6px 10px;"
        )

        btn_salin = QPushButton("Salin ID", parent)
        btn_salin.setCursor(get_pointing_cursor())
        btn_salin.setStyleSheet(_STYLE_BTN_OUTLINE)

        def _salin_id():
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(dev_id)
            btn_salin.setText("Tersalin")
            self._catat_log(f"ID Perangkat '{dev_id}' disalin ke clipboard.", "INFO")

        btn_salin.clicked.connect(_salin_id)
        row_dev.addWidget(lbl_dev, 1)
        row_dev.addWidget(btn_salin)
        return row_dev

    def _bangun_overlay_pembayaran(self):
        """Membangun overlay paywall di tengah layar saat kuota habis atau dataset besar."""
        self._overlay_kunci = QWidget(self)
        self._overlay_kunci.setObjectName("overlayPembayaranPro")
        self._overlay_kunci.setStyleSheet("QWidget#overlayPembayaranPro { background-color: rgba(20, 19, 20, 175); }")

        overlay_lay = QVBoxLayout(self._overlay_kunci)
        align_center = getattr(getattr(Qt, "AlignmentFlag", None), "AlignCenter", getattr(Qt, "AlignCenter", 0x84))
        overlay_lay.setAlignment(align_center)

        card = QFrame(self._overlay_kunci)
        card.setObjectName("kartuPaywallPro")
        card.setFixedWidth(440)
        card.setStyleSheet(
            "QFrame#kartuPaywallPro { background-color: #FFFFFF; border-radius: 8px; border: 1px solid #E0E0DF; }"
        )
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(26, 24, 26, 24)
        card_lay.setSpacing(10)

        self._lbl_overlay_tag = QLabel("Kuota Harian Habis", card)
        self._lbl_overlay_tag.setStyleSheet(
            "background-color: #FEF2F2; color: #991B1B; border: 1px solid #FECACA; "
            "border-radius: 4px; padding: 3px 8px; font-size: 11px; font-weight: 600;"
        )
        self._lbl_overlay_tag.setSizePolicy(
            getattr(QSizePolicy, "Maximum", 0), getattr(QSizePolicy, "Fixed", 0)
        ) if "QSizePolicy" in globals() else None
        card_lay.addWidget(self._lbl_overlay_tag, 0, get_align_left())

        self._lbl_overlay_judul = QLabel(f"Kuota Gratis Hari Ini ({BATAS_KUOTA_GRATIS}/{BATAS_KUOTA_GRATIS}) Habis", card)
        self._lbl_overlay_judul.setWordWrap(True)
        self._lbl_overlay_judul.setStyleSheet("font-size: 16px; font-weight: 700; color: #201F20; border: none;")
        self._lbl_overlay_judul.setAlignment(get_align_left())
        card_lay.addWidget(self._lbl_overlay_judul)

        self._lbl_overlay_ket = QLabel(
            "Kuota gratis akan pulih otomatis pukul 00:00, atau upgrade ke Lisensi Pro untuk akses tanpa batas pada 1 perangkat.",
            card,
        )
        self._lbl_overlay_ket.setWordWrap(True)
        self._lbl_overlay_ket.setAlignment(get_align_left())
        self._lbl_overlay_ket.setStyleSheet("font-size: 12px; color: #494949; border: none;")
        card_lay.addWidget(self._lbl_overlay_ket)

        card_lay.addLayout(self._buat_baris_device_id(card))

        self.btn_bayar_overlay = QPushButton("Bayar via Midtrans", card)
        self.btn_bayar_overlay.setCursor(get_pointing_cursor())
        self.btn_bayar_overlay.setStyleSheet(_STYLE_BTN_BAYAR)
        self.btn_bayar_overlay.clicked.connect(
            lambda: buka_halaman_pembayaran(ambil_url_pembayaran(self.manajer_lisensi.id_perangkat()))
        )
        card_lay.addWidget(self.btn_bayar_overlay)

        pemisah = QFrame(card)
        pemisah.setFrameShape(get_hline())
        pemisah.setStyleSheet("background-color: #E0E0DF; max-height: 1px; border: none; margin: 4px 0;")
        card_lay.addWidget(pemisah)

        lbl_kode_overlay = QLabel("Kode Lisensi", card)
        lbl_kode_overlay.setStyleSheet("font-size: 12px; font-weight: 600; color: #201F20; border: none;")
        card_lay.addWidget(lbl_kode_overlay)

        self.txt_kode_overlay = QLineEdit(card)
        self.txt_kode_overlay.setPlaceholderText("Contoh: GC-SBX-A1B2C3D4-9F2A-7C8E10 atau GC-PRO-2026-PLN1")
        self.txt_kode_overlay.setStyleSheet(_STYLE_INPUT_LISENSI)
        card_lay.addWidget(self.txt_kode_overlay)

        self._lbl_overlay_feedback = QLabel("", card)
        self._lbl_overlay_feedback.setWordWrap(True)
        self._lbl_overlay_feedback.hide()
        card_lay.addWidget(self._lbl_overlay_feedback)

        self.btn_aktifkan_overlay = QPushButton("Aktifkan Lisensi", card)
        self.btn_aktifkan_overlay.setCursor(get_pointing_cursor())
        self.btn_aktifkan_overlay.setStyleSheet(_STYLE_BTN_AKTIVASI)

        def _aktifkan_dari_overlay():
            ok, msg = self.manajer_lisensi.aktivasi_lisensi(self.txt_kode_overlay.text())
            if ok:
                self._set_feedback_lisensi(self._lbl_overlay_feedback, "")
                self._perbarui_tampilan_lisensi()
                self._validasi_input()
                self._catat_log(msg, "SUCCESS")
                QMessageBox.information(self, "Aktivasi Berhasil", msg)
            else:
                self._set_feedback_lisensi(self._lbl_overlay_feedback, msg, is_error=True)

        self.btn_aktifkan_overlay.clicked.connect(_aktifkan_dari_overlay)
        card_lay.addWidget(self.btn_aktifkan_overlay)

        overlay_lay.addWidget(card)
        self._overlay_kunci.setGeometry(self.rect())
        self._overlay_kunci.hide()

    def _sinkronkan_overlay_blur(self, pesan_khusus: Optional[str] = None, paksa_tampil: bool = False):
        """Mengaktifkan efek blur dan overlay tengah layar bila kuota habis atau melebihi batas gratis."""
        if not hasattr(self, "_content_container") or not hasattr(self, "_overlay_kunci"):
            return
        terkunci = paksa_tampil or (not self.manajer_lisensi.boleh_jalankan())
        if terkunci:
            if hasattr(self, "_lbl_overlay_judul") and hasattr(self, "_lbl_overlay_ket"):
                if pesan_khusus:
                    if hasattr(self, "_lbl_overlay_tag"):
                        self._lbl_overlay_tag.setText("Batas Paket Gratis")
                    self._lbl_overlay_judul.setText("Dataset Skala Besar Membutuhkan Pro")
                    self._lbl_overlay_ket.setText(pesan_khusus)
                else:
                    sisa_waktu = self.manajer_lisensi.teks_waktu_tunggu_reset()
                    if hasattr(self, "_lbl_overlay_tag"):
                        self._lbl_overlay_tag.setText("Kuota Harian Habis")
                    self._lbl_overlay_judul.setText(f"Kuota Gratis Hari Ini ({BATAS_KUOTA_GRATIS}/{BATAS_KUOTA_GRATIS}) Habis")
                    self._lbl_overlay_ket.setText(
                        f"Kuota gratis pulih otomatis dalam {sisa_waktu} lagi (pukul 00:00). "
                        "Upgrade ke Pro untuk memproses data master tanpa batas pada 1 perangkat."
                    )
            blur = QGraphicsBlurEffect(self._content_container)
            blur.setBlurRadius(8.0)
            self._content_container.setGraphicsEffect(blur)
            self._content_container.setEnabled(False)
            self._overlay_kunci.setGeometry(self.rect())
            self._overlay_kunci.show()
            self._overlay_kunci.raise_()
        else:
            self._content_container.setGraphicsEffect(None)
            self._content_container.setEnabled(True)
            self._overlay_kunci.hide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "_overlay_kunci"):
            self._overlay_kunci.setGeometry(self.rect())

    def _buka_dialog_pembayaran(self):
        """Membuka jendela pembayaran Pro dengan widget kuota & jam hitung mundur reset."""
        dlg = QDialog(self)
        dlg.setWindowTitle("Upgrade GeoConnect-AI Pro")
        dlg.resize(440, 355)
        dlg.setStyleSheet("QDialog { background-color: #FFFFFF; }")
        v_lay = QVBoxLayout(dlg)
        v_lay.setContentsMargins(20, 18, 20, 18)
        v_lay.setSpacing(12)

        is_pro = self.manajer_lisensi.is_pro()

        # Baris 2 Widget Stat: Kiri = Sisa Kuota, Kanan = Widget Jam Reset / Masa Aktif
        cards_row = QHBoxLayout()
        cards_row.setSpacing(10)

        card_kuota = QFrame(dlg)
        card_kuota.setObjectName("kartuSisaKuota")
        if is_pro:
            card_kuota.setStyleSheet(
                "QFrame#kartuSisaKuota { background-color: #EAF7F0; border: 1px solid #B8DFC9; border-radius: 8px; }"
            )
            lbl_k_judul_col = "#0F6B3E"
            lbl_k_val_col = "#0F6B3E"
            k_judul = "STATUS LISENSI"
            k_nilai = "PRO"
            k_sub = self.manajer_lisensi.pemilik_lisensi() or "Aktif"
            sisa = BATAS_KUOTA_GRATIS
            bar_col = "#0F6B3E"
        else:
            sisa = self.manajer_lisensi.sisa_kuota()
            if sisa <= 0:
                bg_k, bd_k, lbl_k_val_col, bar_col = "#FEF2F2", "#FECACA", "#991B1B", "#991B1B"
            elif sisa == 1:
                bg_k, bd_k, lbl_k_val_col, bar_col = "#FFF3EB", "#F0C3A5", "#9A3412", "#9A3412"
            else:
                bg_k, bd_k, lbl_k_val_col, bar_col = "#F7F6F6", "#E0E0DF", "#201F20", "#2E5BFF"
            card_kuota.setStyleSheet(
                f"QFrame#kartuSisaKuota {{ background-color: {bg_k}; border: 1px solid {bd_k}; border-radius: 8px; }}"
            )
            lbl_k_judul_col = "#606060"
            k_judul = "SISA KUOTA HARI INI"
            k_nilai = f"{sisa}/{BATAS_KUOTA_GRATIS}"
            k_sub = "Proses gratis tersisa"

        lay_k = QVBoxLayout(card_kuota)
        lay_k.setContentsMargins(14, 12, 14, 12)
        lay_k.setSpacing(4)

        lbl_k_top = QLabel(k_judul, card_kuota)
        lbl_k_top.setStyleSheet(f"font-size: 10px; font-weight: 700; color: {lbl_k_judul_col}; border: none; background: transparent;")
        lay_k.addWidget(lbl_k_top)

        lbl_k_num = QLabel(k_nilai, card_kuota)
        lbl_k_num.setStyleSheet(f"font-size: 22px; font-weight: 700; color: {lbl_k_val_col}; border: none; background: transparent;")
        lay_k.addWidget(lbl_k_num)

        bar_k = QProgressBar(card_kuota)
        bar_k.setRange(0, BATAS_KUOTA_GRATIS)
        bar_k.setValue(BATAS_KUOTA_GRATIS if is_pro else sisa)
        bar_k.setTextVisible(False)
        bar_k.setFixedHeight(5)
        bar_k.setStyleSheet(
            "QProgressBar { background-color: #E0E0DF; border-radius: 2px; border: none; } "
            f"QProgressBar::chunk {{ background-color: {bar_col}; border-radius: 2px; }}"
        )
        lay_k.addWidget(bar_k)

        lbl_k_bot = QLabel(k_sub, card_kuota)
        lbl_k_bot.setStyleSheet(f"font-size: 10px; font-weight: 500; color: {lbl_k_judul_col}; border: none; background: transparent;")
        lay_k.addWidget(lbl_k_bot)
        cards_row.addWidget(card_kuota, 1)

        # Widget Jam Reset / Masa Aktif Tersendiri
        card_jam = QFrame(dlg)
        card_jam.setObjectName("kartuJamReset")
        card_jam.setStyleSheet(
            "QFrame#kartuJamReset { background-color: #141314; border: 1px solid #2B2A2B; border-radius: 8px; }"
        )
        lay_j = QVBoxLayout(card_jam)
        lay_j.setContentsMargins(14, 12, 14, 12)
        lay_j.setSpacing(4)

        lbl_j_top = QLabel("MASA AKTIF" if is_pro else "PULIH PUKUL 00:00", card_jam)
        lbl_j_top.setStyleSheet("font-size: 10px; font-weight: 700; color: #C9C8CC; border: none; background: transparent;")
        lay_j.addWidget(lbl_j_top)

        lbl_j_clock = QLabel("Unlimited" if is_pro else "--:--:--", card_jam)
        lbl_j_clock.setStyleSheet(
            "font-family: Consolas, 'Courier New', monospace; font-size: 21px; font-weight: 700; "
            "color: #FCFCFD; border: none; background: transparent;"
        )
        lay_j.addWidget(lbl_j_clock)

        lbl_j_bot = QLabel("1 Perangkat Aktif" if is_pro else "Jam : Menit : Detik", card_jam)
        lbl_j_bot.setStyleSheet("font-size: 10px; font-weight: 500; color: #C9C8CC; border: none; background: transparent;")
        lay_j.addWidget(lbl_j_bot)
        cards_row.addWidget(card_jam, 1)

        v_lay.addLayout(cards_row)

        if not is_pro:
            def _perbarui_jam_reset():
                sekarang = datetime.now()
                tengah_malam = datetime.combine(sekarang.date() + timedelta(days=1), datetime.min.time())
                total_detik = max(0, int((tengah_malam - sekarang).total_seconds()))
                jam, sisa_d = divmod(total_detik, 3600)
                menit, detik = divmod(sisa_d, 60)
                lbl_j_clock.setText(f"{jam:02d}:{menit:02d}:{detik:02d}")

            _perbarui_jam_reset()
            timer_reset = QTimer(dlg)
            timer_reset.setInterval(1000)
            timer_reset.timeout.connect(_perbarui_jam_reset)
            timer_reset.start()
            dlg.finished.connect(timer_reset.stop)

        v_lay.addLayout(self._buat_baris_device_id(dlg))

        btn_chrome = QPushButton("Bayar via Midtrans", dlg)
        btn_chrome.setCursor(get_pointing_cursor())
        btn_chrome.setStyleSheet(_STYLE_BTN_BAYAR)

        def _klik_bayar_chrome():
            target_url = ambil_url_pembayaran(self.manajer_lisensi.id_perangkat())
            ok = buka_halaman_pembayaran(target_url)
            if ok:
                self._catat_log(f"Membuka halaman pembayaran Midtrans di browser: {target_url}", "INFO_HIGHLIGHT")
            else:
                self._set_feedback_lisensi(
                    lbl_feedback,
                    f"Gagal membuka browser otomatis. Buka tautan ini di Chrome: {target_url}",
                    is_error=True,
                )

        btn_chrome.clicked.connect(_klik_bayar_chrome)
        v_lay.addWidget(btn_chrome)

        lbl_kode = QLabel("Kode Lisensi", dlg)
        lbl_kode.setStyleSheet("font-size: 12px; font-weight: 600; color: #201F20;")
        v_lay.addWidget(lbl_kode)

        txt_kode = QLineEdit(dlg)
        txt_kode.setPlaceholderText("Contoh: GC-SBX-A1B2C3D4-9F2A-7C8E10 atau GC-PRO-2026-PLN1")
        txt_kode.setStyleSheet(_STYLE_INPUT_LISENSI)
        v_lay.addWidget(txt_kode)

        lbl_feedback = QLabel("", dlg)
        lbl_feedback.setWordWrap(True)
        lbl_feedback.hide()
        v_lay.addWidget(lbl_feedback)

        row_btn = QHBoxLayout()
        row_btn.setSpacing(8)
        btn_aktifkan = QPushButton("Aktifkan Lisensi", dlg)
        btn_aktifkan.setCursor(get_pointing_cursor())
        btn_aktifkan.setStyleSheet(_STYLE_BTN_AKTIVASI)

        btn_tutup = QPushButton("Tutup", dlg)
        btn_tutup.setCursor(get_pointing_cursor())
        btn_tutup.setStyleSheet(_STYLE_BTN_OUTLINE)

        def _klik_aktifkan():
            ok, msg = self.manajer_lisensi.aktivasi_lisensi(txt_kode.text())
            if ok:
                self._set_feedback_lisensi(lbl_feedback, "")
                self._perbarui_tampilan_lisensi()
                self._validasi_input()
                self._catat_log(msg, "SUCCESS")
                QMessageBox.information(dlg, "Aktivasi Berhasil", msg)
                dlg.accept()
            else:
                self._set_feedback_lisensi(lbl_feedback, msg, is_error=True)

        btn_aktifkan.clicked.connect(_klik_aktifkan)
        btn_tutup.clicked.connect(dlg.reject)
        row_btn.addStretch()
        row_btn.addWidget(btn_tutup)
        row_btn.addWidget(btn_aktifkan)
        v_lay.addLayout(row_btn)

        eq_fn = getattr(dlg, "exec", getattr(dlg, "exec_", None))
        if eq_fn:
            eq_fn()

    def _simpan_pengaturan(self):
        """Menyimpan pengaturan pengguna terakhir ke QgsSettings."""
        self.settings.setValue("GeoConnectAI/settings_ver", 4)
        self.settings.setValue("GeoConnectAI/jtr_gardu_m", self.spin_jtr_gardu.value())
        self.settings.setValue("GeoConnectAI/app_cover_m", self.spin_app_cover.value())
        self.settings.setValue("GeoConnectAI/app_usulan_maks_m", self.spin_usulan_maks.value())

        self.settings.setValue("GeoConnectAI/proses_snapping", self.chk_snapping.isChecked())
        self.settings.setValue("GeoConnectAI/proses_dangling", False)
        self.settings.setValue("GeoConnectAI/proses_anomali", self.chk_anomali.isChecked())
        self.settings.setValue("GeoConnectAI/proses_styling", self.chk_styling.isChecked())
        self.settings.setValue("GeoConnectAI/proses_group", self.chk_group.isChecked())
        self.settings.setValue("GeoConnectAI/sltr_berantai", self.chk_sltr_berantai.isChecked())

    def _muat_pengaturan(self):
        """Memuat pengaturan pengguna terakhir dari QgsSettings."""
        ver = self.settings.value("GeoConnectAI/settings_ver", 1, type=int)
        val = self.settings.value("GeoConnectAI/jtr_gardu_m", 50.0, type=float)
        if ver < 4:
            if abs(val - 10.0) < 1e-6 or abs(val - 25.0) < 1e-6:
                val = 50.0
            self.settings.setValue("GeoConnectAI/jtr_gardu_m", val)
            self.settings.setValue("GeoConnectAI/settings_ver", 4)
        self.spin_jtr_gardu.setValue(val)
        val = self.settings.value("GeoConnectAI/app_cover_m", 0.5, type=float)
        self.spin_app_cover.setValue(val)
        val = self.settings.value("GeoConnectAI/app_usulan_maks_m", 50.0, type=float)
        self.spin_usulan_maks.setValue(val)

        self.chk_snapping.setChecked(self.settings.value("GeoConnectAI/proses_snapping", True, type=bool))
        self.chk_anomali.setChecked(self.settings.value("GeoConnectAI/proses_anomali", True, type=bool))
        self.chk_styling.setChecked(self.settings.value("GeoConnectAI/proses_styling", True, type=bool))
        self.chk_group.setChecked(self.settings.value("GeoConnectAI/proses_group", True, type=bool))
        self.chk_sltr_berantai.setChecked(self.settings.value("GeoConnectAI/sltr_berantai", True, type=bool))

    def _jalankan_proses(self):
        """Menjalankan seluruh alur pemrosesan pipeline dalam satu klik."""
        if not self.manajer_lisensi.boleh_jalankan():
            sisa_waktu = self.manajer_lisensi.teks_waktu_tunggu_reset()
            self._catat_log(
                f"Kuota uji coba gratis ({BATAS_KUOTA_GRATIS}x/hari) telah habis. Pulih dalam {sisa_waktu} lagi atau aktifkan Pro.",
                "WARNING",
            )
            self._sinkronkan_overlay_blur()
            return

        lyr_g_cek = self.cbo_gardu.currentLayer()
        lyr_a_cek = self.cbo_app.currentLayer()
        jml_g = lyr_g_cek.featureCount() if lyr_g_cek is not None else 0
        jml_a = lyr_a_cek.featureCount() if lyr_a_cek is not None else 0
        ok_dataset, msg_dataset = self.manajer_lisensi.cek_batas_dataset(jml_a, jml_g)
        if not ok_dataset:
            self._catat_log(msg_dataset, "WARNING")
            self._sinkronkan_overlay_blur(pesan_khusus=msg_dataset, paksa_tampil=True)
            return

        self._simpan_pengaturan()

        config = PipelineConfig()
        config.layer_gardu = self.cbo_gardu.currentLayer()
        config.layer_jtr = self.cbo_jtr.currentLayer()
        config.layer_sltr = self.cbo_sltr.currentLayer() if hasattr(self, "cbo_sltr") else None
        config.layer_app = self.cbo_app.currentLayer()
        config.layer_tiang = self.cbo_tiang.currentLayer() if hasattr(self, "cbo_tiang") else None

        config.toleransi = ToleransiConfig(
            jtr_gardu_m=self.spin_jtr_gardu.value(),
            dangling_m=8.0,
            app_cover_m=self.spin_app_cover.value(),
            app_usulan_maks_m=self.spin_usulan_maks.value(),
        )

        crs_pilihan = self.cbo_crs_kerja.currentText() if hasattr(self, "cbo_crs_kerja") else ""
        if crs_pilihan.startswith("EPSG:"):
            config.crs_kerja_auth_id = crs_pilihan.split(" ")[0]
        else:
            config.crs_kerja_auth_id = None

        config.proses_snapping = self.chk_snapping.isChecked()
        config.proses_dangling = False
        config.proses_anomali_app = self.chk_anomali.isChecked()
        config.proses_styling = self.chk_styling.isChecked()
        config.proses_layer_group = self.chk_group.isChecked()
        config.sltr_berantai = self.chk_sltr_berantai.isChecked()
        config.sltr_bercabang = True
        config.simpan_permanen = True

        # Simpan permanen di folder proyek QGIS jika ada, atau folder dataset sumber terakhir
        prj_obj = QgsProject.instance()
        prj_file_aktif = (prj_obj.fileName() or "").strip() if prj_obj else ""
        if prj_file_aktif:
            config.folder_output_permanen = os.path.dirname(os.path.abspath(prj_file_aktif))
        elif getattr(self, "last_source_dir", None):
            base_src = os.path.abspath(self.last_source_dir)
            if base_src.lower().endswith(".gdb"):
                base_src = os.path.dirname(base_src)
            config.folder_output_permanen = base_src

        self.is_running = True
        self.cancel_requested = False
        self.btn_jalankan.setEnabled(False)
        self.btn_batal.setText("Batalkan")
        self.txt_log.clear()
        self.progress_bar.setValue(0)

        self._catat_log("Membaca layer APP, JTR/SLTR, Gardu...", "INFO")
        QApplication.processEvents()

        def on_progress(persen: int, pesan: str):
            self.progress_bar.setValue(persen)
            self.lbl_status.setText(f"Status: {pesan}")
            QApplication.processEvents()

        def on_cancel() -> bool:
            QApplication.processEvents()
            return self.cancel_requested

        hasil = jalankan_pipeline(
            config=config,
            progress_cb=on_progress,
            cancel_cb=on_cancel,
            log_cb=self._catat_log,
        )

        self.hasil_pipeline = hasil
        self.is_running = False
        self.btn_batal.setText("Batal")
        self._validasi_input()

        if hasil.sukses:
            sisa_baru = self.manajer_lisensi.catat_pemakaian()
            self._perbarui_tampilan_lisensi()
            r = hasil.ringkasan or {}
            app_total = r.get("app_total", 0)
            app_final = r.get("app_tersambung_final", r.get("app_ada", 0))
            usulan_count = r.get("sltr_usulan_dibuat", 0)
            gpkg_saved = getattr(hasil, "path_gpkg_tersimpan", None) or r.get("path_gpkg_tersimpan")

            proyek_tersimpan = False
            prj_obj = QgsProject.instance()
            if prj_obj is not None:
                if (prj_obj.fileName() or "").strip():
                    try:
                        proyek_tersimpan = bool(prj_obj.write())
                    except Exception:
                        proyek_tersimpan = False
                if not proyek_tersimpan and hasattr(prj_obj, "setDirty"):
                    prj_obj.setDirty(True)

            status_teks = f"Status: Selesai — {app_final}/{app_total} APP hijau"
            if gpkg_saved:
                status_teks += f" (Tersimpan permanen: {os.path.basename(gpkg_saved)})"
            self.lbl_status.setText(status_teks)
            self.lbl_status.setStyleSheet("font-weight: 500; color: #059669; font-size: 11px;")
            self._catat_log("Selesai. Layer & simbologi tersimpan permanen.", "SUCCESS")
            self.kanvas_preview.set_hasil(hasil, layer_gardu=config.layer_gardu)

            info_simpan = ""
            if gpkg_saved:
                info_simpan += f"\n- Berkas GeoPackage Permanen:\n  {gpkg_saved}"
            if proyek_tersimpan:
                info_simpan += f"\n- Proyek QGIS diperbarui otomatis ({os.path.basename(prj_obj.fileName())})."
            else:
                info_simpan += "\n- Tekan Ctrl+S di QGIS jika ingin menyimpan tata letak proyek (.qgz) untuk sesi berikutnya."

            QMessageBox.information(
                self,
                "GeoConnect-AI Selesai",
                f"Proses otomatisasi topologi berhasil diselesaikan!\n\n"
                f"- Ujung JTR Final Ter-snap: {r.get('jtr_snapped', 0)}\n"
                f"- APP Tersambung SLTR Final (Hijau): {app_final}/{app_total}\n"
                f"- SLTR Final (Asli + Usulan): {r.get('sltr_asli_disalin', 0) + usulan_count}\n"
                f"- Grup Layer Kanvas: '{hasil.nama_grup_hasil or 'master_done'}'"
                f"{info_simpan}",
            )
        else:
            if self.cancel_requested:
                self.lbl_status.setText("Status: Proses dibatalkan oleh operator.")
                self.lbl_status.setStyleSheet("font-weight: 500; color: #D97706; font-size: 11px;")
            else:
                self.lbl_status.setText("Status: Proses terhenti karena error.")
                self.lbl_status.setStyleSheet("font-weight: 500; color: #DC2626; font-size: 11px;")
                QMessageBox.critical(
                    self,
                    "Kesalahan Proses",
                    f"Pipeline terhenti dengan pesan:\n{hasil.pesan_error}",
                )

    def _ekspor_hasil(self):
        """Membuka dialog ekspor untuk menyimpan seluruh layer hasil ke berkas."""
        if not self.hasil_pipeline:
            QMessageBox.warning(self, "Peringatan", "Belum ada hasil proses yang dapat diekspor. Jalankan proses terlebih dahulu.")
            return

        dialog_ekspor = QDialog(self)
        dialog_ekspor.setWindowTitle("Ekspor Hasil Analisis Topologi")
        e_layout = QFormLayout(dialog_ekspor)

        cbo_format = QComboBox(dialog_ekspor)
        cbo_format.addItems(["GeoPackage (.gpkg)", "ESRI Shapefile (.shp)", "GeoJSON (.geojson)", "File Geodatabase (.gdb)"])
        e_layout.addRow("Format Ekspor:", cbo_format)

        folder_edit = QLineEdit(dialog_ekspor)
        folder_edit.setText(os.path.expanduser("~/GeoConnect_Hasil"))
        btn_browse = QPushButton("Pilih Folder...", dialog_ekspor)

        def browse_folder():
            f = QFileDialog.getExistingDirectory(dialog_ekspor, "Pilih Folder Ekspor")
            if f:
                folder_edit.setText(f)

        btn_browse.clicked.connect(browse_folder)
        e_layout.addRow("Folder Tujuan:", folder_edit)
        e_layout.addRow("", btn_browse)

        btn_box = QHBoxLayout()
        btn_ok = QPushButton("Ekspor Sekarang", dialog_ekspor)
        btn_tutup = QPushButton("Batal", dialog_ekspor)
        btn_ok.clicked.connect(dialog_ekspor.accept)
        btn_tutup.clicked.connect(dialog_ekspor.reject)
        btn_box.addWidget(btn_ok)
        btn_box.addWidget(btn_tutup)
        e_layout.addRow(btn_box)

        eq_fn = getattr(dialog_ekspor, "exec", getattr(dialog_ekspor, "exec_", None))
        if not eq_fn or eq_fn() != getattr(QDialog, "Accepted", 1):
            return

        fmt_str = cbo_format.currentText()
        fmt_key = "GPKG"
        if "Shapefile" in fmt_str:
            fmt_key = "SHP"
        elif "GeoJSON" in fmt_str:
            fmt_key = "GEOJSON"
        elif "Geodatabase" in fmt_str:
            fmt_key = "GDB"

        tujuan = folder_edit.text().strip()
        hasil_ekspor = ekspor_semua_hasil(self.hasil_pipeline, tujuan, format_nama=fmt_key)
        sukses_count = sum(1 for s, _ in hasil_ekspor.values() if s)
        self._catat_log(f"Ekspor selesai: {sukses_count}/{len(hasil_ekspor)} layer berhasil disimpan ke {tujuan}.", "SUCCESS")
        QMessageBox.information(
            self,
            "Ekspor Selesai",
            f"Ekspor selesai ke format {fmt_key}.\nLokasi: {tujuan}\nLayer berhasil: {sukses_count}",
        )

    def _lihat_laporan(self):
        """Membuka jendela pratinjau laporan ringkasan dan opsi ekspor ke Excel (.xlsx) atau CSV."""
        if not self.hasil_pipeline:
            QMessageBox.warning(self, "Peringatan", "Belum ada hasil proses. Jalankan proses terlebih dahulu.")
            return

        dlg_lap = QDialog(self)
        dlg_lap.setWindowTitle("Laporan Ringkasan Analisis Topologi GeoConnect-AI")
        dlg_lap.resize(620, 480)
        v_layout = QVBoxLayout(dlg_lap)

        txt_ringkasan = QPlainTextEdit(dlg_lap)
        txt_ringkasan.setReadOnly(True)
        txt_ringkasan.setStyleSheet(
            "background-color: #0F172A; color: #F8FAFC; "
            "font-family: Consolas, 'Courier New', monospace; font-size: 11px; padding: 10px;"
        )
        txt_ringkasan.setPlainText(buat_ringkasan_teks(self.hasil_pipeline))
        v_layout.addWidget(txt_ringkasan)

        btn_row = QHBoxLayout()
        btn_simpan = QPushButton("Simpan ke Excel (.xlsx) / CSV...", dlg_lap)
        btn_simpan.setStyleSheet(
            "background-color: #0078D7; color: white; font-weight: bold; padding: 6px 14px; border-radius: 4px;"
        )
        btn_tutup = QPushButton("Tutup", dlg_lap)
        btn_tutup.setStyleSheet("padding: 6px 14px; border-radius: 4px;")

        def simpan_file():
            file_path, _ = QFileDialog.getSaveFileName(
                dlg_lap,
                "Simpan Laporan Hasil Analisis",
                os.path.expanduser("~/Laporan_GeoConnect_Topologi.xlsx"),
                "Excel Workbook (*.xlsx);;Comma Separated Values (*.csv)",
            )
            if not file_path:
                return
            sukses, pesan = buat_laporan_excel(self.hasil_pipeline, file_path)
            if sukses:
                self._catat_log(pesan, "SUCCESS")
                QMessageBox.information(dlg_lap, "Laporan Disimpan", pesan)
            else:
                self._catat_log(pesan, "ERROR")
                QMessageBox.critical(dlg_lap, "Gagal Menyimpan Laporan", pesan)

        btn_simpan.clicked.connect(simpan_file)
        btn_tutup.clicked.connect(dlg_lap.accept)
        btn_row.addStretch()
        btn_row.addWidget(btn_simpan)
        btn_row.addWidget(btn_tutup)
        v_layout.addLayout(btn_row)

        eq_fn = getattr(dlg_lap, "exec", getattr(dlg_lap, "exec_", None))
        if eq_fn:
            eq_fn()

    def _klik_batal_tutup(self):
        """Menangani tombol batal saat proses berjalan atau tutup dialog."""
        if self.is_running:
            self.cancel_requested = True
            self._catat_log("Meminta pembatalan proses... Mohon tunggu tahap saat ini selesai.", "WARNING")
            self.btn_batal.setEnabled(False)
        else:
            self.close()

    def closeEvent(self, event):
        if hasattr(self, "kanvas_preview") and self.kanvas_preview is not None:
            self.kanvas_preview.bersihkan()
        super().closeEvent(event)
