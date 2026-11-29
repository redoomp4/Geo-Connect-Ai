"""Modul styling visual untuk layer-layer hasil analisis GeoConnect-AI.

Menerapkan simbologi tematik PLN:
- APP ADA: Titik hijau (#10B981)
- APP TIDAK ADA: Titik merah mencolok (#EF4444)
- SLTR Eksisting (ASLI): Garis hijau hutan gelap solid (#14532D)
- SLTR Usulan: Garis merah-bata gelap putus-putus (#9A3412)
- Penyambungan Dangling: Garis ungu elektrik putus-putus (#A855F7)
- JTR Snapping: SNAPPED neon mint terang (#00E676) & UTUH sian elektrik terang (#00B8FF)
- Gardu Distribusi: Simbol Segitiga Kerucut biru (#1D4ED8)
- Tiang TR: Titik hitam sederhana ringan tanpa halo putih (#111827)
"""

from typing import Any, Optional

try:
    from qgis.core import (
        QgsCategorizedSymbolRenderer,
        QgsLineSymbol,
        QgsMarkerSymbol,
        QgsRendererCategory,
        QgsSimpleLineSymbolLayer,
        QgsSimpleMarkerSymbolLayer,
        QgsSymbol,
    )
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtGui import QColor
except ImportError:
    QgsCategorizedSymbolRenderer = None
    QgsLineSymbol = None
    QgsMarkerSymbol = None
    QgsRendererCategory = None
    QgsSimpleLineSymbolLayer = None
    QgsSimpleMarkerSymbolLayer = None
    QgsSymbol = None
    Qt = None
    QColor = None


def get_qt_dash_line():
    """Helper kompatibilitas Qt.DashLine antara PyQt5 dan PyQt6."""
    if Qt is None:
        return 2
    if hasattr(Qt, "PenStyle") and hasattr(Qt.PenStyle, "DashLine"):
        return Qt.PenStyle.DashLine
    return getattr(Qt, "DashLine", 2)


def get_qt_solid_line():
    """Helper kompatibilitas Qt.SolidLine antara PyQt5 dan PyQt6."""
    if Qt is None:
        return 1
    if hasattr(Qt, "PenStyle") and hasattr(Qt.PenStyle, "SolidLine"):
        return Qt.PenStyle.SolidLine
    return getattr(Qt, "SolidLine", 1)


def terapkan_style_app_anomali(layer_app: Any) -> bool:
    """Menerapkan simbologi pada layer APP (Hijau tunggal bila 100% tersambung, atau kategorisasi ADA/TIDAK ADA)."""
    if layer_app is None or QgsCategorizedSymbolRenderer is None:
        return False

    # Jika seluruh APP sudah tersambung ke SLTR Final (tidak ada 'TIDAK ADA'), tampilkan hijau semua
    ada_fitur = hasattr(layer_app, "featureCount") and layer_app.featureCount() > 0
    ada_anomali_tersisa = False
    if ada_fitur and hasattr(layer_app, "fields") and layer_app.fields().indexOf("STATUS") != -1:
        for f in layer_app.getFeatures():
            if str(f["STATUS"] or "").upper() != "ADA":
                ada_anomali_tersisa = True
                break

    if ada_fitur and not ada_anomali_tersisa:
        sym_hijau = QgsMarkerSymbol.createSimple({
            "name": "circle",
            "color": "#10B981",
            "outline_color": "#065F46",
            "outline_width": "0.4",
            "size": "2.4",
        })
        from qgis.core import QgsSingleSymbolRenderer
        layer_app.setRenderer(QgsSingleSymbolRenderer(sym_hijau))
        if hasattr(layer_app, "triggerRepaint"):
            layer_app.triggerRepaint()
        return True

    categories = []

    sym_ada = QgsMarkerSymbol.createSimple({
        "name": "circle",
        "color": "#10B981",
        "outline_color": "#065F46",
        "outline_width": "0.4",
        "size": "2.2",
    })
    cat_ada = QgsRendererCategory("ADA", sym_ada, "ADA (Tersambung)")
    categories.append(cat_ada)

    sym_tidak_ada = QgsMarkerSymbol.createSimple({
        "name": "circle",
        "color": "#EF4444",
        "outline_color": "#7F1D1D",
        "outline_width": "0.8",
        "size": "3.8",
    })
    cat_tidak_ada = QgsRendererCategory("TIDAK ADA", sym_tidak_ada, "TIDAK ADA (Anomali Belum Tersambung)")
    categories.append(cat_tidak_ada)

    renderer = QgsCategorizedSymbolRenderer("STATUS", categories)
    layer_app.setRenderer(renderer)
    if hasattr(layer_app, "triggerRepaint"):
        layer_app.triggerRepaint()
    return True


