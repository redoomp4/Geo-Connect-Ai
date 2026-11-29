"""Utilitas penentuan dan transformasi CRS (Sistem Referensi Koordinat).

Memastikan seluruh analisis metrik (snapping, toleransi dangling, jarak APP)
dilakukan dalam sistem koordinat terproyeksi berbasis meter (UTM otomatis).
"""

import math
from typing import Optional

try:
    from qgis.core import (
        QgsCoordinateReferenceSystem,
        QgsCoordinateTransform,
        QgsProject,
        QgsRectangle,
    )
except ImportError:
    # Fallback untuk pengujian murni tanpa QGIS
    QgsCoordinateReferenceSystem = None
    QgsCoordinateTransform = None
    QgsProject = None
    QgsRectangle = None


def hitung_zona_utm(lon: float) -> int:
    """Menghitung nomor zona UTM (1 - 60) berdasarkan derajat bujur (longitude).

    Args:
        lon (float): Derajat bujur (-180.0 s.d. 180.0).

    Returns:
        int: Nomor zona UTM (1 - 60).

    Example:
        >>> hitung_zona_utm(116.8) # Balikpapan
        50
    """
    zona = int(math.floor((lon + 180.0) / 6.0)) + 1
    if zona < 1:
        return 1
    if zona > 60:
        return 60
    return zona


def hitung_epsg_utm(lon: float, lat: float) -> int:
    """Menghitung kode EPSG UTM WGS 84 berdasarkan bujur dan lintang.

    Args:
        lon (float): Derajat bujur (-180.0 s.d. 180.0).
        lat (float): Derajat lintang (-90.0 s.d. 90.0).

    Returns:
        int: Kode EPSG (326xx untuk Lintang Utara, 327xx untuk Lintang Selatan).

    Example:
        >>> hitung_epsg_utm(116.82, -1.26) # Balikpapan, Kaltim
        32750
    """
    zona = hitung_zona_utm(lon)
    return 32600 + zona if lat >= 0.0 else 32700 + zona


def infer_authid_dari_bounds(
    xmin: float, xmax: float, ymin: float, ymax: float
) -> str:
    """Menebak kode EPSG dari batas koordinat (extent) jika metadata CRS hilang."""
    max_x = max(abs(float(xmin)), abs(float(xmax)))
    max_y = max(abs(float(ymin)), abs(float(ymax)))
    if max_x == 0.0 and max_y == 0.0:
        return "EPSG:32750"
    if max_x <= 180.0 and max_y <= 90.0:
        return "EPSG:4326"
    # Easting UTM selalu < 1.000.000 m sedangkan Web Mercator Indonesia berada di ~10-15 juta m
    if max_x >= 1_000_000.0:
        return "EPSG:3857"
    return "EPSG:32750"


def infer_crs_dari_extent(extent):
    """Mengembalikan QgsCoordinateReferenceSystem hasil inferensi dari QgsRectangle."""
    if QgsCoordinateReferenceSystem is None:
        return None
    if extent is None or (hasattr(extent, "isNull") and extent.isNull()) or (hasattr(extent, "isEmpty") and extent.isEmpty()):
        return QgsCoordinateReferenceSystem("EPSG:32750")
    auth_id = infer_authid_dari_bounds(
        extent.xMinimum(), extent.xMaximum(), extent.yMinimum(), extent.yMaximum()
    )
    crs = QgsCoordinateReferenceSystem(auth_id)
    return crs if crs.isValid() else QgsCoordinateReferenceSystem("EPSG:32750")


def pastikan_crs_layer(layer):
    """Mengembalikan CRS layer yang valid, atau menebaknya dari extent jika layer tidak punya CRS."""
    if QgsCoordinateReferenceSystem is None:
        return None
    if layer is None or not hasattr(layer, "crs"):
        return QgsCoordinateReferenceSystem("EPSG:32750")
    crs = layer.crs()
    if crs is not None and crs.isValid():
        return crs
    extent = layer.extent() if hasattr(layer, "extent") else None
    return infer_crs_dari_extent(extent)


def tentukan_crs_kerja(
    layer_jtr=None,
    layer_gardu=None,
    layer_app=None,
    override_crs_auth_id: Optional[str] = None,
):
    """Menentukan CRS kerja berbasis meter untuk pipeline analisis.

    Jika override_crs_auth_id diberikan, gunakan CRS tersebut.
    Jika layer memiliki CRS geografis (derajat, e.g. EPSG:4326),
    otomatis proyeksikan ke zona UTM yang sesuai.
    Jika metadata CRS layer kosong, inferensi otomatis dilakukan dari extent.
    Jika sudah terproyeksi, pertahankan CRS layer referensi.
    """
    if QgsCoordinateReferenceSystem is None:
        raise RuntimeError("QGIS core library tidak tersedia.")

    if override_crs_auth_id:
        crs_override = QgsCoordinateReferenceSystem(override_crs_auth_id)
        if crs_override.isValid():
            return crs_override

    layer_ref = layer_jtr or layer_gardu or layer_app
    if layer_ref is None or not hasattr(layer_ref, "crs"):
        return QgsCoordinateReferenceSystem("EPSG:32750")

    crs_sumber = pastikan_crs_layer(layer_ref)
    if not crs_sumber.isGeographic():
        return crs_sumber

    extent = layer_ref.extent()
    if extent.isNull() or extent.isEmpty():
        return QgsCoordinateReferenceSystem("EPSG:32750")

    lon_tengah = (extent.xMinimum() + extent.xMaximum()) / 2.0
    lat_tengah = (extent.yMinimum() + extent.yMaximum()) / 2.0
    epsg_utm = hitung_epsg_utm(lon_tengah, lat_tengah)

    crs_target = QgsCoordinateReferenceSystem(f"EPSG:{epsg_utm}")
    if crs_target.isValid():
        return crs_target

    return crs_sumber


def buat_transformasi(crs_sumber, crs_target, transform_context=None):
    """Membuat objek QgsCoordinateTransform jika kedua CRS valid dan berbeda."""
    if QgsCoordinateTransform is None:
        return None
    if crs_sumber is None or crs_target is None:
        return None
    if hasattr(crs_sumber, "isValid") and not crs_sumber.isValid():
        return None
    if hasattr(crs_target, "isValid") and not crs_target.isValid():
        return None

    if crs_sumber == crs_target or crs_sumber.authid() == crs_target.authid():
        return None

    ctx = transform_context or (QgsProject.instance().transformContext() if QgsProject else None)
    if ctx is not None:
        return QgsCoordinateTransform(crs_sumber, crs_target, ctx)
    return QgsCoordinateTransform(crs_sumber, crs_target)
