"""Modul deteksi anomali keterhubungan APP (kWh meter pelanggan).

Mereplikasi aturan QGIS Topology Checker 'point not covered by segment':
Jika jarak APP ke garis jaringan terdekat <= app_cover_m (0.5 m), maka status 'ADA'.
Jika jarak > app_cover_m, maka status 'TIDAK ADA' (anomali).
"""

from typing import Any, Dict, List, Optional, Tuple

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
from .validator import (
    ambil_nilai_id,
    bangun_skema_gabungan,
    buat_field_qgis,
    resolve_id_fitur,
    susun_atribut_dengan_asal,
    tambah_fitur_memori_aman,
    tentukan_daftar_indeks_id,
)


class HasilAnomaliAPP:
    """Hasil analisis status keterhubungan APP."""

    def __init__(self):
        self.layer_hasil: Optional[Any] = None
        self.fitur_hasil: List[Any] = []
        self.jumlah_total: int = 0
        self.jumlah_ada: int = 0
        self.jumlah_tidak_ada: int = 0
        self.detail_app: List[Dict[str, Any]] = []


def deteksi_anomali_app(
    daftar_app: List[Any],
    daftar_jaringan: List[Any],
    app_cover_m: float = 0.5,
    field_id_app: Optional[str] = None,
    field_id_jaringan: Optional[str] = None,
    crs: Optional[Any] = None,
) -> HasilAnomaliAPP:
    """Mendeteksi apakah tiap titik APP berada pada garis jaringan listrik."""
    hasil = HasilAnomaliAPP()
    hasil.jumlah_total = len(daftar_app)
    auth_id = crs.authid() if (crs and hasattr(crs, "authid")) else "EPSG:32750"

    layer_app_anomali = None
    peta_salin: List[Tuple[int, int]] = []
    jumlah_kolom = 4
    if QgsVectorLayer is not None:
        layer_app_anomali = QgsVectorLayer(
            f"Point?crs={auth_id}", "APP Anomali", "memory"
        )
        pr = layer_app_anomali.dataProvider()
        fields_dasar = [
            buat_field_qgis("ID_APP", "string"),
            buat_field_qgis("STATUS", "string"),
            buat_field_qgis("JARAK_M", "double", prec=3),
            buat_field_qgis("ID_TERDEKAT", "string"),
        ]
        fields, peta_salin, _ = bangun_skema_gabungan(fields_dasar, daftar_app)
        pr.addAttributes(fields.toList() if hasattr(fields, "toList") else fields)
        layer_app_anomali.updateFields()
        jumlah_kolom = layer_app_anomali.fields().count()

    index_jaringan = QgsSpatialIndex() if QgsSpatialIndex else None
    dict_geom_jaringan = {}
    dict_id_jaringan = {}
    cache_indeks_jaringan: Dict[Tuple[str, ...], List[int]] = {}

    # Gunakan idx_global sebagai ID unik untuk menghindari tabrakan FID lintas layer
    for idx_global, j in enumerate(daftar_jaringan, start=1):
        fid = idx_global
        if hasattr(j, "fields"):
            f_names = tuple(fld.name() for fld in j.fields())
            indeks_j = cache_indeks_jaringan.get(f_names)
            if indeks_j is None:
                indeks_j = tentukan_daftar_indeks_id(j.fields(), field_id=field_id_jaringan)
                cache_indeks_jaringan[f_names] = indeks_j
            jid_val = resolve_id_fitur(j, indeks_j)
        else:
            jid_val = ambil_nilai_id(j, field_id_jaringan)
        geom = j.geometry() if hasattr(j, "geometry") else None
        if geom and not geom.isNull() and not geom.isEmpty():
            dict_geom_jaringan[fid] = geom
            dict_id_jaringan[fid] = jid_val
            if index_jaringan:
                feat_j = QgsFeature(j)
                feat_j.setId(fid)
                index_jaringan.addFeature(feat_j)

    indeks_id_app = (
        tentukan_daftar_indeks_id(daftar_app[0].fields(), field_id=field_id_app, jenis="APP")
        if daftar_app and hasattr(daftar_app[0], "fields")
        else []
    )

    daftar_fitur_hasil = []

    for a_idx, app_fitur in enumerate(daftar_app, start=1):
        app_id_val = resolve_id_fitur(app_fitur, indeks_id_app) if indeks_id_app else ambil_nilai_id(app_fitur, field_id_app, jenis="APP")
        if app_id_val is None:
            app_id_val = a_idx
        geom_app = app_fitur.geometry() if hasattr(app_fitur, "geometry") else None
        if geom_app is None or geom_app.isNull() or geom_app.isEmpty():
            continue

        fid_terdekat, pt_terdekat, jarak = cari_terdekat(
            geom_app,
            index_jaringan,
            dict_geom_jaringan,
            k=8,
        )

        id_jaringan_terdekat = (
            dict_id_jaringan.get(fid_terdekat) if fid_terdekat is not None else None
        )

        is_ada = jarak <= (app_cover_m + 1e-9)
        status_str = "ADA" if is_ada else "TIDAK ADA"

        if is_ada:
            hasil.jumlah_ada += 1
        else:
            hasil.jumlah_tidak_ada += 1

        f_hasil = (
            QgsFeature(layer_app_anomali.fields())
            if layer_app_anomali is not None
            else (QgsFeature(a_idx) if QgsFeature else None)
        )
        if f_hasil is not None:
            f_hasil.setGeometry(geom_app)
            attrs_out = susun_atribut_dengan_asal(
                jumlah_kolom,
                [
                    str(app_id_val),
                    status_str,
                    round(jarak, 3) if jarak != float("inf") else -1.0,
                    str(id_jaringan_terdekat) if id_jaringan_terdekat is not None else "",
                ],
                fitur_asal=app_fitur,
                peta_salin=peta_salin,
            )
            f_hasil.setAttributes(attrs_out)
            daftar_fitur_hasil.append(f_hasil)

        hasil.detail_app.append({
            "id_app": app_id_val,
            "fid": a_idx,
            "feature": app_fitur,
            "geom": geom_app,
            "status": status_str,
            "jarak_m": round(jarak, 3) if jarak != float("inf") else -1.0,
            "id_terdekat": id_jaringan_terdekat,
            "pt_terdekat": pt_terdekat,
        })

    if layer_app_anomali is not None and daftar_fitur_hasil:
        tambah_fitur_memori_aman(layer_app_anomali, daftar_fitur_hasil)
        hasil.fitur_hasil = list(layer_app_anomali.getFeatures())
    else:
        hasil.fitur_hasil = daftar_fitur_hasil

    hasil.layer_hasil = layer_app_anomali
    return hasil