def terapkan_style_sltr_usulan(layer_sltr: Any) -> bool:
    """Menerapkan simbologi 1 simbol tunggal gelap solid untuk SLTR Final (ASLI + USULAN menyatu)."""
    if layer_sltr is None or QgsLineSymbol is None:
        return False

    sym_sltr = QgsLineSymbol.createSimple({
        "color": "#14532D",  # Deep Forest Green gelap agar kontras & menyatu 1 layer SLTR Final
        "width": "0.75",
        "line_style": "solid",
    })
    if hasattr(layer_sltr, "setRenderer"):
        from qgis.core import QgsSingleSymbolRenderer
        layer_sltr.setRenderer(QgsSingleSymbolRenderer(sym_sltr))
        if hasattr(layer_sltr, "triggerRepaint"):
            layer_sltr.triggerRepaint()
    return True


def terapkan_style_gardu(layer_gardu: Any) -> bool:
    """Menerapkan simbol Segitiga Kerucut biru mencolok untuk Gardu Distribusi."""
    if layer_gardu is None or QgsMarkerSymbol is None:
        return False

    sym_gardu = QgsMarkerSymbol.createSimple({
        "name": "triangle",
        "color": "#1D4ED8",  # Royal Blue
        "outline_color": "#0F172A",
        "outline_width": "0.35",
        "size": "3.8",
        "offset": "0,-0.45",
    })
    if hasattr(layer_gardu, "setRenderer"):
        from qgis.core import QgsSingleSymbolRenderer
        layer_gardu.setRenderer(QgsSingleSymbolRenderer(sym_gardu))
        if hasattr(layer_gardu, "triggerRepaint"):
            layer_gardu.triggerRepaint()
    return True


def terapkan_style_tiang(layer_tiang: Any) -> bool:
    """Menerapkan simbol titik tiang TR hitam sederhana dan ringan tanpa halo putih tebal."""
    if layer_tiang is None or QgsMarkerSymbol is None:
        return False

    sym_tiang = QgsMarkerSymbol.createSimple({
        "name": "circle",
        "color": "#111827",  # Hitam pekat solid
        "outline_color": "#111827",
        "outline_style": "no",
        "outline_width": "0",
        "size": "1.6",
    })
    if hasattr(layer_tiang, "setRenderer"):
        from qgis.core import QgsSingleSymbolRenderer
        layer_tiang.setRenderer(QgsSingleSymbolRenderer(sym_tiang))
        if hasattr(layer_tiang, "triggerRepaint"):
            layer_tiang.triggerRepaint()
    return True


def terapkan_style_dangling(layer_dangling: Any) -> bool:
    """Menerapkan garis ungu elektrik putus-putus untuk Penyambungan Dangling."""
    if layer_dangling is None or QgsLineSymbol is None:
        return False

    sym_dangling = QgsLineSymbol.createSimple({
        "color": "#A855F7",  # Electric Purple agar beda dari JTR Sian & SLTR Gelap
        "width": "0.75",
        "line_style": "dash",
    })
    if hasattr(layer_dangling, "setRenderer"):
        from qgis.core import QgsSingleSymbolRenderer
        layer_dangling.setRenderer(QgsSingleSymbolRenderer(sym_dangling))
        if hasattr(layer_dangling, "triggerRepaint"):
            layer_dangling.triggerRepaint()
    return True


