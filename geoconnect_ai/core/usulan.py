"""Modul pembuatan usulan Saluran Luar Tegangan Rendah (SLTR) untuk APP anomali.

Menentukan titik penyambungan terdekat HANYA ke segmen jaringan aktif (menyentuh Gardu).
Menerapkan batas toleransi maksimum `app_usulan_maks_m` (default 50 meter).
"""

from typing import Any, Dict, List, Optional, Set, Tuple

try:
    from qgis.core import (
        QgsCoordinateReferenceSystem,
        QgsFeature,
        QgsField,
        QgsFields,
        QgsGeometry,
        QgsPointXY,
        QgsSpatialIndex,
        QgsVectorLayer,
    )
    from qgis.PyQt.QtCore import QVariant
except ImportError:
    QgsCoordinateReferenceSystem = None
    QgsFeature = None
    QgsField = None
    QgsFields = None
    QgsGeometry = None
    QgsPointXY = None
    QgsSpatialIndex = None
    QgsVectorLayer = None
    QVariant = None

from .nearest import cari_terdekat
from .sltr_berantai import ekstrak_daftar_polyline
from .validator import (
    ambil_nilai_id,
    bangun_skema_gabungan,
    buat_field_qgis,
    susun_atribut_dengan_asal,
    tambah_fitur_memori_aman,
)


class HasilUsulanSLTR:
    """Hasil pembentukan garis SLTR usulan untuk APP anomali."""

    def __init__(self):
        self.layer_hasil: Optional[Any] = None
        self.fitur_hasil: List[Any] = []
        self.jumlah_usulan: int = 0
        self.jumlah_tanpa_usulan: int = 0
        self.detail_usulan: List[Dict[str, Any]] = []


