"""Modul orkestrasi pipeline eksekusi topologi GeoConnect-AI.

Menjalankan seluruh tahapan topologi dalam satu klik (one-click action):
Validasi -> Proyeksi CRS Kerja -> Snapping JTR -> Dangling Line ->
Komponen Aktif -> Deteksi Anomali APP -> SLTR Usulan -> Styling -> Layer Group.
Mendukung callback progres, pembatalan (cancellation), dan logging aman.
"""

import math
import os
import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from qgis.core import (
        QgsCoordinateTransform,
        QgsFeature,
        QgsFeatureRequest,
        QgsField,
        QgsFields,
        QgsGeometry,
        QgsMessageLog,
        QgsPointXY,
        QgsProject,
        QgsRectangle,
        QgsSpatialIndex,
        QgsVectorLayer,
        QgsWkbTypes,
        Qgis,
    )
    from qgis.PyQt.QtCore import QVariant
except ImportError:
    QgsCoordinateTransform = None
    QgsFeature = None
    QgsFeatureRequest = None
    QgsField = None
    QgsFields = None
    QgsGeometry = None
    QgsMessageLog = None
    QgsPointXY = None
    QgsProject = None
    QgsRectangle = None
    QgsSpatialIndex = None
    QgsVectorLayer = None
    QgsWkbTypes = None
    Qgis = None
    QVariant = None

from .anomali_app import deteksi_anomali_app
from .config import HasilPipeline, HasilValidasi, PipelineConfig
from .crs_utils import buat_transformasi, pastikan_crs_layer, tentukan_crs_kerja
from .dangling import deteksi_dangling, sambung_dangling
from .graph_builder import (
    bangun_graf,
    cari_connected_components,
    tandai_komponen_aktif,
)
from .exporter import simpan_dan_muat_permanen_gpkg
from .kawasan import (
    ambil_jtr_dan_tiang_kawasan_dari_master,
    bangun_geometri_kawasan,
    rekonstruksi_jtr_dari_kawasan,
    saring_fitur_kawasan,
)
from .layer_group import hapus_grup_hasil_lama, kelompokkan_layer, tentukan_nama_master
from .snapping import (
    auto_snap_jtr_ke_gardu,
    rapatkan_celah_jtr,
    sambung_komponen_jauh_ke_gardu,
)
from .styler import (
    terapkan_style_app_anomali,
    terapkan_style_dangling,
    terapkan_style_gardu,
    terapkan_style_jaringan_gabungan,
    terapkan_style_jtr_snapping,
    terapkan_style_sltr_usulan,
    terapkan_style_tiang,
)
from .usulan import buat_sltr_usulan
from .sltr_berantai import buat_sltr_berantai, ekstrak_daftar_polyline
from .validator import (
    ambil_nilai_id,
    bangun_skema_gabungan,
    buat_field_qgis,
    resolve_id_fitur,
    susun_atribut_dengan_asal,
    tambah_fitur_memori_aman,
    tentukan_daftar_indeks_id,
    validasi_data,
)


def log_pesan(pesan: str, level: str = "INFO", log_cb: Optional[Callable[[str, str], None]] = None):
    """Mencatat pesan ke log callback UI dan QgsMessageLog."""
    if log_cb:
        log_cb(pesan, level)

    if QgsMessageLog and Qgis:
        lvl_qgis = Qgis.MessageLevel.Info
        if level == "WARNING":
            lvl_qgis = Qgis.MessageLevel.Warning
        elif level == "ERROR":
            lvl_qgis = Qgis.MessageLevel.Critical
        elif level == "SUCCESS":
            lvl_qgis = Qgis.MessageLevel.Success
        QgsMessageLog.logMessage(pesan, "GeoConnect-AI", lvl_qgis)


def salin_dan_transformasi_fitur(daftar_fitur, transform):
    """Menyalin fitur dan mentransformasikan geometrinya ke CRS kerja jika transform aktif."""
    if not transform:
        return list(daftar_fitur)

    hasil_fitur = []
    for f in daftar_fitur:
        geom = f.geometry()
        if geom is None or geom.isNull() or geom.isEmpty():
            continue
        geom_salinan = QgsGeometry(geom)
        geom_salinan.transform(transform)

        f_baru = QgsFeature(f)
        f_baru.setGeometry(geom_salinan)
        hasil_fitur.append(f_baru)

    return hasil_fitur


def _buat_layer_salinan_titik(
    daftar_fitur: List[Any],
    nama_layer: str,
    jenis: str,
    field_id: Optional[str],
    crs: Any,
) -> Any:
    """Membuat memory layer salinan non-destruktif untuk fitur titik (Gardu / Tiang)."""
    if QgsVectorLayer is None or not daftar_fitur:
        return None

    crs_str = crs.authid() if crs and hasattr(crs, "authid") and crs.authid() else "EPSG:4326"
    layer_mem = QgsVectorLayer(f"Point?crs={crs_str}", nama_layer, "memory")
    pr = layer_mem.dataProvider()

    sample_f = daftar_fitur[0]
    fields_asli = sample_f.fields().toList() if hasattr(sample_f, "fields") else []
    fields_bersih = []
    indeks_asli = []
    nama_kolom_asli = set()
    for s_idx, sf in enumerate(fields_asli):
        s_low = sf.name().lower()
        tname_low = (sf.typeName() if hasattr(sf, "typeName") else "").lower()
        if s_low == "fid" or any(b in tname_low for b in ("binary", "blob", "bytearray")):
            continue
        nf = QgsField(sf)
        is_num = nf.isNumeric() if hasattr(nf, "isNumeric") else False
        if not is_num and ("str" in tname_low or "text" in tname_low or "char" in tname_low or nf.length() > 0):
            if "date" not in tname_low and "time" not in tname_low:
                nf.setLength(0)
        fields_bersih.append(nf)
        indeks_asli.append(s_idx)
        nama_kolom_asli.add(sf.name().upper())

    tambahan = []
    tambah_id_fitur = "ID_FITUR" not in nama_kolom_asli
    tambah_status = "STATUS" not in nama_kolom_asli
    if tambah_id_fitur:
        tambahan.append(buat_field_qgis("ID_FITUR", "string"))
    if tambah_status:
        tambahan.append(buat_field_qgis("STATUS", "string"))

    pr.addAttributes(fields_bersih + tambahan)
    layer_mem.updateFields()

    indeks_id = (
        tentukan_daftar_indeks_id(sample_f.fields(), field_id=field_id, jenis=jenis)
        if hasattr(sample_f, "fields")
        else []
    )

    fitur_out = []
    for f in daftar_fitur:
        nf = QgsFeature(layer_mem.fields())
        nf.setGeometry(QgsGeometry(f.geometry()))
        attrs = [f.attribute(si) for si in indeks_asli] if hasattr(f, "attribute") else []
        if tambah_id_fitur:
            val_id = resolve_id_fitur(f, indeks_id) if indeks_id else ambil_nilai_id(f, field_id, jenis=jenis)
            attrs.append(str(val_id))
        if tambah_status:
            attrs.append("ASLI")
        nf.setAttributes(attrs)
        fitur_out.append(nf)

    tambah_fitur_memori_aman(layer_mem, fitur_out)
    return layer_mem


def _cari_kandidat_sltr_project() -> List[Any]:
    """Mengembalikan daftar layer garis SLTR/STLTR di QgsProject saat dropdown SLTR kosong."""
    if QgsProject is None:
        return []
    pola_sltr = ("sltr", "stltr", "stl-tr", "stl_tr", "sambungan_luar", "sambungan_rumah")
    nama_hasil = {
        "sltr usulan", "sltr berantai usulan", "sltr terbaru", "sltr final",
        "penyambungan dangling", "jtr snapping", "jtr terbaru", "jtr final", "jtr & sltr terpadu",
    }
    try:
        kandidat = []
        for lyr in QgsProject.instance().mapLayers().values():
            if not hasattr(lyr, "geometryType") or int(getattr(lyr.geometryType(), "value", lyr.geometryType())) != 1:
                continue
            nl = (lyr.name() or "").strip().lower()
            if nl in nama_hasil:
                continue
            if any(p in nl for p in pola_sltr):
                prioritas = 0 if nl in ("sltr_p", "sltr", "sltr_exportfeatures") else 1
                kandidat.append((prioritas, -lyr.featureCount(), nl, lyr))
        kandidat.sort(key=lambda x: (x[0], x[1], x[2]))
        return [item[3] for item in kandidat]
    except Exception:
        return []


def _hitung_bbox_area_kerja(fitur_list: List[Any], buffer_m: float = 150.0) -> Optional[Any]:
    """Menghitung bounding box gabungan fitur kerja pada CRS kerja (meter)."""
    if QgsRectangle is None:
        return None
    bbox = QgsRectangle()
    bbox.setNull()
    for f in fitur_list:
        g = f.geometry() if hasattr(f, "geometry") else None
        if g and not g.isNull() and not g.isEmpty():
            b = g.boundingBox()
            if not b.isNull():
                if bbox.isNull():
                    bbox = QgsRectangle(b)
                else:
                    bbox.combineExtentWith(b)
    if not bbox.isNull() and buffer_m > 0:
        bbox.grow(buffer_m)
    return None if bbox.isNull() else bbox


