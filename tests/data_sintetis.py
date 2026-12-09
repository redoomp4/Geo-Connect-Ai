import math
import random
from typing import Any, Dict, List, Tuple

try:
    from qgis.core import (
        QgsCoordinateReferenceSystem,
        QgsFeature,
        QgsField,
        QgsFields,
        QgsGeometry,
        QgsPointXY,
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
    QgsVectorLayer = None
    QVariant = None


def buat_kumpulan_data_sintetis_balikpapan(base_x: float = 480000.0, base_y: float = 9860000.0) -> Dict[str, Any]:
    lyr_gardu = QgsVectorLayer("Point?crs=EPSG:32750", "Gardu_Sintetis", "memory")
    pr_g = lyr_gardu.dataProvider()
    fields_g = QgsFields()
    fields_g.append(QgsField("ID_GARDU", QVariant.String, len=50))
    fields_g.append(QgsField("NAMA", QVariant.String, len=100))
    pr_g.addAttributes(fields_g)
    lyr_gardu.updateFields()

    fitur_gardu = []
    g1 = QgsFeature(lyr_gardu.fields(), 1)
    g1.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(base_x, base_y)))
    g1.setAttributes(["GD-BPP-01", "Gardu Distribusi Sepinggan 01"])
    fitur_gardu.append(g1)

    g2 = QgsFeature(lyr_gardu.fields(), 2)
    g2.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(base_x + 500.0, base_y)))
    g2.setAttributes(["GD-BPP-02", "Gardu Distribusi Batakan 02"])
    fitur_gardu.append(g2)
    pr_g.addFeatures(fitur_gardu)
    lyr_gardu.updateExtents()

    lyr_jtr = QgsVectorLayer("LineString?crs=EPSG:32750", "JTR_Sintetis", "memory")
    pr_j = lyr_jtr.dataProvider()
    fields_j = QgsFields()
    fields_j.append(QgsField("ID_JTR", QVariant.String, len=50))
    fields_j.append(QgsField("PENYULANG", QVariant.String, len=50))
    pr_j.addAttributes(fields_j)
    lyr_jtr.updateFields()

    fitur_jtr = []
    j_id = 1

    f = QgsFeature(lyr_jtr.fields(), j_id)
    f.setGeometry(QgsGeometry.fromPolylineXY([
        QgsPointXY(base_x + 4.0, base_y),
        QgsPointXY(base_x + 100.0, base_y),
    ]))
    f.setAttributes(["JTR-001", "Penyulang Manggar"])
    fitur_jtr.append(f)
    j_id += 1

    f = QgsFeature(lyr_jtr.fields(), j_id)
    f.setGeometry(QgsGeometry.fromPolylineXY([
        QgsPointXY(base_x + 100.0, base_y),
        QgsPointXY(base_x + 200.0, base_y),
    ]))
    f.setAttributes(["JTR-002", "Penyulang Manggar"])
    fitur_jtr.append(f)
    j_id += 1

    f = QgsFeature(lyr_jtr.fields(), j_id)
    f.setGeometry(QgsGeometry.fromPolylineXY([
        QgsPointXY(base_x + 205.0, base_y),
        QgsPointXY(base_x + 300.0, base_y),
    ]))
    f.setAttributes(["JTR-003", "Penyulang Manggar"])
    fitur_jtr.append(f)
    j_id += 1

    f = QgsFeature(lyr_jtr.fields(), j_id)
    f.setGeometry(QgsGeometry.fromPolylineXY([
        QgsPointXY(base_x + 490.0, base_y),
        QgsPointXY(base_x + 400.0, base_y),
    ]))
    f.setAttributes(["JTR-004", "Penyulang Batakan"])
    fitur_jtr.append(f)
    j_id += 1

    f = QgsFeature(lyr_jtr.fields(), j_id)
    f.setGeometry(QgsGeometry.fromPolylineXY([
        QgsPointXY(base_x + 540.0, base_y),
        QgsPointXY(base_x + 650.0, base_y),
    ]))
    f.setAttributes(["JTR-005", "Penyulang Batakan"])
    fitur_jtr.append(f)
    j_id += 1

    f = QgsFeature(lyr_jtr.fields(), j_id)
    f.setGeometry(QgsGeometry.fromPolylineXY([
        QgsPointXY(base_x + 100.0, base_y + 30.0),
        QgsPointXY(base_x + 200.0, base_y + 30.0),
    ]))
    f.setAttributes(["JTR-ISOLASI", "Penyulang Terputus"])
    fitur_jtr.append(f)
    j_id += 1

    f_nol = QgsFeature(lyr_jtr.fields(), j_id)
    f_nol.setGeometry(QgsGeometry.fromPolylineXY([
        QgsPointXY(base_x + 10.0, base_y + 10.0),
        QgsPointXY(base_x + 10.0, base_y + 10.0),
    ]))
    f_nol.setAttributes(["JTR-NOL", "Anomali"])
    fitur_jtr.append(f_nol)
    j_id += 1

    f_dup = QgsFeature(lyr_jtr.fields(), j_id)
    f_dup.setGeometry(QgsGeometry.fromPolylineXY([
        QgsPointXY(base_x + 100.0, base_y),
        QgsPointXY(base_x + 200.0, base_y),
    ]))
    f_dup.setAttributes(["JTR-002", "Penyulang Manggar"])
    fitur_jtr.append(f_dup)
    j_id += 1

    f_null = QgsFeature(lyr_jtr.fields(), j_id)
    f_null.setAttributes(["JTR-NULL", "Anomali"])
    fitur_jtr.append(f_null)
    j_id += 1

    pr_j.addFeatures(fitur_jtr)
    lyr_jtr.updateExtents()

    lyr_app = QgsVectorLayer("Point?crs=EPSG:32750", "APP_Sintetis", "memory")
    pr_a = lyr_app.dataProvider()
    fields_a = QgsFields()
    fields_a.append(QgsField("ID_PELANGGAN", QVariant.String, len=50))
    fields_a.append(QgsField("TARIF_DAYA", QVariant.String, len=50))
    pr_a.addAttributes(fields_a)
    lyr_app.updateFields()

    fitur_app = []
    a_id = 1

    f = QgsFeature(lyr_app.fields(), a_id)
    f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(base_x + 50.0, base_y + 0.1)))
    f.setAttributes(["541100000001", "R1/900VA"])
    fitur_app.append(f)
    a_id += 1

    f = QgsFeature(lyr_app.fields(), a_id)
    f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(base_x + 80.0, base_y - 0.2)))
    f.setAttributes(["541100000002", "R1/1300VA"])
    fitur_app.append(f)
    a_id += 1

    f = QgsFeature(lyr_app.fields(), a_id)
    f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(base_x + 60.0, base_y + 8.0)))
    f.setAttributes(["541100000003", "B1/2200VA"])
    fitur_app.append(f)
    a_id += 1

    f = QgsFeature(lyr_app.fields(), a_id)
    f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(base_x + 150.0, base_y + 26.0)))
    f.setAttributes(["541100000004", "R2/3500VA"])
    fitur_app.append(f)
    a_id += 1

    f = QgsFeature(lyr_app.fields(), a_id)
    f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(base_x + 50.0, base_y + 120.0)))
    f.setAttributes(["541100000005", "I1/6600VA"])
    fitur_app.append(f)
    a_id += 1

    f_null_app = QgsFeature(lyr_app.fields(), a_id)
    f_null_app.setAttributes(["541100009999", "NullGeom"])
    fitur_app.append(f_null_app)
    a_id += 1

    pr_a.addFeatures(fitur_app)
    lyr_app.updateExtents()

    return {
        "gardu": lyr_gardu,
        "jtr": lyr_jtr,
        "sltr": None,
        "app": lyr_app,
    }