def buat_sltr_usulan(
    daftar_app_anomali: List[Dict[str, Any]],
    daftar_jaringan_aktif: List[Any],
    app_usulan_maks_m: float = 50.0,
    field_id_jaringan: Optional[str] = None,
    crs: Optional[Any] = None,
    daftar_sltr_asli: Optional[List[Any]] = None,
    field_id_sltr: Optional[str] = None,
) -> HasilUsulanSLTR:
    """Membuat garis SLTR Usulan dari APP berstatus TIDAK ADA ke jaringan aktif terdekat."""
    hasil = HasilUsulanSLTR()
    auth_id = crs.authid() if (crs and hasattr(crs, "authid")) else "EPSG:32750"

    layer_usulan = None
    peta_salin: List[Tuple[int, int]] = []
    jumlah_kolom = 4
    if QgsVectorLayer is not None:
        layer_usulan = QgsVectorLayer(
            f"LineString?crs={auth_id}", "SLTR Final", "memory"
        )
        pr = layer_usulan.dataProvider()
        fields_dasar = [
            buat_field_qgis("ID_APP", "string"),
            buat_field_qgis("ID_TARGET", "string"),
            buat_field_qgis("JARAK_M", "double", prec=3),
            buat_field_qgis("STATUS", "string"),
        ]
        fields, peta_salin, _ = bangun_skema_gabungan(fields_dasar, daftar_sltr_asli)
        pr.addAttributes(fields.toList() if hasattr(fields, "toList") else fields)
        layer_usulan.updateFields()
        jumlah_kolom = layer_usulan.fields().count()

    if not daftar_jaringan_aktif:
        hasil.jumlah_tanpa_usulan = len(daftar_app_anomali)
        hasil.layer_hasil = layer_usulan
        return hasil

    index_aktif = QgsSpatialIndex() if QgsSpatialIndex else None
    dict_geom_aktif = {}
    dict_id_aktif = {}

    for idx_global, line in enumerate(daftar_jaringan_aktif, start=1):
        fid = idx_global
        lid_val = ambil_nilai_id(line, field_id_jaringan)
        geom = line.geometry() if hasattr(line, "geometry") else None
        if geom and not geom.isNull() and not geom.isEmpty():
            dict_geom_aktif[fid] = geom
            dict_id_aktif[fid] = lid_val
            if index_aktif:
                feat_l = QgsFeature(line)
                feat_l.setId(fid)
                index_aktif.addFeature(feat_l)

    daftar_fitur_baru = []

    for u_idx, app_item in enumerate(daftar_app_anomali, start=1):
        if app_item.get("status") != "TIDAK ADA":
            continue

        id_app = app_item["id_app"]
        geom_app = app_item["geom"]

        fid_target, pt_target, jarak = cari_terdekat(
            geom_app,
            index_aktif,
            dict_geom_aktif,
            k=8,
        )

        if (
            fid_target is not None
            and jarak <= (app_usulan_maks_m + 1e-9)
            and pt_target is not None
        ):
            target_id_val = dict_id_aktif.get(fid_target)
            pt_app = None
            try:
                if hasattr(geom_app, "isMultipart") and geom_app.isMultipart():
                    mpts = geom_app.asMultiPoint()
                    pt_app = mpts[0] if mpts else None
                elif hasattr(geom_app, "asPoint"):
                    pt_app = geom_app.asPoint()
            except Exception:
                pt_app = None
            if pt_app is None:
                continue

            geom_line = QgsGeometry.fromPolylineXY([
                QgsPointXY(pt_app.x(), pt_app.y()),
                QgsPointXY(pt_target.x(), pt_target.y()),
            ]) if QgsGeometry else None

            f_usulan = QgsFeature(layer_usulan.fields()) if (QgsFeature and layer_usulan is not None) else (QgsFeature(u_idx) if QgsFeature else None)
            if f_usulan is not None:
                f_usulan.setGeometry(geom_line)
                f_usulan.setAttributes(susun_atribut_dengan_asal(
                    jumlah_kolom,
                    [
                        str(id_app),
                        str(target_id_val) if target_id_val is not None else "",
                        round(jarak, 3),
                        "USULAN",
                    ],
                ))
                daftar_fitur_baru.append(f_usulan)

            hasil.jumlah_usulan += 1
            hasil.detail_usulan.append({
                "id_app": id_app,
                "id_target": target_id_val,
                "jarak_m": round(jarak, 3),
                "status": "USULAN",
                "geom": geom_line,
            })
        else:
            hasil.jumlah_tanpa_usulan += 1
            hasil.detail_usulan.append({
                "id_app": id_app,
                "id_target": None,
                "jarak_m": round(jarak, 3) if jarak != float("inf") else -1.0,
                "status": "TANPA USULAN",
                "geom": None,
            })

    if daftar_sltr_asli and QgsFeature is not None and QgsGeometry is not None:
        base_idx = len(daftar_fitur_baru)
        for s_idx, f_sltr in enumerate(daftar_sltr_asli, start=1):
            g_s = f_sltr.geometry() if hasattr(f_sltr, "geometry") else None
            parts = ekstrak_daftar_polyline(g_s)
            if not parts:
                continue
            sid = str(ambil_nilai_id(f_sltr, field_id_sltr, jenis="SLTR") or f"SLTR_{s_idx}")
            for part in parts:
                geom_part = QgsGeometry.fromPolylineXY(part)
                if geom_part is None or geom_part.isNull() or geom_part.isEmpty():
                    continue
                f_asli = (
                    QgsFeature(layer_usulan.fields())
                    if layer_usulan is not None
                    else QgsFeature(base_idx + len(daftar_fitur_baru) + 1)
                )
                f_asli.setGeometry(geom_part)
                f_asli.setAttributes(susun_atribut_dengan_asal(
                    jumlah_kolom,
                    [sid, "", round(geom_part.length(), 3), "ASLI"],
                    fitur_asal=f_sltr,
                    peta_salin=peta_salin,
                ))
                daftar_fitur_baru.append(f_asli)

    if layer_usulan is not None and daftar_fitur_baru:
        tambah_fitur_memori_aman(layer_usulan, daftar_fitur_baru)
        hasil.fitur_hasil = list(layer_usulan.getFeatures())
    else:
        hasil.fitur_hasil = daftar_fitur_baru

    hasil.layer_hasil = layer_usulan
    return hasil