def _ambil_dan_saring_sltr(
    layer_sltr_sumber: Any,
    field_id_sltr: Optional[str],
    crs_kerja: Any,
    bbox_kerja: Optional[Any],
) -> tuple:
    """Memvalidasi, mentransformasi, dan menyaring fitur SLTR agar tepat di area kerja."""
    if layer_sltr_sumber is None or not hasattr(layer_sltr_sumber, "isValid") or not layer_sltr_sumber.isValid():
        return [], [], 0

    crs_src = pastikan_crs_layer(layer_sltr_sumber)
    t_sltr = buat_transformasi(crs_src, crs_kerja)
    jumlah_total = layer_sltr_sumber.featureCount() if hasattr(layer_sltr_sumber, "featureCount") else 0

    # Layer master berukuran besar (mis. 178 rb fitur dari FileGDB): gunakan filter spasial cepat dengan guard .spx rusak
    if bbox_kerja is not None and QgsFeatureRequest is not None and (jumlah_total < 0 or jumlah_total > 5000):
        bbox_src = QgsRectangle(bbox_kerja)
        try:
            t_balik = buat_transformasi(crs_kerja, crs_src)
            if t_balik is not None:
                bbox_src = t_balik.transformBoundingBox(bbox_kerja)
        except Exception:
            pass

        sumber_str = (layer_sltr_sumber.source() or "").lower() if hasattr(layer_sltr_sumber, "source") else ""
        cukup_luas_gdb = False
        if ".gdb" in sumber_str and hasattr(layer_sltr_sumber, "extent"):
            ext_lyr = layer_sltr_sumber.extent()
            if ext_lyr is not None and not ext_lyr.isNull() and ext_lyr.area() > 0:
                rasio_area = bbox_src.intersect(ext_lyr).area() / ext_lyr.area() if bbox_src.intersects(ext_lyr) else 0.0
                cukup_luas_gdb = rasio_area >= 0.7

        if cukup_luas_gdb:
            kandidat_mentah = [
                f for f in layer_sltr_sumber.getFeatures()
                if f.geometry() and not f.geometry().isNull() and f.geometry().boundingBox().intersects(bbox_src)
            ]
        else:
            req = QgsFeatureRequest().setFilterRect(bbox_src)
            kandidat_mentah = list(layer_sltr_sumber.getFeatures(req))

            # Fallback bila indeks spasial provider (mis. .spx FileGDB) mengembalikan 0 fitur padahal layer tidak kosong
            if not kandidat_mentah and next(layer_sltr_sumber.getFeatures(), None) is not None:
                kandidat_mentah = [
                    f for f in layer_sltr_sumber.getFeatures()
                    if f.geometry() and not f.geometry().isNull() and f.geometry().boundingBox().intersects(bbox_src)
                ]

        indeks_sltr_id = (
            tentukan_daftar_indeks_id(layer_sltr_sumber.fields(), field_id=field_id_sltr, jenis="SLTR")
            if hasattr(layer_sltr_sumber, "fields")
            else []
        )
        valid_lokal = []
        bermasalah_lokal = []
        kunci_unik = set()
        for f in kandidat_mentah:
            g = f.geometry()
            val_id = None
            if indeks_sltr_id and hasattr(f, "attribute"):
                for idx_k in indeks_sltr_id:
                    vk = f.attribute(idx_k)
                    if vk is not None:
                        sk = str(vk).strip() if isinstance(vk, str) else str(vk)
                        if sk != "" and sk.upper() != "NULL":
                            val_id = sk if isinstance(vk, str) else vk
                            break
            if val_id is None:
                val_id = f.id()
            if g is None or g.isNull() or g.isEmpty():
                bermasalah_lokal.append({"fid": f.id(), "id_asal": val_id, "jenis": "SLTR", "alasan": "Geometri kosong"})
                continue
            if QgsWkbTypes is not None and g.type() != QgsWkbTypes.LineGeometry:
                bermasalah_lokal.append({"fid": f.id(), "id_asal": val_id, "jenis": "SLTR", "alasan": "Bukan geometri garis"})
                continue
            if g.length() <= 1e-7:
                bermasalah_lokal.append({"fid": f.id(), "id_asal": val_id, "jenis": "SLTR", "alasan": "Garis berpanjang nol"})
                continue
            kunci = (val_id, g.asWkt(4))
            if kunci in kunci_unik:
                continue
            kunci_unik.add(kunci)
            valid_lokal.append(f)
        diproses = len(kandidat_mentah)
        fitur_tr = salin_dan_transformasi_fitur(valid_lokal, t_sltr)
    else:
        val_sltr = validasi_data(layer_sltr_sumber, "SLTR", field_id_sltr)
        bermasalah_lokal = val_sltr.bermasalah
        diproses = len(val_sltr.valid) + len(val_sltr.bermasalah)
        fitur_tr = salin_dan_transformasi_fitur(val_sltr.valid, t_sltr)

    if bbox_kerja is not None:
        fitur_tr = [
            f for f in fitur_tr
            if f.geometry() and not f.geometry().isNull() and f.geometry().boundingBox().intersects(bbox_kerja)
        ]

    return fitur_tr, bermasalah_lokal, diproses