def terapkan_style_jtr_snapping(layer_jtr: Any) -> bool:
    """Menerapkan simbologi 1 simbol tunggal terang mencolok untuk JTR Final (SNAPPED + UTUH menyatu)."""
    if layer_jtr is None or QgsLineSymbol is None:
        return False

    sym_jtr = QgsLineSymbol.createSimple({
        "color": "#00B8FF",  # Electric Cyan terang mencolok menyatu dalam 1 layer JTR Final
        "width": "0.95",
        "line_style": "solid",
    })
    if hasattr(layer_jtr, "setRenderer"):
        from qgis.core import QgsSingleSymbolRenderer
        layer_jtr.setRenderer(QgsSingleSymbolRenderer(sym_jtr))
        if hasattr(layer_jtr, "triggerRepaint"):
            layer_jtr.triggerRepaint()
    return True


def terapkan_style_jaringan_gabungan(layer_jaringan: Any) -> bool:
    """Menerapkan simbologi tematik untuk layer gabungan JTR + Dangling + SLTR."""
    if layer_jaringan is None or QgsLineSymbol is None or QgsCategorizedSymbolRenderer is None:
        return False

    categories = [
        QgsRendererCategory(
            "JTR_SNAPPED",
            QgsLineSymbol.createSimple({"color": "#00E676", "width": "1.0", "line_style": "solid"}),
            "JTR Snapped (Tersambung Gardu)",
        ),
        QgsRendererCategory(
            "JTR_UTUH",
            QgsLineSymbol.createSimple({"color": "#00B8FF", "width": "0.9", "line_style": "solid"}),
            "JTR Utuh",
        ),
        QgsRendererCategory(
            "DANGLING_TERSAMBUNG",
            QgsLineSymbol.createSimple({"color": "#A855F7", "width": "0.85", "line_style": "dash"}),
            "Penyambungan Dangling",
        ),
        QgsRendererCategory(
            "SLTR_ASLI",
            QgsLineSymbol.createSimple({"color": "#14532D", "width": "0.65", "line_style": "solid"}),
            "SLTR Asli (Eksisting)",
        ),
        QgsRendererCategory(
            "SLTR_USULAN",
            QgsLineSymbol.createSimple({"color": "#9A3412", "width": "0.75", "line_style": "dash"}),
            "SLTR Usulan (Baru)",
        ),
    ]

    layer_jaringan.setRenderer(QgsCategorizedSymbolRenderer("STATUS", categories))
    if hasattr(layer_jaringan, "triggerRepaint"):
        layer_jaringan.triggerRepaint()
    return True


def _terapkan_simbol_tunggal(layer: Any, props: dict, is_line: bool = False) -> bool:
    """Menerapkan simbologi tunggal secara seragam pada layer hasil impor atau sumber."""
    if layer is None or not hasattr(layer, "setRenderer"):
        return False
    cls_sym = QgsLineSymbol if is_line else QgsMarkerSymbol
    if cls_sym is None:
        return False
    from qgis.core import QgsSingleSymbolRenderer
    sym = cls_sym.createSimple(props)
    layer.setRenderer(QgsSingleSymbolRenderer(sym))
    if hasattr(layer, "triggerRepaint"):
        layer.triggerRepaint()
    return True


def terapkan_simbol_aset_pln(layer: Any, jenis: str) -> bool:
    """Menerapkan simbol standar PLN (Gardu, Tiang, APP, JTR, SLTR) sesuai jenis layer."""
    j = (jenis or "").strip().upper()
    if j == "GARDU":
        return terapkan_style_gardu(layer)
    if j == "TIANG":
        return terapkan_style_tiang(layer)
    if j == "APP":
        return _terapkan_simbol_tunggal(layer, {
            "name": "circle",
            "color": "#10B981",
            "outline_color": "#065F46",
            "outline_width": "0.4",
            "size": "2.4",
        }, is_line=False)
    if j == "JTR":
        return _terapkan_simbol_tunggal(layer, {
            "color": "#00B8FF",
            "width": "0.9",
            "line_style": "solid",
        }, is_line=True)
    if j == "SLTR":
        return _terapkan_simbol_tunggal(layer, {
            "color": "#14532D",
            "width": "0.65",
            "line_style": "solid",
        }, is_line=True)
    return False