def _saring_sltr_non_degenerat(
    fitur_sltr: List[Any],
    fitur_app: Optional[List[Any]] = None,
) -> List[Any]:
    """Menyaring segmen SLTR stub/degenerat (< 0.8 m atau kedua ujung di 1 titik APP yang sama)."""
    if not fitur_sltr or QgsGeometry is None:
        return list(fitur_sltr) if fitur_sltr else []

    app_pts: List[Tuple[float, float]] = []
    app_grid: Dict[Tuple[int, int], List[int]] = {}
    if fitur_app:
        for f_a in fitur_app:
            g_a = f_a.geometry() if hasattr(f_a, "geometry") else None
            if g_a is None or g_a.isNull() or g_a.isEmpty():
                continue
            try:
                if hasattr(g_a, "isMultipart") and g_a.isMultipart():
                    mpts = g_a.asMultiPoint()
                    if not mpts:
                        continue
                    pt = (mpts[0].x(), mpts[0].y())
                else:
                    p = g_a.asPoint()
                    pt = (p.x(), p.y())
            except Exception:
                continue
            a_i = len(app_pts)
            app_pts.append(pt)
            app_grid.setdefault((int(pt[0] // 2.0), int(pt[1] // 2.0)), []).append(a_i)

    def _app_terdekat(pt_xy: Tuple[float, float], tol: float = 1.2) -> Optional[int]:
        gx, gy = int(pt_xy[0] // 2.0), int(pt_xy[1] // 2.0)
        best_ai = None
        best_d = tol
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for ai in app_grid.get((gx + dx, gy + dy), ()):
                    ax, ay = app_pts[ai]
                    d = math.hypot(pt_xy[0] - ax, pt_xy[1] - ay)
                    if d <= best_d:
                        best_d = d
                        best_ai = ai
        return best_ai

    hasil_sltr: List[Any] = []
    for f in fitur_sltr:
        g = f.geometry() if hasattr(f, "geometry") else None
        if g is None or g.isNull() or g.isEmpty():
            continue
        parts = ekstrak_daftar_polyline(g)
        if not parts:
            continue

        bagian_valid = []
        for part in parts:
            if len(part) < 2:
                continue
            panjang_part = sum(
                math.hypot(part[i + 1].x() - part[i].x(), part[i + 1].y() - part[i].y())
                for i in range(len(part) - 1)
            )
            p0 = (part[0].x(), part[0].y())
            p1 = (part[-1].x(), part[-1].y())
            chord = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            if panjang_part < 0.8 or chord < 0.8:
                continue
            if app_pts and panjang_part < 2.0:
                a0 = _app_terdekat(p0, tol=1.2)
                a1 = _app_terdekat(p1, tol=1.2)
                if a0 is not None and a0 == a1:
                    continue
            bagian_valid.append(part)

        if not bagian_valid:
            continue
        if len(bagian_valid) == len(parts):
            hasil_sltr.append(f)
        else:
            f_baru = QgsFeature(f)
            g_baru = (
                QgsGeometry.fromPolylineXY(bagian_valid[0])
                if len(bagian_valid) == 1
                else QgsGeometry.fromMultiPolylineXY(bagian_valid)
            )
            f_baru.setGeometry(g_baru)
            hasil_sltr.append(f_baru)

    return hasil_sltr


def _ambil_nilai_kolom(fitur: Any, nama_kolom: str, default: Any = "") -> Any:
    """Mengambil nilai atribut secara aman (case-insensitive) dari fitur QGIS."""
    if not hasattr(fitur, "fields") or not hasattr(fitur, "attribute"):
        return default
    idx = fitur.fields().indexOf(nama_kolom)
    if idx == -1:
        low = nama_kolom.lower()
        for i, fld in enumerate(fitur.fields()):
            if fld.name().lower() == low:
                idx = i
                break
    if idx == -1:
        return default
    val = fitur.attribute(idx)
    return default if val is None else val


def _tentukan_folder_output_permanen(
    config: PipelineConfig,
    daftar_layer: List[Any],
) -> str:
    """Menentukan direktori aman untuk menyimpan GeoPackage hasil `<nama_master>_done.gpkg`."""
    kandidat_dir = (getattr(config, "folder_output_permanen", None) or "").strip()
    if kandidat_dir:
        return os.path.join(os.path.abspath(kandidat_dir), "geoconnect_hasil")

    if QgsProject is not None:
        try:
            prj_file = (QgsProject.instance().fileName() or "").strip()
            if prj_file:
                return os.path.join(os.path.dirname(os.path.abspath(prj_file)), "geoconnect_hasil")
        except Exception:
            pass

    for lyr in daftar_layer:
        if lyr is None or not hasattr(lyr, "providerType"):
            continue
        try:
            if lyr.providerType() == "ogr" and hasattr(lyr, "source"):
                src = (lyr.source() or "").split("|")[0].strip()
                if src and os.path.exists(src):
                    parent = os.path.dirname(os.path.abspath(src))
                    if parent.lower().endswith(".gdb") or ".gdb" in os.path.basename(parent).lower():
                        parent = os.path.dirname(parent)
                    if os.path.isdir(parent):
                        return os.path.join(parent, "geoconnect_hasil")
        except Exception:
            continue

    return os.path.join(os.path.expanduser("~"), "GeoConnect_Hasil")


def sinkronkan_tjunction_jtr_sltr(
    layer_jtr: Optional[Any],
    layer_sltr: Optional[Any],
    fitur_app: Optional[List[Any]] = None,
    snap_sltr_ke_jtr_m: float = 1.0,
) -> int:
    """Menyinkronkan sambungan ujung SLTR ke badan JTR dan menyisipkan T-junction pada layer JTR.

    Beroperasi non-destruktif pada memory layer `JTR Final` dan `SLTR Final`
    sehingga keduanya tetap menjadi 2 layer terpisah di panel QGIS tetapi
    tersambung rapat secara topologi untuk simulasi aliran daya SINCAL.
    """
    if layer_jtr is None or layer_sltr is None or QgsPointXY is None or QgsGeometry is None:
        return 0
    if not hasattr(layer_jtr, "dataProvider") or not hasattr(layer_sltr, "dataProvider"):
        return 0

    entri_jtr: List[Dict[str, Any]] = []
    for f_j in layer_jtr.getFeatures():
        parts = ekstrak_daftar_polyline(f_j.geometry())
        if not parts:
            continue
        pts = [QgsPointXY(p.x(), p.y()) for p in parts[0]]
        if len(pts) < 2:
            continue
        entri_jtr.append({
            "fid": f_j.id(),
            "pts": pts,
            "geom": QgsGeometry.fromPolylineXY(pts),
            "diubah": False,
        })

    if not entri_jtr:
        return 0

    idx_jtr = QgsSpatialIndex() if QgsSpatialIndex else None
    if idx_jtr is not None:
        for i_u, item in enumerate(entri_jtr, start=1):
            fu = QgsFeature(i_u)
            fu.setGeometry(item["geom"])
            idx_jtr.addFeature(fu)

    idx_app = QgsSpatialIndex() if (QgsSpatialIndex and fitur_app) else None
    app_pts: Dict[int, Any] = {}
    if fitur_app:
        for ia, fa in enumerate(fitur_app, start=1):
            ga = fa.geometry() if hasattr(fa, "geometry") else None
            if ga and not ga.isNull() and not ga.isEmpty():
                app_pts[ia] = ga.asPoint()
                if idx_app is not None:
                    fai = QgsFeature(ia)
                    fai.setGeometry(ga)
                    idx_app.addFeature(fai)

    def _jarak_ke_app_terdekat(pt: Any) -> float:
        if not app_pts:
            return float("inf")
        if idx_app is not None and QgsRectangle is not None:
            bb = QgsRectangle(pt.x() - 1.5, pt.y() - 1.5, pt.x() + 1.5, pt.y() + 1.5)
            kands = idx_app.intersects(bb)
            if not kands:
                return float("inf")
            return min(pt.distance(app_pts[k]) for k in kands if k in app_pts)
        return min(pt.distance(pa) for pa in app_pts.values())

    tol_snap = max(float(snap_sltr_ke_jtr_m), 0.05)
    perubahan_sltr: Dict[int, Any] = {}
    jumlah_tersinkron = 0

    for f_s in layer_sltr.getFeatures():
        parts = ekstrak_daftar_polyline(f_s.geometry())
        if not parts:
            continue
        pts_s = [QgsPointXY(p.x(), p.y()) for p in parts[0]]
        if len(pts_s) < 2:
            continue

        sltr_diubah = False
        for idx_u in (0, -1):
            pt_u = pts_s[idx_u]
            if idx_jtr is not None and QgsRectangle is not None:
                bb = QgsRectangle(pt_u.x() - tol_snap, pt_u.y() - tol_snap, pt_u.x() + tol_snap, pt_u.y() + tol_snap)
                kands = [k - 1 for k in idx_jtr.intersects(bb) if 1 <= k <= len(entri_jtr)]
            else:
                kands = list(range(len(entri_jtr)))

            best_k = None
            best_d = float("inf")
            best_tap = None
            best_nv = 1
            for k_idx in kands:
                d_sq, p_near, nv, _ = entri_jtr[k_idx]["geom"].closestSegmentWithContext(pt_u)
                if d_sq < 0:
                    continue
                d = float(d_sq ** 0.5)
                if d <= (tol_snap + 1e-6) and d < best_d:
                    best_d = d
                    best_k = k_idx
                    best_tap = QgsPointXY(p_near.x(), p_near.y())
                    best_nv = int(nv)

            if best_k is not None and best_tap is not None:
                d_app = _jarak_ke_app_terdekat(pt_u)
                if not (d_app <= 0.5 and d_app + 1e-4 < best_d):
                    if best_d > 1e-4:
                        pts_s[idx_u] = best_tap
                        sltr_diubah = True
                    item_t = entri_jtr[best_k]
                    pts_t = item_t["pts"]
                    indeks_sisip = max(1, min(best_nv, len(pts_t)))
                    sudah = (
                        pts_t[indeks_sisip - 1].distance(best_tap) <= 1e-4
                        or (indeks_sisip < len(pts_t) and pts_t[indeks_sisip].distance(best_tap) <= 1e-4)
                    )
                    if not sudah:
                        pts_t.insert(indeks_sisip, QgsPointXY(best_tap.x(), best_tap.y()))
                        item_t["geom"] = QgsGeometry.fromPolylineXY(pts_t)
                        item_t["diubah"] = True
                    jumlah_tersinkron += 1

        if sltr_diubah:
            perubahan_sltr[f_s.id()] = QgsGeometry.fromPolylineXY(pts_s)

    if perubahan_sltr:
        layer_sltr.dataProvider().changeGeometryValues(perubahan_sltr)

    perubahan_jtr = {item["fid"]: item["geom"] for item in entri_jtr if item["diubah"]}
    if perubahan_jtr:
        layer_jtr.dataProvider().changeGeometryValues(perubahan_jtr)

    return jumlah_tersinkron


def gabung_dan_snap_jtr_sltr(
    fitur_jtr: List[Any],
    fitur_dangling: Optional[List[Any]] = None,
    fitur_sltr: Optional[List[Any]] = None,
    fitur_app: Optional[List[Any]] = None,
    snap_sltr_ke_jtr_m: float = 1.0,
    crs: Optional[Any] = None,
) -> Optional[Any]:
    """Menggabungkan JTR, sambungan dangling, dan SLTR ke satu layer utuh tersambung.

    Setiap segmen SLTR yang pangkalnya berjarak <= `snap_sltr_ke_jtr_m` dari JTR
    akan disambungkan tepat ke titik proyeksi pada JTR dan vertex T-junction
    disisipkan pada segmen JTR terkait agar seluruh jaringan menjadi satu graf
    yang terhubung rapat dalam satu layer (`JTR & SLTR Terpadu`).
    """
    if QgsVectorLayer is None or QgsPointXY is None or QgsGeometry is None:
        return None

    fitur_dangling = [
        f for f in (fitur_dangling or [])
        if str(_ambil_nilai_kolom(f, "STATUS", "")).upper() == "TERSAMBUNG"
    ]
    fitur_sltr = list(fitur_sltr or [])
    semua_asal = list(fitur_jtr) + fitur_dangling + fitur_sltr
    if not semua_asal:
        return None

    auth_id = crs.authid() if (crs and hasattr(crs, "authid") and crs.authid()) else "EPSG:32750"
    layer_terpadu = QgsVectorLayer(
        f"LineString?crs={auth_id}", "JTR & SLTR Terpadu", "memory"
    )
    pr = layer_terpadu.dataProvider()

    fields_dasar = [
        buat_field_qgis("ID_JARING", "string"),
        buat_field_qgis("JENIS", "string"),
        buat_field_qgis("STATUS", "string"),
        buat_field_qgis("ID_GARDU", "string"),
        buat_field_qgis("ID_SUMBER", "string"),
        buat_field_qgis("ID_TARGET", "string"),
        buat_field_qgis("JARAK_M", "double", prec=3),
        buat_field_qgis("METODE", "string"),
    ]
    fields_out, peta_salin, _ = bangun_skema_gabungan(fields_dasar, semua_asal)
    pr.addAttributes(fields_out.toList() if hasattr(fields_out, "toList") else fields_out)
    layer_terpadu.updateFields()
    jumlah_kolom = layer_terpadu.fields().count()

    # Siapkan entri JTR & Dangling agar dapat menerima sisipan vertex T-junction
    entri_utama: List[Dict[str, Any]] = []
    for f_j in fitur_jtr:
        parts = ekstrak_daftar_polyline(f_j.geometry())
        if not parts:
            continue
        pts = [QgsPointXY(p.x(), p.y()) for p in parts[0]]
        if len(pts) < 2:
            continue
        status_raw = str(_ambil_nilai_kolom(f_j, "STATUS", "UTUH")).upper()
        status_out = "JTR_SNAPPED" if status_raw == "SNAPPED" else "JTR_UTUH"
        id_jtr = str(_ambil_nilai_kolom(f_j, "ID_JTR", "") or "")
        entri_utama.append({
            "pts": pts,
            "geom": QgsGeometry.fromPolylineXY(pts),
            "asal": f_j,
            "dasar": [
                id_jtr,
                "JTR",
                status_out,
                str(_ambil_nilai_kolom(f_j, "ID_GARDU", "") or ""),
                id_jtr,
                str(_ambil_nilai_kolom(f_j, "ID_GARDU", "") or ""),
                round(float(_ambil_nilai_kolom(f_j, "JARAK_M", 0.0) or 0.0), 3),
                str(_ambil_nilai_kolom(f_j, "METODE", "") or ""),
            ],
        })

    for f_d in fitur_dangling:
        parts = ekstrak_daftar_polyline(f_d.geometry())
        if not parts:
            continue
        pts = [QgsPointXY(p.x(), p.y()) for p in parts[0]]
        if len(pts) < 2:
            continue
        id_jtr = str(_ambil_nilai_kolom(f_d, "ID_JTR", "") or "")
        id_tgt = str(_ambil_nilai_kolom(f_d, "ID_TARGET", "") or "")
        entri_utama.append({
            "pts": pts,
            "geom": QgsGeometry.fromPolylineXY(pts),
            "asal": f_d,
            "dasar": [
                f"{id_jtr}->{id_tgt}" if id_tgt else id_jtr,
                "DANGLING",
                "DANGLING_TERSAMBUNG",
                "",
                id_jtr,
                id_tgt,
                round(float(_ambil_nilai_kolom(f_d, "JARAK_M", 0.0) or 0.0), 3),
                "SAMBUNG_DANGLING",
            ],
        })

    idx_utama = QgsSpatialIndex() if QgsSpatialIndex else None
    if idx_utama is not None:
        for i_u, item in enumerate(entri_utama, start=1):
            fu = QgsFeature(i_u)
            fu.setGeometry(item["geom"])
            idx_utama.addFeature(fu)

    def _sisip_vertex_pada_utama(idx_target: int, pt_tap: Any, next_v: int) -> None:
        item_t = entri_utama[idx_target]
        pts_t = item_t["pts"]
        indeks_sisip = max(1, min(int(next_v), len(pts_t)))
        sudah = (
            pts_t[indeks_sisip - 1].distance(pt_tap) <= 1e-4
            or (indeks_sisip < len(pts_t) and pts_t[indeks_sisip].distance(pt_tap) <= 1e-4)
        )
        if not sudah:
            pts_t.insert(indeks_sisip, QgsPointXY(pt_tap.x(), pt_tap.y()))
            item_t["geom"] = QgsGeometry.fromPolylineXY(pts_t)

    # Sisipkan vertex ujung bridge dangling ke segmen JTR target agar graf vertex menyatu
    if entri_utama:
        for item_d in entri_utama:
            if item_d["dasar"][1] != "DANGLING":
                continue
            for pt_end in (item_d["pts"][0], item_d["pts"][-1]):
                if idx_utama is not None and QgsRectangle is not None:
                    bb = QgsRectangle(pt_end.x() - 0.15, pt_end.y() - 0.15, pt_end.x() + 0.15, pt_end.y() + 0.15)
                    kands = [k - 1 for k in idx_utama.intersects(bb) if 1 <= k <= len(entri_utama)]
                else:
                    kands = list(range(len(entri_utama)))
                for k_idx in kands:
                    if entri_utama[k_idx]["dasar"][1] != "JTR":
                        continue
                    d_sq, p_near, nv, _ = entri_utama[k_idx]["geom"].closestSegmentWithContext(pt_end)
                    if 0 <= d_sq <= (0.15 ** 2):
                        _sisip_vertex_pada_utama(k_idx, QgsPointXY(p_near.x(), p_near.y()), nv)

    # Indeks APP agar ujung SLTR yang menempel tepat pada APP tidak tertarik keluar dari APP
    idx_app = QgsSpatialIndex() if (QgsSpatialIndex and fitur_app) else None
    app_pts: Dict[int, Any] = {}
    if fitur_app:
        for ia, fa in enumerate(fitur_app, start=1):
            ga = fa.geometry() if hasattr(fa, "geometry") else None
            if ga and not ga.isNull() and not ga.isEmpty():
                app_pts[ia] = ga.asPoint()
                if idx_app is not None:
                    fai = QgsFeature(ia)
                    fai.setGeometry(ga)
                    idx_app.addFeature(fai)

    def _jarak_ke_app_terdekat(pt: Any) -> float:
        if not app_pts:
            return float("inf")
        if idx_app is not None and QgsRectangle is not None:
            bb = QgsRectangle(pt.x() - 1.5, pt.y() - 1.5, pt.x() + 1.5, pt.y() + 1.5)
            kands = idx_app.intersects(bb)
            if not kands:
                return float("inf")
            return min(pt.distance(app_pts[k]) for k in kands if k in app_pts)
        return min(pt.distance(pa) for pa in app_pts.values())

    entri_sltr_out: List[Dict[str, Any]] = []
    tol_snap = max(float(snap_sltr_ke_jtr_m), 0.05)

    for f_s in fitur_sltr:
        parts = ekstrak_daftar_polyline(f_s.geometry())
        if not parts:
            continue
        for part in parts:
            pts_s = [QgsPointXY(p.x(), p.y()) for p in part]
            if len(pts_s) < 2:
                continue

            if entri_utama:
                for idx_u in (0, -1):
                    pt_u = pts_s[idx_u]
                    if idx_utama is not None and QgsRectangle is not None:
                        bb = QgsRectangle(pt_u.x() - tol_snap, pt_u.y() - tol_snap, pt_u.x() + tol_snap, pt_u.y() + tol_snap)
                        kands = [k - 1 for k in idx_utama.intersects(bb) if 1 <= k <= len(entri_utama)]
                    else:
                        kands = list(range(len(entri_utama)))

                    best_k = None
                    best_d = float("inf")
                    best_tap = None
                    best_nv = 1
                    for k_idx in kands:
                        d_sq, p_near, nv, _ = entri_utama[k_idx]["geom"].closestSegmentWithContext(pt_u)
                        if d_sq < 0:
                            continue
                        d = float(d_sq ** 0.5)
                        if d <= (tol_snap + 1e-6) and d < best_d:
                            best_d = d
                            best_k = k_idx
                            best_tap = QgsPointXY(p_near.x(), p_near.y())
                            best_nv = int(nv)

                    if best_k is not None and best_tap is not None:
                        d_app = _jarak_ke_app_terdekat(pt_u)
                        # Jangan menggeser ujung yang berdiri tepat di titik APP, kecuali JTR lebih dekat
                        if not (d_app <= 0.5 and d_app + 1e-4 < best_d):
                            if best_d > 1e-4:
                                pts_s[idx_u] = best_tap
                            _sisip_vertex_pada_utama(best_k, best_tap, best_nv)

            status_raw = str(_ambil_nilai_kolom(f_s, "STATUS", "ASLI")).upper()
            status_out = "SLTR_USULAN" if status_raw == "USULAN" else "SLTR_ASLI"
            id_sumber = str(
                _ambil_nilai_kolom(f_s, "ID_SUMBER", "")
                or _ambil_nilai_kolom(f_s, "ID_APP", "")
                or ambil_nilai_id(f_s, jenis="SLTR")
                or ""
            )
            id_target = str(_ambil_nilai_kolom(f_s, "ID_TARGET", "") or "")
            id_jaring = f"{id_sumber}->{id_target}" if (id_sumber and id_target and id_sumber != id_target) else (id_sumber or id_target)
            metode_s = str(_ambil_nilai_kolom(f_s, "METODE", "") or ("USULAN" if status_raw == "USULAN" else "SLTR_ASLI"))
            jarak_s = round(float(_ambil_nilai_kolom(f_s, "JARAK_M", 0.0) or 0.0), 3)

            entri_sltr_out.append({
                "pts": pts_s,
                "geom": QgsGeometry.fromPolylineXY(pts_s),
                "asal": f_s,
                "dasar": [
                    id_jaring,
                    "SLTR",
                    status_out,
                    "",
                    id_sumber,
                    id_target,
                    jarak_s,
                    metode_s,
                ],
            })

    fitur_gabungan: List[Any] = []
    for item in entri_utama + entri_sltr_out:
        geom_out = item["geom"]
        if geom_out is None or geom_out.isNull() or geom_out.isEmpty():
            continue
        nf = QgsFeature(layer_terpadu.fields())
        nf.setGeometry(geom_out)
        nf.setAttributes(susun_atribut_dengan_asal(
            jumlah_kolom,
            item["dasar"],
            fitur_asal=item["asal"],
            peta_salin=peta_salin,
        ))
        fitur_gabungan.append(nf)

    if fitur_gabungan:
        tambah_fitur_memori_aman(layer_terpadu, fitur_gabungan)
    return layer_terpadu


def jalankan_pipeline(
    config: PipelineConfig,
    progress_cb: Optional[Callable[[int, str], None]] = None,
    cancel_cb: Optional[Callable[[], bool]] = None,
    log_cb: Optional[Callable[[str, str], None]] = None,
) -> HasilPipeline:
    """Menjalankan seluruh alur kerja perbaikan topologi GeoConnect-AI.

    Args:
        config: Konfigurasi pipeline lengkap.
        progress_cb: Callback (persen: int, pesan: str).
        cancel_cb: Callback () -> bool untuk mendeteksi pembatalan pengguna.
        log_cb: Callback (pesan: str, level: str) untuk pencatatan log UI.

    Returns:
        HasilPipeline: Hasil eksekusi pipeline lengkap.
    """
    waktu_mulai = time.time()
    hasil = HasilPipeline()

    def cek_batal() -> bool:
        if cancel_cb and cancel_cb():
            log_pesan("Proses dibatalkan oleh pengguna.", "WARNING", log_cb)
            hasil.sukses = False
            hasil.pesan_error = "Dibatalkan oleh pengguna."
            return True
        return False

    def update_progress(persen: int, teks: str):
        if progress_cb:
            progress_cb(persen, teks)
        log_pesan(teks, "INFO", log_cb)

    try:
        log_pesan("Memulai pipeline topologi GeoConnect-AI...", "INFO", log_cb)
        update_progress(5, "Tahap 1/8: Memvalidasi data masukan...")

        val_gardu = validasi_data(config.layer_gardu, "GARDU", config.field_id_gardu)
        val_jtr = (
            validasi_data(config.layer_jtr, "JTR", config.field_id_jtr)
            if config.layer_jtr
            else HasilValidasi()
        )
        val_app = validasi_data(config.layer_app, "APP", config.field_id_app)
        val_tiang = (
            validasi_data(config.layer_tiang, "TIANG", config.field_id_tiang)
            if config.layer_tiang
            else None
        )

        data_bermasalah = []
        data_bermasalah.extend(val_gardu.bermasalah)
        data_bermasalah.extend(val_jtr.bermasalah)
        data_bermasalah.extend(val_app.bermasalah)
        if val_tiang:
            data_bermasalah.extend(val_tiang.bermasalah)

        if cek_batal():
            return hasil

        update_progress(15, "Tahap 2/8: Menentukan CRS kerja terproyeksi (meter)...")
        crs_kerja = tentukan_crs_kerja(
            layer_jtr=config.layer_jtr,
            layer_gardu=config.layer_gardu,
            layer_app=config.layer_app,
            override_crs_auth_id=config.crs_kerja_auth_id,
        )
        log_pesan(f"CRS kerja yang digunakan: {crs_kerja.authid()} ({crs_kerja.description()})", "INFO", log_cb)

        # Siapkan transform ke CRS kerja untuk tiap layer (aman meski metadata CRS layer sumber kosong)
        t_gardu = buat_transformasi(pastikan_crs_layer(config.layer_gardu), crs_kerja) if config.layer_gardu else None
        t_jtr = buat_transformasi(pastikan_crs_layer(config.layer_jtr), crs_kerja) if config.layer_jtr else None
        t_app = buat_transformasi(pastikan_crs_layer(config.layer_app), crs_kerja) if config.layer_app else None
        t_tiang = buat_transformasi(pastikan_crs_layer(config.layer_tiang), crs_kerja) if config.layer_tiang else None

        # Salin fitur ke CRS kerja (layer sumber asli tidak disentuh)
        fitur_gardu = salin_dan_transformasi_fitur(val_gardu.valid, t_gardu)
        fitur_jtr = salin_dan_transformasi_fitur(val_jtr.valid, t_jtr)
        fitur_app = salin_dan_transformasi_fitur(val_app.valid, t_app)
        fitur_tiang = salin_dan_transformasi_fitur(val_tiang.valid, t_tiang) if val_tiang else []

        bbox_kerja = _hitung_bbox_area_kerja((fitur_gardu + fitur_app) or (fitur_jtr + fitur_tiang), buffer_m=180.0)
        fitur_sltr: List[Any] = []
        if config.layer_sltr is not None:
            fitur_sltr, sltr_bermasalah, _ = _ambil_dan_saring_sltr(
                layer_sltr_sumber=config.layer_sltr,
                field_id_sltr=config.field_id_sltr,
                crs_kerja=crs_kerja,
                bbox_kerja=bbox_kerja,
            )
            data_bermasalah.extend(sltr_bermasalah)
        else:
            for kandidat_sltr in _cari_kandidat_sltr_project():
                ft_k, sltr_bermasalah, _ = _ambil_dan_saring_sltr(
                    layer_sltr_sumber=kandidat_sltr,
                    field_id_sltr=config.field_id_sltr,
                    crs_kerja=crs_kerja,
                    bbox_kerja=bbox_kerja,
                )
                if ft_k:
                    fitur_sltr = ft_k
                    data_bermasalah.extend(sltr_bermasalah)
                    log_pesan(
                        f"Jalur SLTR eksisting ({len(fitur_sltr)} segmen area kerja) otomatis diambil dari layer '{kandidat_sltr.name()}'.",
                        "INFO",
                        log_cb,
                    )
                    break

        hasil.data_bermasalah = data_bermasalah
        total_diproses = (
            len(val_gardu.valid)
            + len(val_jtr.valid)
            + len(fitur_sltr)
            + len(val_app.valid)
            + (len(val_tiang.valid) if val_tiang else 0)
            + len(data_bermasalah)
        )
        total_valid = total_diproses - len(data_bermasalah)

        log_pesan(
            f"Validasi selesai: {total_valid} fitur valid, {len(data_bermasalah)} bermasalah disaring.",
            "SUCCESS" if len(data_bermasalah) == 0 else "WARNING",
            log_cb,
        )

        # Kecerdasan Kawasan (Gardu + SLTR + APP): saring JTR/Tiang di luar kawasan,
        # ambil dari MASTER kawasan fisik bila ada, atau rekonstruksi backbone JTR dari kawasan.
        jtr_luar_dibuang = 0
        jtr_master_jml = 0
        jtr_rekonstruksi_jml = 0
        if fitur_gardu and (fitur_app or fitur_sltr):
            kawasan = bangun_geometri_kawasan(fitur_gardu, fitur_app, fitur_sltr)
            if kawasan is not None:
                fitur_jtr, fitur_tiang, jtr_luar_dibuang, tiang_luar_dibuang = saring_fitur_kawasan(
                    fitur_jtr, fitur_tiang, kawasan
                )
                if jtr_luar_dibuang > 0 or tiang_luar_dibuang > 0:
                    log_pesan(
                        f"Filter kawasan fisik: {jtr_luar_dibuang} JTR & {tiang_luar_dibuang} Tiang di luar kawasan (mis-label kode) disaring.",
                        "WARNING",
                        log_cb,
                    )

                fitur_jtr, fitur_tiang, jtr_master_jml, tiang_master_jml = ambil_jtr_dan_tiang_kawasan_dari_master(
                    fitur_jtr=fitur_jtr,
                    fitur_tiang=fitur_tiang,
                    fitur_gardu=fitur_gardu,
                    kawasan=kawasan,
                    crs_kerja=crs_kerja,
                    layer_jtr_pilihan=config.layer_jtr,
                    layer_tiang_pilihan=config.layer_tiang,
                )
                if jtr_master_jml > 0 or tiang_master_jml > 0:
                    log_pesan(
                        f"Suplai kawasan dari MASTER: {jtr_master_jml} segmen JTR & {tiang_master_jml} Tiang diambil sesuai lokasi fisik Gardu/APP/SLTR.",
                        "SUCCESS",
                        log_cb,
                    )

            if not fitur_jtr:
                fitur_jtr = rekonstruksi_jtr_dari_kawasan(
                    fitur_gardu=fitur_gardu,
                    fitur_sltr=fitur_sltr,
                    fitur_tiang=fitur_tiang,
                    fitur_app=fitur_app,
                    field_id_gardu=config.field_id_gardu,
                    crs=crs_kerja,
                )
                jtr_rekonstruksi_jml = len(fitur_jtr)
                if jtr_rekonstruksi_jml > 0:
                    log_pesan(
                        f"Rekonstruksi JTR kawasan: {jtr_rekonstruksi_jml} jalur JTR dibentuk otomatis dari sebaran Gardu, pangkal SLTR, Tiang & APP.",
                        "SUCCESS",
                        log_cb,
                    )

        # Buat layer salinan non-destruktif untuk Tiang TR (jika diberikan) dan Gardu Distribusi
        if fitur_tiang:
            hasil.layer_tiang_hasil = _buat_layer_salinan_titik(
                daftar_fitur=fitur_tiang,
                nama_layer="Tiang TR",
                jenis="TIANG",
                field_id=config.field_id_tiang,
                crs=crs_kerja,
            )
            log_pesan(f"Layer Tiang TR disalin ke grup hasil ({len(fitur_tiang)} tiang).", "INFO", log_cb)
        if fitur_gardu:
            hasil.layer_gardu_hasil = _buat_layer_salinan_titik(
                daftar_fitur=fitur_gardu,
                nama_layer="Gardu Distribusi",
                jenis="GARDU",
                field_id=config.field_id_gardu,
                crs=crs_kerja,
            )

        if cek_batal():
            return hasil

        fitur_jtr_aktif = fitur_jtr
        jtr_snapped_count = 0
        jtr_utuh_count = len(fitur_jtr)

        if config.proses_snapping:
            update_progress(25, "Tahap 3/8: Menjalankan auto-snapping JTR ke Gardu...")
            # Titik tiang dan ujung SLTR agar tidak terlepas saat snapping JTR
            titik_jangkar = []
            for f_t in fitur_tiang:
                g_t = f_t.geometry()
                if g_t and not g_t.isEmpty():
                    titik_jangkar.append(g_t.asPoint())
            for f_s in fitur_sltr:
                g_s = f_s.geometry()
                if not g_s or g_s.isEmpty():
                    continue
                pts_s = g_s.asPolyline() if not g_s.isMultipart() else [
                    p for part in g_s.asMultiPolyline() for p in part
                ]
                if pts_s:
                    titik_jangkar.append(pts_s[0])
                    titik_jangkar.append(pts_s[-1])

            hasil_snap = auto_snap_jtr_ke_gardu(
                daftar_jtr=fitur_jtr,
                daftar_gardu=fitur_gardu,
                toleransi_m=config.toleransi.jtr_gardu_m,
                field_id_jtr=config.field_id_jtr,
                field_id_gardu=config.field_id_gardu,
                crs=crs_kerja,
                titik_jangkar=titik_jangkar,
                epsilon_jangkar_m=max(config.toleransi.epsilon_node_m, 0.05),
            )
            hasil.layer_jtr_snapped = hasil_snap.layer_hasil
            jml_jauh = 0
            if hasil.layer_jtr_snapped is not None:
                tol_celah = min(max(float(config.toleransi.jtr_gardu_m), 10.0), 15.0)
                jml_rapat = rapatkan_celah_jtr(
                    layer_jtr=hasil.layer_jtr_snapped,
                    daftar_gardu=fitur_gardu,
                    toleransi_rapat_m=tol_celah,
                    snap_langsung_m=3.5,
                    toleransi_rapat_kode_m=max(float(config.toleransi.jtr_gardu_m), 150.0),
                    daftar_referensi_kode=(fitur_tiang or []) + (fitur_app or []),
                )
                if jml_rapat > 0:
                    log_pesan(
                        f"Auto-rapat celah JTR Final: {jml_rapat} ujung/segmen terputus disambung utuh.",
                        "SUCCESS",
                        log_cb,
                    )
                jml_jauh = sambung_komponen_jauh_ke_gardu(
                    layer_jtr=hasil.layer_jtr_snapped,
                    daftar_gardu=fitur_gardu,
                    field_id_gardu=config.field_id_gardu,
                    toleransi_jauh_m=max(float(config.toleransi.jtr_gardu_m), 150.0),
                    toleransi_jauh_kode_m=max(float(config.toleransi.jtr_gardu_m), 300.0),
                    daftar_tiang=fitur_tiang,
                    daftar_app=fitur_app,
                )
                if jml_jauh > 0:
                    log_pesan(
                        f"Penjangkauan JTR jauh: {jml_jauh} Gardu/komponen JTR > toleransi standar disambung otomatis.",
                        "SUCCESS",
                        log_cb,
                    )
                fitur_jtr_aktif = list(hasil.layer_jtr_snapped.getFeatures())
            else:
                fitur_jtr_aktif = hasil_snap.fitur_hasil
            jtr_snapped_count = hasil_snap.jumlah_snapped + jml_jauh
            jtr_utuh_count = hasil_snap.jumlah_utuh
            garis_baru_gardu = sum(
                1 for d in hasil_snap.detail_log if d.get("metode") == "GARIS_BARU_GARDU"
            )
            tambahan_log = f" (+{garis_baru_gardu} jalur baru Gardu)" if garis_baru_gardu else ""
            log_pesan(
                f"Snapping JTR selesai: {jtr_snapped_count} segmen tersambung ke Gardu{tambahan_log}, {jtr_utuh_count} segmen utuh.",
                "SUCCESS",
                log_cb,
            )

        if cek_batal():
            return hasil

        dangling_terdeteksi = 0
        dangling_tersambung = 0
        dangling_tak_tersambung = 0
        fitur_garis_penghubung = []

        if config.proses_dangling:
            update_progress(40, "Tahap 4/8: Memeriksa dan menyambungkan garis dangling...")
            dangling_list = deteksi_dangling(
                daftar_jtr=fitur_jtr_aktif,
                daftar_gardu=fitur_gardu,
                epsilon_m=config.toleransi.epsilon_node_m,
                field_id_jtr=config.field_id_jtr,
                field_id_gardu=config.field_id_gardu,
            )
            dangling_terdeteksi = len(dangling_list)

            hasil_dangling = sambung_dangling(
                daftar_dangling=dangling_list,
                daftar_jtr=fitur_jtr_aktif,
                toleransi_m=config.toleransi.dangling_m,
                field_id_jtr=config.field_id_jtr,
                crs=crs_kerja,
            )
            hasil.layer_dangling = hasil_dangling.layer_hasil
            dangling_tersambung = hasil_dangling.jumlah_tersambung
            dangling_tak_tersambung = hasil_dangling.jumlah_tidak_tersambung
            fitur_garis_penghubung = hasil_dangling.fitur_penghubung
            log_pesan(
                f"Analisis Dangling selesai: {dangling_terdeteksi} terdeteksi, {dangling_tersambung} tersambung.",
                "SUCCESS",
                log_cb,
            )

        if cek_batal():
            return hasil

        update_progress(55, "Tahap 5/8: Menganalisis jaringan aktif yang terhubung ke Gardu...")
        gabungan_segmen_jtr = []
        uid_counter = 1
        for f_j in fitur_jtr_aktif:
            f_copy = QgsFeature(f_j)
            f_copy.setId(uid_counter)
            gabungan_segmen_jtr.append(f_copy)
            uid_counter += 1
        for f_d in fitur_garis_penghubung:
            f_copy = QgsFeature(f_d)
            f_copy.setId(uid_counter)
            gabungan_segmen_jtr.append(f_copy)
            uid_counter += 1

        graf = bangun_graf(
            daftar_segmen=gabungan_segmen_jtr,
            daftar_gardu=fitur_gardu,
            epsilon=config.toleransi.epsilon_node_m,
        )
        daftar_komponen = cari_connected_components(graf)

        # Saring segmen SLTR stub/degenerat agar tidak mengaburkan keterhubungan topologi
        if fitur_sltr:
            fitur_sltr = _saring_sltr_non_degenerat(fitur_sltr, fitur_app=fitur_app)

        aktif_comp_ids, aktif_segmen_ids = tandai_komponen_aktif(
            graf=graf,
            daftar_komponen=daftar_komponen,
            log_cb=lambda msg: log_pesan(msg, "WARNING", log_cb),
        )

        # Sertakan juga komponen JTR terpisah (mis. jurusan kabel tanah atau gardu pedesaan
        # dengan toleransi jarak <= max(jtr_gardu_m, 25 m) atau menempel Tiang TR / SLTR <= 10 m)
        # menggunakan QgsSpatialIndex O(log N) agar cepat di skala provinsi/master.
        tol_gardu_komp = max(float(config.toleransi.jtr_gardu_m), 25.0)
        idx_gardu_aktif = QgsSpatialIndex() if (QgsSpatialIndex and fitur_gardu) else None
        geom_gardu_map: Dict[int, Any] = {}
        if fitur_gardu:
            for gi, fg in enumerate(fitur_gardu, start=1):
                gg = fg.geometry() if hasattr(fg, "geometry") else None
                if gg is not None and not gg.isNull() and not gg.isEmpty():
                    geom_gardu_map[gi] = gg
                    if idx_gardu_aktif is not None:
                        fg_i = QgsFeature(gi)
                        fg_i.setGeometry(gg)
                        idx_gardu_aktif.addFeature(fg_i)

        idx_ref_aktif = QgsSpatialIndex() if QgsSpatialIndex else None
        geom_ref_map: Dict[int, Any] = {}
        referensi_jaringan = []
        for f_ref in (fitur_tiang or []) + (fitur_sltr or []):
            g_ref = f_ref.geometry() if hasattr(f_ref, "geometry") else None
            if g_ref is not None and not g_ref.isNull() and not g_ref.isEmpty():
                rid = len(geom_ref_map) + 1
                geom_ref_map[rid] = g_ref
                if idx_ref_aktif is not None:
                    fr_i = QgsFeature(rid)
                    fr_i.setGeometry(g_ref)
                    idx_ref_aktif.addFeature(fr_i)
                else:
                    referensi_jaringan.append((g_ref, g_ref.boundingBox()))

        if geom_gardu_map or geom_ref_map:
            for comp in daftar_komponen:
                if comp["id_komponen"] in aktif_comp_ids:
                    continue
                komp_terpakai = False
                for sid in comp.get("segmen_ids", ()):
                    info_seg = graf.get("segmen_info", {}).get(sid)
                    s_obj = info_seg.get("segmen_obj") if info_seg else None
                    g_seg = s_obj.geometry() if (s_obj is not None and hasattr(s_obj, "geometry")) else None
                    if g_seg is None or g_seg.isNull() or g_seg.isEmpty():
                        continue
                    bbox_seg = g_seg.boundingBox()

                    if idx_gardu_aktif is not None:
                        bb_g = QgsRectangle(bbox_seg)
                        bb_g.grow(tol_gardu_komp)
                        for gid_k in idx_gardu_aktif.intersects(bb_g):
                            gg = geom_gardu_map.get(gid_k)
                            if gg is not None and g_seg.distance(gg) <= tol_gardu_komp:
                                komp_terpakai = True
                                break
                    if komp_terpakai:
                        break

                    if idx_ref_aktif is not None:
                        bb_r = QgsRectangle(bbox_seg)
                        bb_r.grow(10.0)
                        for rid_k in idx_ref_aktif.intersects(bb_r):
                            gr = geom_ref_map.get(rid_k)
                            if gr is not None and g_seg.distance(gr) <= 10.0:
                                komp_terpakai = True
                                break
                    elif referensi_jaringan:
                        bb_r = QgsRectangle(bbox_seg)
                        bb_r.grow(10.0)
                        for g_ref, bbox_ref in referensi_jaringan:
                            if bb_r.intersects(bbox_ref) and g_seg.distance(g_ref) <= 10.0:
                                komp_terpakai = True
                                break
                    if komp_terpakai:
                        break
                if komp_terpakai:
                    aktif_comp_ids.add(comp["id_komponen"])
                    aktif_segmen_ids.update(comp["segmen_ids"])

        # Filter kumpulan segmen yang berada pada jaringan aktif saja
        segmen_jaringan_aktif = [
            s for s in gabungan_segmen_jtr if s.id() in aktif_segmen_ids
        ]
        # Jika fallback tidak menemukan segmen aktif, gunakan semua segmen JTR
        if not segmen_jaringan_aktif:
            segmen_jaringan_aktif = gabungan_segmen_jtr

        log_pesan(
            f"Analisis topologi graf: {len(daftar_komponen)} komponen terdeteksi, {len(segmen_jaringan_aktif)} segmen pada jaringan aktif.",
            "INFO",
            log_cb,
        )

        if cek_batal():
            return hasil

        app_total = len(fitur_app)
        app_ada = 0
        app_tidak_ada = 0
        sltr_usulan_dibuat = 0
        app_tanpa_usulan = 0
        ml_tuning_mode = "BASELINE_TERKALIBRASI"

        if config.proses_anomali_app:
            update_progress(70, "Tahap 6/8: Menganalisis anomali keterhubungan APP (kWh meter)...")
            mode_berantai = bool(getattr(config, "sltr_berantai", False))
            # Pada mode SLTR Berantai, APP dianggap ADA hanya jika benar-benar menempel fisik
            # pada garis JTR aktif atau SLTR valid (maks 1.0 m) agar titik jauh tidak salah jadi hijau tanpa garis.
            cover_efektif_m = (
                min(float(config.toleransi.app_cover_m), 1.0)
                if mode_berantai
                else float(config.toleransi.app_cover_m)
            )
            gabungan_garis_cover = (
                list(segmen_jaringan_aktif) + list(fitur_sltr)
                if mode_berantai
                else list(gabungan_segmen_jtr) + list(fitur_sltr)
            )

            hasil_anomali = deteksi_anomali_app(
                daftar_app=fitur_app,
                daftar_jaringan=gabungan_garis_cover,
                app_cover_m=cover_efektif_m,
                field_id_app=config.field_id_app,
                field_id_jaringan=config.field_id_jtr,
                crs=crs_kerja,
            )
            hasil.layer_app_anomali = hasil_anomali.layer_hasil
            app_ada = hasil_anomali.jumlah_ada
            app_tidak_ada = hasil_anomali.jumlah_tidak_ada

            log_pesan(
                f"Keterhubungan APP: {app_ada} ADA (tersambung), {app_tidak_ada} TIDAK ADA (anomali).",
                "SUCCESS" if app_tidak_ada == 0 else "WARNING",
                log_cb,
            )

            update_progress(80, "Tahap 7/8: Membuat usulan sambungan SLTR untuk APP anomali...")
            # Gabungkan segmen JTR aktif dan SLTR asli yang terhubung ke jaringan aktif
            jaringan_target_usulan = list(segmen_jaringan_aktif)
            if fitur_sltr:
                semua_segmen_penuh = list(gabungan_segmen_jtr)
                sltr_dengan_uid = []
                for f_s in fitur_sltr:
                    f_scopy = QgsFeature(f_s)
                    f_scopy.setId(uid_counter)
                    semua_segmen_penuh.append(f_scopy)
                    sltr_dengan_uid.append(f_scopy)
                    uid_counter += 1

                graf_penuh = bangun_graf(
                    daftar_segmen=semua_segmen_penuh,
                    daftar_gardu=fitur_gardu,
                    epsilon=max(config.toleransi.epsilon_node_m, cover_efektif_m),
                )
                komp_penuh = cari_connected_components(graf_penuh)
                _, aktif_penuh_ids = tandai_komponen_aktif(graf=graf_penuh, daftar_komponen=komp_penuh)
                sltr_aktif = [s for s in sltr_dengan_uid if s.id() in aktif_penuh_ids]
                jaringan_target_usulan.extend(sltr_aktif)

            if mode_berantai:
                app_untuk_rantai = [
                    item["feature"]
                    for item in hasil_anomali.detail_app
                    if item.get("status") == "TIDAK ADA" and item.get("feature") is not None
                ]
                app_eksisting = [
                    item["feature"]
                    for item in hasil_anomali.detail_app
                    if item.get("status") == "ADA" and item.get("feature") is not None
                ]
                if app_untuk_rantai:
                    # Kasus 1: Ada APP Merah (TIDAK ADA) -> sambungkan ke APP Hijau terdekat
                    # (yang baru berderajat 1) atau Tiang/JTR aktif terdekat.
                    sltr_asli_untuk_rantai = fitur_sltr if fitur_sltr else None
                elif fitur_sltr:
                    # Kasus 2: Seluruh APP sudah tersambung ke SLTR eksisting -> salin dan
                    # pertahankan seluruh jalur & atribut SLTR asli tanpa menghapusnya.
                    app_untuk_rantai = []
                    sltr_asli_untuk_rantai = fitur_sltr
                else:
                    # Kasus 3: Layer SLTR belum tersedia -> bangun ulang rantai SLTR penuh.
                    app_untuk_rantai = fitur_app
                    app_eksisting = None
                    sltr_asli_untuk_rantai = None

                hasil_berantai = buat_sltr_berantai(
                    daftar_app=app_untuk_rantai,
                    daftar_jaringan_aktif=segmen_jaringan_aktif,
                    daftar_tiang=fitur_tiang,
                    maks_jarak_sumber_m=config.toleransi.app_usulan_maks_m,
                    field_id_app=config.field_id_app,
                    field_id_jaringan=config.field_id_jtr,
                    field_id_tiang=config.field_id_tiang,
                    crs=crs_kerja,
                    daftar_app_eksisting=app_eksisting,
                    daftar_sltr_asli=sltr_asli_untuk_rantai,
                    izinkan_bercabang=bool(getattr(config, "sltr_bercabang", True)),
                )
                hasil.layer_sltr_usulan = hasil_berantai.layer_hasil
                sltr_usulan_dibuat = hasil_berantai.jumlah_app_tersambung
                app_tanpa_usulan = hasil_berantai.jumlah_app_tanpa_usulan
                pola_txt = "Bercabang Pola Master" if bool(getattr(config, "sltr_bercabang", True)) else "1 In, Maks 1 Out"
                if getattr(hasil_berantai, "auto_tuned", False) and getattr(hasil_berantai, "info_tuning", None):
                    it_ml = hasil_berantai.info_tuning
                    ml_tuning_mode = str(it_ml.get("mode", ml_tuning_mode))
                    log_pesan(
                        f"Auto-Tuning ML On-the-Fly ({ml_tuning_mode}): "
                        f"radius sumber {it_ml.get('maks_sumber_m')} m, radius antar-APP {it_ml.get('maks_antar_app_m')} m "
                        f"(P95 data={it_ml.get('p95_lokal_m')} m).",
                        "INFO",
                        log_cb,
                    )
                log_pesan(
                    f"SLTR Final ({pola_txt}): {sltr_usulan_dibuat} APP tersambung dalam "
                    f"{hasil_berantai.jumlah_rantai} rantai, {app_tanpa_usulan} tanpa usulan | "
                    f"ML Link-Prediction (Akurasi: {hasil_berantai.akurasi_model_ml:.1%}, Rata Skor: {hasil_berantai.rata_skor_ml:.3f}).",
                    "SUCCESS",
                    log_cb,
                )
            else:
                hasil_usulan = buat_sltr_usulan(
                    daftar_app_anomali=hasil_anomali.detail_app,
                    daftar_jaringan_aktif=jaringan_target_usulan,
                    app_usulan_maks_m=config.toleransi.app_usulan_maks_m,
                    field_id_jaringan=config.field_id_jtr,
                    crs=crs_kerja,
                    daftar_sltr_asli=fitur_sltr,
                    field_id_sltr=config.field_id_sltr,
                )
                hasil.layer_sltr_usulan = hasil_usulan.layer_hasil
                sltr_usulan_dibuat = hasil_usulan.jumlah_usulan
                app_tanpa_usulan = hasil_usulan.jumlah_tanpa_usulan

                log_pesan(
                    f"Usulan SLTR: { len(fitur_sltr) } SLTR asli disalin, {sltr_usulan_dibuat} usulan baru dibuat ke jaringan aktif, {app_tanpa_usulan} tanpa usulan (jarak > {config.toleransi.app_usulan_maks_m}m).",
                    "SUCCESS",
                    log_cb,
                )

        if cek_batal():
            return hasil

        # Sinkronkan ujung pangkal SLTR Final ke JTR Final & sisipkan vertex T-junction
        # agar keduanya menjadi 2 layer terpisah yang tersambung rapat 100% tanpa Dangling.
        if hasil.layer_jtr_snapped is not None and hasil.layer_sltr_usulan is not None:
            jml_sinkron = sinkronkan_tjunction_jtr_sltr(
                layer_jtr=hasil.layer_jtr_snapped,
                layer_sltr=hasil.layer_sltr_usulan,
                fitur_app=fitur_app,
                snap_sltr_ke_jtr_m=max(1.0, float(config.toleransi.app_cover_m)),
            )
            log_pesan(
                f"Topologi T-junction SLTR Final ↔ JTR Final tersinkron ({jml_sinkron} titik temu).",
                "SUCCESS",
                log_cb,
            )

        # Perbarui status titik pada layer APP menjadi 'ADA' (HIJAU) bila kini sudah tersambung SLTR Final / JTR Final
        app_tersambung_final = app_ada
        if config.proses_anomali_app and bool(getattr(config, "sltr_berantai", False)) and hasil.layer_app_anomali is not None:
            idx_st = hasil.layer_app_anomali.fields().indexOf("STATUS")
            if idx_st != -1:
                idx_garis_final = QgsSpatialIndex() if QgsSpatialIndex else None
                geom_garis_final: Dict[int, Any] = {}
                for lyr_g in (hasil.layer_sltr_usulan, hasil.layer_jtr_snapped):
                    if lyr_g is None or not hasattr(lyr_g, "getFeatures"):
                        continue
                    for fg in lyr_g.getFeatures():
                        gg = fg.geometry()
                        if gg is None or gg.isNull() or gg.isEmpty():
                            continue
                        gid_f = len(geom_garis_final) + 1
                        geom_garis_final[gid_f] = gg
                        if idx_garis_final is not None:
                            fi_g = QgsFeature(gid_f)
                            fi_g.setGeometry(gg)
                            idx_garis_final.addFeature(fi_g)

                tol_hijau = max(1.5, float(config.toleransi.app_cover_m))
                perubahan_attr: Dict[int, Dict[int, Any]] = {}
                hijau_count = 0
                for fa in hasil.layer_app_anomali.getFeatures():
                    ga = fa.geometry()
                    if ga is None or ga.isNull() or ga.isEmpty():
                        continue
                    sudah_terhubung = False
                    if idx_garis_final is not None and QgsRectangle is not None:
                        bb_a = ga.boundingBox()
                        bb_a.grow(tol_hijau)
                        for kg in idx_garis_final.intersects(bb_a):
                            gg = geom_garis_final.get(kg)
                            if gg is not None and ga.distance(gg) <= tol_hijau:
                                sudah_terhubung = True
                                break
                    else:
                        sudah_terhubung = any(ga.distance(gg) <= tol_hijau for gg in geom_garis_final.values())

                    if sudah_terhubung:
                        hijau_count += 1
                        if str(fa.attribute(idx_st) or "").upper() != "ADA":
                            perubahan_attr[fa.id()] = {idx_st: "ADA"}

                if perubahan_attr:
                    hasil.layer_app_anomali.dataProvider().changeAttributeValues(perubahan_attr)
                app_tersambung_final = hijau_count
                log_pesan(
                    f"Status APP diperbarui: {app_tersambung_final}/{app_total} titik APP tersambung ke SLTR Final (Hijau).",
                    "SUCCESS",
                    log_cb,
                )

        nama_master = tentukan_nama_master([
            config.layer_gardu,
            config.layer_jtr,
            config.layer_sltr,
            config.layer_app,
            config.layer_tiang,
        ])

        path_gpkg_tersimpan = None
        if bool(getattr(config, "simpan_permanen", False)) or bool(getattr(config, "folder_output_permanen", None)):
            if config.proses_layer_group:
                hapus_grup_hasil_lama(nama_master=nama_master)
            folder_out = _tentukan_folder_output_permanen(
                config,
                [
                    config.layer_gardu,
                    config.layer_jtr,
                    config.layer_sltr,
                    config.layer_app,
                    config.layer_tiang,
                ],
            )
            slug_master = re.sub(r"[^A-Za-z0-9._-]+", "_", nama_master).strip("_") or "GeoConnect_AI"
            gpkg_path = os.path.join(folder_out, f"{slug_master}_done.gpkg")
            entri_permanen = [
                ("app", "APP_Anomali", "APP Anomali", hasil.layer_app_anomali, terapkan_style_app_anomali if config.proses_styling else None),
                ("tiang", "Tiang_TR", "Tiang TR", hasil.layer_tiang_hasil, terapkan_style_tiang if config.proses_styling else None),
                ("gardu", "Gardu_Distribusi", "Gardu Distribusi", hasil.layer_gardu_hasil, terapkan_style_gardu if config.proses_styling else None),
                ("sltr", "SLTR_Final", "SLTR Final", hasil.layer_sltr_usulan, terapkan_style_sltr_usulan if config.proses_styling else None),
                ("jtr", "JTR_Final", "JTR Final", hasil.layer_jtr_snapped, terapkan_style_jtr_snapping if config.proses_styling else None),
                ("dangling", "Penyambungan_Dangling", "Penyambungan Dangling", hasil.layer_dangling, terapkan_style_dangling if config.proses_styling else None),
            ]
            peta_ogr, err_gpkg = simpan_dan_muat_permanen_gpkg(entri_permanen, gpkg_path)
            if peta_ogr and err_gpkg is None:
                if "app" in peta_ogr:
                    hasil.layer_app_anomali = peta_ogr["app"]
                if "tiang" in peta_ogr:
                    hasil.layer_tiang_hasil = peta_ogr["tiang"]
                if "gardu" in peta_ogr:
                    hasil.layer_gardu_hasil = peta_ogr["gardu"]
                if "sltr" in peta_ogr:
                    hasil.layer_sltr_usulan = peta_ogr["sltr"]
                if "jtr" in peta_ogr:
                    hasil.layer_jtr_snapped = peta_ogr["jtr"]
                if "dangling" in peta_ogr:
                    hasil.layer_dangling = peta_ogr["dangling"]
                path_gpkg_tersimpan = gpkg_path
                hasil.path_gpkg_tersimpan = gpkg_path
                log_pesan(
                    f"Hasil topologi & simbologi disimpan permanen ke disk: {gpkg_path}",
                    "SUCCESS",
                    log_cb,
                )
            elif err_gpkg:
                log_pesan(
                    f"Peringatan penyimpanan permanen GPKG ({err_gpkg}); hasil tetap aktif di memory layer.",
                    "WARNING",
                    log_cb,
                )

        if config.proses_styling and path_gpkg_tersimpan is None:
            update_progress(90, "Tahap 8/8: Menerapkan styling visual tematik...")
            if hasil.layer_app_anomali:
                terapkan_style_app_anomali(hasil.layer_app_anomali)
            if hasil.layer_sltr_usulan:
                terapkan_style_sltr_usulan(hasil.layer_sltr_usulan)
            if hasil.layer_dangling:
                terapkan_style_dangling(hasil.layer_dangling)
            if hasil.layer_jtr_snapped:
                terapkan_style_jtr_snapping(hasil.layer_jtr_snapped)
            if hasil.layer_gardu_hasil:
                terapkan_style_gardu(hasil.layer_gardu_hasil)
            if hasil.layer_tiang_hasil:
                terapkan_style_tiang(hasil.layer_tiang_hasil)
        elif config.proses_styling:
            update_progress(90, "Tahap 8/8: Menerapkan styling visual tematik...")

        if config.proses_layer_group:
            grup = kelompokkan_layer(
                layer_jtr_snapped=hasil.layer_jtr_snapped,
                layer_dangling=hasil.layer_dangling,
                layer_app_anomali=hasil.layer_app_anomali,
                layer_sltr_usulan=hasil.layer_sltr_usulan,
                layer_gardu_hasil=hasil.layer_gardu_hasil,
                layer_tiang_hasil=hasil.layer_tiang_hasil,
                nama_master=nama_master,
                layer_jaringan_gabungan=hasil.layer_jaringan_gabungan,
            )
            nama_grup = grup.name() if grup is not None else f"{nama_master}_done"
            hasil.nama_grup_hasil = nama_grup
            log_pesan(f"Layer hasil dikelompokkan ke dalam grup '{nama_grup}'.", "INFO", log_cb)

        # Susun ringkasan akhir
        hasil.waktu_eksekusi_detik = time.time() - waktu_mulai
        hasil.ringkasan = {
            "total_data_diproses": total_diproses,
            "total_data_valid": total_valid,
            "total_data_bermasalah": len(data_bermasalah),
            "jtr_snapped": jtr_snapped_count,
            "jtr_utuh": jtr_utuh_count,
            "dangling_terdeteksi": dangling_terdeteksi,
            "dangling_tersambung": dangling_tersambung,
            "dangling_tak_tersambung": dangling_tak_tersambung,
            "app_total": app_total,
            "app_ada": app_ada,
            "app_tidak_ada": app_tidak_ada,
            "app_tersambung_final": app_tersambung_final,
            "sltr_asli_disalin": len(fitur_sltr),
            "tiang_disalin": len(fitur_tiang),
            "sltr_usulan_dibuat": sltr_usulan_dibuat,
            "app_tanpa_usulan": app_tanpa_usulan,
            "jtr_luar_kawasan_dibuang": jtr_luar_dibuang,
            "jtr_master_diambil": jtr_master_jml,
            "jtr_rekonstruksi_kawasan": jtr_rekonstruksi_jml,
            "ml_tuning_mode": ml_tuning_mode,
            "path_gpkg_tersimpan": path_gpkg_tersimpan,
        }
        hasil.sukses = True

        update_progress(100, "Seluruh proses topologi GeoConnect-AI berhasil diselesaikan!")
        log_pesan("Pipeline topologi selesai dengan sukses.", "SUCCESS", log_cb)

    except Exception as e:
        import traceback
        hasil.sukses = False
        hasil.pesan_error = f"Terjadi kesalahan saat menjalankan pipeline: {str(e)}"
        hasil.waktu_eksekusi_detik = time.time() - waktu_mulai
        log_pesan(f"ERROR FATAL: {str(e)}", "ERROR", log_cb)
        log_pesan(traceback.format_exc(), "ERROR", log_cb)

    return hasil
