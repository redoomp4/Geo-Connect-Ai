"""Modul pembuatan jalur SLTR berantai (daisy-chain) dengan batasan topologi.

Menghasilkan usulan garis SLTR dari JTR/Tiang ke titik APP secara berantai
dengan aturan ketat: setiap titik APP maksimal terhubung ke 2 garis
(1 garis input dari sumber/APP sebelumnya, dan maksimal 1 garis output ke APP berikutnya).
"""

import json
import math
import os
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    from qgis.core import (
        QgsFeature,
        QgsField,
        QgsFields,
        QgsGeometry,
        QgsPointXY,
        QgsRectangle,
        QgsSpatialIndex,
        QgsVectorLayer,
    )
    from qgis.PyQt.QtCore import QVariant
except ImportError:
    QgsFeature = None
    QgsField = None
    QgsFields = None
    QgsGeometry = None
    QgsPointXY = None
    QgsRectangle = None
    QgsSpatialIndex = None
    QgsVectorLayer = None
    QVariant = None

from .nearest import cari_terdekat
from .validator import ambil_nilai_id


def muat_parameter_terkalibrasi() -> Dict[str, Any]:
    """Memuat parameter hasil kalibrasi statistik & bobot ML dari sltr_params.json."""
    default_params: Dict[str, Any] = {
        "maks_jarak_sumber_m": 55.0,
        "maks_jarak_antar_app_m": 45.0,
        "maks_deret_per_rantai": 9,
        "maks_degree_app": 2,
        "p99_bentangan_m": 100.0,
        "model_ml": {
            "algoritma": "Logistic Regression Link-Prediction (L2-Regularized)",
            "weights": [-1.198871, -0.72259, 0.800034, 4.725991],
            "bias": -2.439496,
            "evaluasi": {"accuracy": 0.9677, "f1_score": 0.9677},
        },
    }
    json_path = os.path.join(os.path.dirname(__file__), "sltr_params.json")
    if os.path.exists(json_path):
        try:
            with open(json_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            rek = data.get("rekomendasi", {})
            for k in ("maks_jarak_sumber_m", "maks_jarak_antar_app_m", "maks_deret_per_rantai", "maks_degree_app"):
                if k in rek and rek[k] is not None:
                    default_params[k] = rek[k]
            p99 = data.get("panjang_bentangan_m", {}).get("p99")
            if p99 is not None:
                default_params["p99_bentangan_m"] = float(p99)
            if isinstance(data.get("model_ml"), dict):
                default_params["model_ml"] = data["model_ml"]
        except Exception:
            pass
    return default_params


def hitung_keselarasan_arah(
    pt_prev: Optional[Tuple[float, float]],
    pt_curr: Tuple[float, float],
    pt_next: Tuple[float, float],
) -> float:
    """Menghitung cosinus sudut keselarasan arah vektor dari segmen sebelumnya ke kandidat berikutnya."""
    if pt_prev is None:
        return 1.0
    v1x, v1y = pt_curr[0] - pt_prev[0], pt_curr[1] - pt_prev[1]
    v2x, v2y = pt_next[0] - pt_curr[0], pt_next[1] - pt_curr[1]
    n1 = math.hypot(v1x, v1y)
    n2 = math.hypot(v2x, v2y)
    if n1 < 1e-6 or n2 < 1e-6:
        return 1.0
    return max(-1.0, min(1.0, (v1x * v2x + v1y * v2y) / (n1 * n2)))


def prediksi_probabilitas_ml(
    jarak_m: float,
    jarak_sumber_m: float,
    cos_arah: float,
    skor_atribut: float,
    model_ml: Optional[Dict[str, Any]] = None,
) -> float:
    """Menghitung probabilitas sambungan ML Logistic Regression sigma(w^T x + b)."""
    if model_ml is None:
        model_ml = muat_parameter_terkalibrasi().get("model_ml", {})
    weights = model_ml.get("weights", [-1.198871, -0.72259, 0.800034, 4.725991])
    bias = float(model_ml.get("bias", -2.439496))

    x = [
        min(max(jarak_m, 0.0) / 100.0, 2.5),
        min(max(jarak_m, 0.0) / (max(jarak_sumber_m, 0.0) + 1.0), 3.0),
        max(-1.0, min(1.0, cos_arah)),
        max(0.0, min(1.0, skor_atribut)),
    ]
    z = sum(float(weights[i]) * x[i] for i in range(4)) + bias
    z = max(-30.0, min(30.0, z))
    return 1.0 / (1.0 + math.exp(-z))


def deteksi_kolom_pln(fields: List[str]) -> Dict[str, Optional[str]]:
    """Mendeteksi otomatis pemetaan nama kolom PLN yang bervariasi antar unit/ULP."""
    norm_map: Dict[str, str] = {}
    for f in fields:
        norm = re.sub(r"[^a-z0-9]", "", str(f).lower())
        if norm and norm not in norm_map:
            norm_map[norm] = str(f)

    kandidat = {
        "id_app": [
            "idpelanggan", "idpel", "nopelanggan", "nopel", "idapp", "appid",
            "kwhserialnum", "nometer", "nomormeter", "assetnum", "gid",
            "globalid", "objectid", "fid", "id",
        ],
        "tiang_tr": [
            "tiangtr", "kodetiangtr", "kodetiang", "notiang", "idtiang",
            "tiangsumber", "tiangtrawal", "poleid", "tiang", "kodehantaran",
        ],
        "deret": [
            "deretpelanggan", "deretsr", "deret", "noderet", "urutan",
            "urutsr", "seri", "tarikanke", "sequence",
        ],
        "jurusan": ["jurusan", "kodejurusan", "linejurusan", "line", "fasajaringan"],
        "gardu": ["kodegardu", "namagardu", "idgardu", "gardu", "locationgardu", "location"],
        "kode_tiang": [
            "kodetiangtr", "kodetiang", "notiang", "namatiang", "idtiang",
            "tiangtr", "assetnum", "tujdnumber", "description", "kodehantaran",
        ],
    }

    hasil: Dict[str, Optional[str]] = {}
    for peran, daftar in kandidat.items():
        ketemu = None
        for k in daftar:
            if k in norm_map:
                ketemu = norm_map[k]
                break
        hasil[peran] = ketemu
    return hasil


def _normalisasi_kode_tiang(kode: str) -> str:
    """Menormalisasi kode tiang (misal mengekstrak 'C004' dari 'SUTR_GD SBJ0045_C_C004')."""
    s = str(kode or "").strip().upper()
    if not s:
        return ""
    parts = [p for p in re.split(r"[\s_]+", s) if p]
    if len(parts) > 1 and re.match(r"^[A-Z]?\d{2,5}[A-Z]?$", parts[-1]):
        return parts[-1]
    return s


def _daftar_nama_kolom(feat: Any) -> List[str]:
    """Mengambil daftar nama kolom dari QgsFeature atau dict."""
    if isinstance(feat, dict):
        return [str(k) for k in feat.keys()]
    if hasattr(feat, "fields"):
        try:
            return [f.name() for f in feat.fields()]
        except Exception:
            pass
    return []


class HasilSLTRBerantai:
    """Hasil pembuatan garis SLTR berantai dengan statistik topologi dan skor ML."""

    def __init__(self):
        self.layer_hasil: Optional[Any] = None
        self.fitur_hasil: List[Any] = []
        self.jumlah_segmen: int = 0
        self.jumlah_app_tersambung: int = 0
        self.jumlah_app_tanpa_usulan: int = 0
        self.jumlah_rantai: int = 0
        self.rata_skor_ml: float = 0.0
        self.akurasi_model_ml: float = 0.0
        self.degree_app: Dict[str, Dict[str, int]] = {}
        self.detail_segmen: List[Dict[str, Any]] = []


def _ambil_atribut_str(feat: Any, nama_field: str) -> str:
    """Mengambil nilai atribut string secara aman dari QgsFeature atau dict."""
    if isinstance(feat, dict):
        val = feat.get(nama_field)
        return str(val).strip() if val is not None else ""
    try:
        idx = feat.fields().indexFromName(nama_field)
        if idx >= 0:
            val = feat.attribute(idx)
            if val is not None and str(val).strip().lower() not in ("", "none", "null"):
                return str(val).strip()
    except Exception:
        pass
    return ""


def _ambil_atribut_int(feat: Any, nama_field: str) -> Optional[int]:
    """Mengambil nilai atribut integer secara aman dari QgsFeature atau dict."""
    s = _ambil_atribut_str(feat, nama_field)
    if not s:
        return None
    try:
        return int(float(s))
    except (TypeError, ValueError):
        return None


def _ekstrak_titik(geom: Any) -> Optional[Tuple[float, float]]:
    """Mengekstrak koordinat (x, y) dari geometri titik (single/multipart)."""
    if geom is None or (hasattr(geom, "isNull") and geom.isNull()):
        return None
    if hasattr(geom, "isEmpty") and geom.isEmpty():
        return None
    try:
        if hasattr(geom, "isMultipart") and geom.isMultipart():
            pts = geom.asMultiPoint()
            if pts:
                return (pts[0].x(), pts[0].y())
        pt = geom.asPoint()
        return (pt.x(), pt.y())
    except Exception:
        return None


def _jarak_euclid(p1: Tuple[float, float], p2: Tuple[float, float]) -> float:
    return math.hypot(p1[0] - p2[0], p1[1] - p2[1])


def buat_sltr_berantai(
    daftar_app: List[Any],
    daftar_jaringan_aktif: List[Any],
    daftar_tiang: Optional[List[Any]] = None,
    maks_jarak_sumber_m: Optional[float] = None,
    maks_jarak_antar_app_m: Optional[float] = None,
    maks_deret_per_rantai: Optional[int] = None,
    gunakan_atribut_deret: bool = True,
    field_id_app: Optional[str] = None,
    field_id_jaringan: Optional[str] = None,
    field_id_tiang: Optional[str] = None,
    crs: Optional[Any] = None,
    adaptive_rescue: bool = True,
) -> HasilSLTRBerantai:
    """Membuat garis SLTR usulan berantai (1 input, maks 1 output per APP).

    Strategi 3 tahap:
    1. Deteksi otomatis kolom tabel PLN & sambung berurutan berbasis atribut deret.
    2. Spatial Constrained Chaining dari Tiang/JTR aktif (batas P95 kalibrasi).
    3. Adaptive Rescue Pass (batas P99) agar titik di dalam gang tetap terjangkau.
    """
    params = muat_parameter_terkalibrasi()
    if maks_jarak_sumber_m is None:
        maks_jarak_sumber_m = float(params["maks_jarak_sumber_m"])
    if maks_jarak_antar_app_m is None:
        maks_jarak_antar_app_m = float(params["maks_jarak_antar_app_m"])
    if maks_deret_per_rantai is None:
        maks_deret_per_rantai = int(params["maks_deret_per_rantai"])

    hasil = HasilSLTRBerantai()
    model_ml = params.get("model_ml", {})
    hasil.akurasi_model_ml = float(model_ml.get("evaluasi", {}).get("accuracy", 0.0))
    auth_id = crs.authid() if (crs and hasattr(crs, "authid")) else "EPSG:32750"

    layer_out = None
    if QgsVectorLayer is not None:
        layer_out = QgsVectorLayer(
            f"LineString?crs={auth_id}", "SLTR Berantai Usulan", "memory"
        )
        pr = layer_out.dataProvider()
        fields = QgsFields()
        fields.append(QgsField("ID_SUMBER", QVariant.String if QVariant else 10, len=50))
        fields.append(QgsField("ID_TARGET", QVariant.String if QVariant else 10, len=50))
        fields.append(QgsField("DERET_KE", QVariant.Int if QVariant else 2))
        fields.append(QgsField("JARAK_M", QVariant.Double if QVariant else 6, prec=3))
        fields.append(QgsField("SKOR_ML", QVariant.Double if QVariant else 6, prec=4))
        fields.append(QgsField("METODE", QVariant.String if QVariant else 10, len=20))
        fields.append(QgsField("STATUS", QVariant.String if QVariant else 10, len=15))
        pr.addAttributes(fields)
        layer_out.updateFields()

    hasil.layer_hasil = layer_out
    if not daftar_app or not daftar_jaringan_aktif:
        hasil.jumlah_app_tanpa_usulan = len(daftar_app) if daftar_app else 0
        return hasil

    # Indeks spasial jaringan JTR aktif
    idx_jtr = QgsSpatialIndex() if QgsSpatialIndex else None
    geom_jtr: Dict[int, Any] = {}
    id_jtr: Dict[int, str] = {}
    for i, feat in enumerate(daftar_jaringan_aktif, start=1):
        g = feat.geometry() if hasattr(feat, "geometry") else None
        if g and not g.isNull() and not g.isEmpty():
            geom_jtr[i] = g
            id_jtr[i] = str(ambil_nilai_id(feat, field_id_jaringan) or f"JTR_{i}")
            if idx_jtr:
                f_idx = QgsFeature(feat)
                f_idx.setId(i)
                idx_jtr.addFeature(f_idx)

    if not geom_jtr:
        hasil.jumlah_app_tanpa_usulan = len(daftar_app)
        return hasil

    # Deteksi otomatis kolom skema PLN pada layer Tiang dan APP
    kolom_tiang = deteksi_kolom_pln(_daftar_nama_kolom(daftar_tiang[0])) if daftar_tiang else {}
    kolom_app = deteksi_kolom_pln(_daftar_nama_kolom(daftar_app[0])) if daftar_app else {}
    kol_id_app_efektif = field_id_app or kolom_app.get("id_app")
    kol_tiang_app = kolom_app.get("tiang_tr")
    kol_deret_app = kolom_app.get("deret")
    kol_jurusan_app = kolom_app.get("jurusan")
    kol_gardu_app = kolom_app.get("gardu")

    # Kumpulkan Tiang yang valid & menempel/dekat ke JTR aktif (<= 10m)
    tiang_nodes: List[Dict[str, Any]] = []
    tiang_by_kode: Dict[str, Dict[str, Any]] = {}
    if daftar_tiang:
        kol_kode_tiang = kolom_tiang.get("kode_tiang")
        for i, feat in enumerate(daftar_tiang, start=1):
            g = feat.geometry() if hasattr(feat, "geometry") else None
            pt = _ekstrak_titik(g)
            if pt is None:
                continue
            tid = str(ambil_nilai_id(feat, field_id_tiang, jenis="TIANG") or f"TIANG_{i}")
            kode_raw = _ambil_atribut_str(feat, kol_kode_tiang) if kol_kode_tiang else ""
            if not kode_raw:
                kode_raw = _ambil_atribut_str(feat, "KODE_TIANG_TR") or _ambil_atribut_str(feat, "assetnum") or tid
            kode_norm = _normalisasi_kode_tiang(kode_raw)
            _, _, jarak_jtr = cari_terdekat(g, idx_jtr, geom_jtr, k=4)
            if jarak_jtr <= 10.0:
                info = {"id": tid, "kode": kode_norm or tid, "pt": pt, "geom": g}
                tiang_nodes.append(info)
                if kode_norm:
                    tiang_by_kode[kode_norm] = info
                if kode_raw:
                    tiang_by_kode[kode_raw.strip().upper()] = info

    # Normalisasi data APP dengan pemetaan kolom adaptif
    app_items: List[Dict[str, Any]] = []
    for i, feat in enumerate(daftar_app, start=1):
        if isinstance(feat, dict):
            aid = str(
                (feat.get(kol_id_app_efektif) if kol_id_app_efektif else None)
                or feat.get("id_app")
                or f"APP_{i}"
            )
            g = feat.get("geom")
            tiang_raw = _ambil_atribut_str(feat, kol_tiang_app) if kol_tiang_app else str(feat.get("tiang_tr", "")).strip()
            deret_attr = _ambil_atribut_int(feat, kol_deret_app) if kol_deret_app else feat.get("deret_pelanggan")
            if deret_attr is not None:
                deret_attr = int(deret_attr)
            jurusan_attr = _ambil_atribut_str(feat, kol_jurusan_app) if kol_jurusan_app else str(feat.get("jurusan", "")).strip()
            gardu_attr = _ambil_atribut_str(feat, kol_gardu_app) if kol_gardu_app else str(feat.get("kode_gardu", "")).strip()
        else:
            aid = str(ambil_nilai_id(feat, kol_id_app_efektif, jenis="APP") or f"APP_{i}")
            g = feat.geometry() if hasattr(feat, "geometry") else None
            tiang_raw = _ambil_atribut_str(feat, kol_tiang_app) if kol_tiang_app else _ambil_atribut_str(feat, "TIANG_TR")
            deret_attr = _ambil_atribut_int(feat, kol_deret_app) if kol_deret_app else _ambil_atribut_int(feat, "DERET_PELANGGAN")
            jurusan_attr = _ambil_atribut_str(feat, kol_jurusan_app) if kol_jurusan_app else ""
            gardu_attr = _ambil_atribut_str(feat, kol_gardu_app) if kol_gardu_app else ""

        pt = _ekstrak_titik(g)
        if pt is None:
            continue
        app_items.append({
            "idx": len(app_items) + 1,
            "id_app": aid,
            "pt": pt,
            "geom": g,
            "tiang_tr": _normalisasi_kode_tiang(tiang_raw),
            "deret": deret_attr,
            "jurusan": jurusan_attr.upper(),
            "gardu": gardu_attr.upper(),
        })
        hasil.degree_app[aid] = {"in": 0, "out": 0, "total": 0}

    visited_idx: Set[int] = set()
    fitur_baru: List[Any] = []
    seg_counter = 0
    prev_pt_map: Dict[str, Tuple[float, float]] = {}
    total_skor_ml = 0.0

    def _tambah_segmen(
        id_src: str,
        pt_src: Tuple[float, float],
        target_item: Dict[str, Any],
        deret_ke: int,
        metode: str,
        skor_ml: Optional[float] = None,
    ):
        nonlocal seg_counter, total_skor_ml
        seg_counter += 1
        id_tgt = target_item["id_app"]
        pt_tgt = target_item["pt"]
        jarak = _jarak_euclid(pt_src, pt_tgt)

        if skor_ml is None:
            cos_arah = hitung_keselarasan_arah(prev_pt_map.get(id_src), pt_src, pt_tgt)
            skor_attr = 1.0 if metode == "ATRIBUT_DERET" else 0.5
            d_src_ref = jarak if deret_ke == 1 else max(jarak, 20.0)
            skor_ml = prediksi_probabilitas_ml(jarak, d_src_ref, cos_arah, skor_attr, model_ml)

        prev_pt_map[id_tgt] = pt_src
        total_skor_ml += skor_ml

        geom_line = None
        if QgsGeometry is not None and QgsPointXY is not None:
            geom_line = QgsGeometry.fromPolylineXY([
                QgsPointXY(pt_src[0], pt_src[1]),
                QgsPointXY(pt_tgt[0], pt_tgt[1]),
            ])
        if QgsFeature is not None and geom_line is not None:
            f_out = QgsFeature(seg_counter)
            f_out.setGeometry(geom_line)
            f_out.setAttributes([
                str(id_src),
                str(id_tgt),
                int(deret_ke),
                round(jarak, 3),
                round(skor_ml, 4),
                metode,
                "USULAN",
            ])
            fitur_baru.append(f_out)

        # Catat degree target (selalu tepat 1 input dari sini)
        hasil.degree_app[id_tgt]["in"] += 1
        hasil.degree_app[id_tgt]["total"] += 1
        # Jika sumber adalah APP, catat out-degree sumber
        if id_src in hasil.degree_app:
            hasil.degree_app[id_src]["out"] += 1
            hasil.degree_app[id_src]["total"] += 1

        hasil.detail_segmen.append({
            "id_sumber": id_src,
            "id_target": id_tgt,
            "deret_ke": deret_ke,
            "jarak_m": round(jarak, 3),
            "skor_ml": round(skor_ml, 4),
            "metode": metode,
        })

    def _sumber_terdekat(pt_xy: Tuple[float, float], geom_pt: Any) -> Tuple[str, Tuple[float, float], float]:
        """Mencari sumber terdekat (Tiang aktif jika ada, atau titik terdekat pada JTR aktif)."""
        best_id = ""
        best_pt = pt_xy
        best_dist = float("inf")

        if tiang_nodes:
            for t in tiang_nodes:
                d = _jarak_euclid(pt_xy, t["pt"])
                if d < best_dist:
                    best_dist = d
                    best_id = t["id"]
                    best_pt = t["pt"]

        fid_j, pt_j, dist_j = cari_terdekat(geom_pt, idx_jtr, geom_jtr, k=8)
        if fid_j is not None and pt_j is not None:
            j_xy = (pt_j.x(), pt_j.y())
            # Jika tidak ada tiang atau JTR jauh lebih dekat daripada tiang (>15m selisih)
            if not tiang_nodes or dist_j + 15.0 < best_dist:
                best_dist = dist_j
                best_id = id_jtr.get(fid_j, f"JTR_{fid_j}")
                best_pt = j_xy

        return best_id, best_pt, best_dist

    chain_tails: List[Tuple[Dict[str, Any], int]] = []
    full_tails: List[Tuple[Dict[str, Any], int]] = []

    # Tahap 1: Rantai berbasis atribut TIANG & DERET (toleran terhadap nomor urut bolong)
    if gunakan_atribut_deret:
        kelompok_atribut: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
        for item in app_items:
            if item["tiang_tr"] and item["deret"] is not None:
                kunci_grp = (item["gardu"], item["jurusan"], item["tiang_tr"])
                kelompok_atribut[kunci_grp].append(item)

        for (_, _, tiang_kode), grp in kelompok_atribut.items():
            grp.sort(key=lambda x: (x["deret"], x["idx"]))
            t_info = tiang_by_kode.get(tiang_kode)

            while True:
                kandidat_awal = [it for it in grp if it["idx"] not in visited_idx]
                if not kandidat_awal:
                    break
                seed = kandidat_awal[0]
                if t_info is not None:
                    src_id, src_pt = t_info["id"], t_info["pt"]
                    d_s = _jarak_euclid(src_pt, seed["pt"])
                else:
                    src_id, src_pt, d_s = _sumber_terdekat(seed["pt"], seed["geom"])

                if d_s > maks_jarak_sumber_m * 1.5:
                    break

                _tambah_segmen(src_id, src_pt, seed, 1, "ATRIBUT_DERET")
                visited_idx.add(seed["idx"])
                hasil.jumlah_rantai += 1

                curr = seed
                deret_ke = 2

                while deret_ke <= maks_deret_per_rantai:
                    kand_next = [
                        it for it in grp
                        if it["idx"] not in visited_idx and it["deret"] >= curr["deret"]
                    ]
                    if not kand_next:
                        break
                    best_next = min(
                        kand_next,
                        key=lambda it: (it["deret"] - curr["deret"], _jarak_euclid(curr["pt"], it["pt"])),
                    )
                    jarak_step = _jarak_euclid(curr["pt"], best_next["pt"])
                    if jarak_step > maks_jarak_antar_app_m * 1.5:
                        break
                    _tambah_segmen(curr["id_app"], curr["pt"], best_next, deret_ke, "ATRIBUT_DERET")
                    visited_idx.add(best_next["idx"])
                    curr = best_next
                    deret_ke += 1

                if deret_ke <= maks_deret_per_rantai:
                    chain_tails.append((curr, deret_ke - 1))
                else:
                    full_tails.append((curr, deret_ke - 1))

    # Tahap 2: Spatial Constrained Chaining untuk APP tersisa
    sisa_items = [it for it in app_items if it["idx"] not in visited_idx]
    if sisa_items:
        idx_sisa = QgsSpatialIndex() if QgsSpatialIndex else None
        map_sisa: Dict[int, Dict[str, Any]] = {}
        anchor_cache: Dict[int, Tuple[str, Tuple[float, float], float]] = {}

        for it in sisa_items:
            map_sisa[it["idx"]] = it
            anchor_cache[it["idx"]] = _sumber_terdekat(it["pt"], it["geom"])
            if idx_sisa is not None and QgsFeature is not None:
                f_s = QgsFeature(it["idx"])
                f_s.setGeometry(it["geom"])
                idx_sisa.addFeature(f_s)

        def _kandidat_tetangga(pt_curr: Tuple[float, float], radius_m: float):
            if idx_sisa is not None and QgsRectangle is not None:
                cx, cy = pt_curr
                return idx_sisa.intersects(QgsRectangle(cx - radius_m, cy - radius_m, cx + radius_m, cy + radius_m))
            return list(map_sisa.keys())

        def _nilai_kandidat_ml(curr_item: Dict[str, Any], kand_item: Dict[str, Any], d_hop: float) -> Tuple[float, float]:
            pt_prev = prev_pt_map.get(curr_item["id_app"])
            cos_arah = hitung_keselarasan_arah(pt_prev, curr_item["pt"], kand_item["pt"])
            _, _, d_kand_src = anchor_cache[kand_item["idx"]]
            prob_ml = prediksi_probabilitas_ml(d_hop, d_kand_src, cos_arah, 0.5, model_ml)
            skor_gabung = prob_ml - 0.008 * d_hop
            return skor_gabung, prob_ml

        def _perpanjang_ekor(tails_list: List[Tuple[Dict[str, Any], int]], radius_m: float, maks_len: int):
            progress = True
            while progress:
                progress = False
                new_tails = []
                for tail_item, tail_len in tails_list:
                    curr = tail_item
                    curr_len = tail_len
                    while curr_len < maks_len and hasil.degree_app[curr["id_app"]]["out"] == 0:
                        best_next = None
                        best_prob = 0.0
                        best_score = -float("inf")
                        for kid in _kandidat_tetangga(curr["pt"], radius_m):
                            if kid in visited_idx:
                                continue
                            kand = map_sisa[kid]
                            d_hop = _jarak_euclid(curr["pt"], kand["pt"])
                            if d_hop <= radius_m:
                                skor_g, prob_ml = _nilai_kandidat_ml(curr, kand, d_hop)
                                if skor_g > best_score:
                                    best_score = skor_g
                                    best_prob = prob_ml
                                    best_next = kand

                        if best_next is None:
                            break
                        _tambah_segmen(curr["id_app"], curr["pt"], best_next, curr_len + 1, "SPASIAL_RANTAI", skor_ml=best_prob)
                        visited_idx.add(best_next["idx"])
                        curr = best_next
                        curr_len += 1
                        progress = True
                    if curr_len < maks_len:
                        new_tails.append((curr, curr_len))
                    else:
                        full_tails.append((curr, curr_len))
                tails_list = new_tails
            return tails_list

        kandidat_urut = sorted(
            sisa_items,
            key=lambda x: (anchor_cache[x["idx"]][2], x["idx"]),
        )

        for seed in kandidat_urut:
            if seed["idx"] in visited_idx:
                continue
            src_id, src_pt, dist_src = anchor_cache[seed["idx"]]
            if dist_src > maks_jarak_sumber_m:
                continue

            prob_awal = prediksi_probabilitas_ml(dist_src, dist_src, 1.0, 0.5, model_ml)
            _tambah_segmen(src_id, src_pt, seed, 1, "SPASIAL_RANTAI", skor_ml=prob_awal)
            visited_idx.add(seed["idx"])
            hasil.jumlah_rantai += 1

            curr = seed
            deret_ke = 2

            while deret_ke <= maks_deret_per_rantai:
                best_next = None
                best_prob = 0.0
                best_score = -float("inf")
                for kid in _kandidat_tetangga(curr["pt"], maks_jarak_antar_app_m):
                    if kid in visited_idx:
                        continue
                    kand = map_sisa[kid]
                    d_hop = _jarak_euclid(curr["pt"], kand["pt"])
                    if d_hop <= maks_jarak_antar_app_m:
                        _, _, d_kand_src = anchor_cache[kid]
                        if d_hop <= d_kand_src * 1.15 + 5.0:
                            skor_g, prob_ml = _nilai_kandidat_ml(curr, kand, d_hop)
                            if skor_g > best_score:
                                best_score = skor_g
                                best_prob = prob_ml
                                best_next = kand

                if best_next is None:
                    break
                _tambah_segmen(curr["id_app"], curr["pt"], best_next, deret_ke, "SPASIAL_RANTAI", skor_ml=best_prob)
                visited_idx.add(best_next["idx"])
                curr = best_next
                deret_ke += 1

            if deret_ke <= maks_deret_per_rantai:
                chain_tails.append((curr, deret_ke - 1))
            else:
                full_tails.append((curr, deret_ke - 1))

        # Tahap 2b: Penyelamatan APP di dalam gang pada ekor rantai terbuka
        chain_tails = _perpanjang_ekor(chain_tails, maks_jarak_antar_app_m, maks_deret_per_rantai)

        # Tahap 3: Adaptive Rescue Pass (P99 kalibrasi GDB) untuk menjangkau titik ekstrem
        if adaptive_rescue and len(visited_idx) < len(app_items):
            p99_val = float(params.get("p99_bentangan_m", 100.0))
            rescue_dist = max(maks_jarak_sumber_m, maks_jarak_antar_app_m, p99_val, 100.0)
            rescue_deret = max(maks_deret_per_rantai, 15)

            ekor_terbuka = [
                (it, ln) for (it, ln) in (chain_tails + full_tails)
                if hasil.degree_app[it["id_app"]]["out"] == 0 and ln < rescue_deret
            ]
            ekor_terbuka = _perpanjang_ekor(ekor_terbuka, rescue_dist, rescue_deret)

            for seed in kandidat_urut:
                if seed["idx"] in visited_idx:
                    continue
                src_id, src_pt, dist_src = anchor_cache[seed["idx"]]
                if dist_src > rescue_dist:
                    continue
                prob_rescue = prediksi_probabilitas_ml(dist_src, dist_src, 1.0, 0.5, model_ml)
                _tambah_segmen(src_id, src_pt, seed, 1, "SPASIAL_RANTAI", skor_ml=prob_rescue)
                visited_idx.add(seed["idx"])
                hasil.jumlah_rantai += 1
                ekor_baru = _perpanjang_ekor([(seed, 1)], rescue_dist, rescue_deret)
                ekor_terbuka.extend(ekor_baru)

    if layer_out is not None and fitur_baru:
        layer_out.dataProvider().addFeatures(fitur_baru)
        layer_out.updateExtents()

    hasil.fitur_hasil = fitur_baru
    hasil.jumlah_segmen = len(fitur_baru)
    hasil.jumlah_app_tersambung = len(visited_idx)
    hasil.jumlah_app_tanpa_usulan = len(app_items) - len(visited_idx)
    hasil.rata_skor_ml = round(total_skor_ml / len(fitur_baru), 4) if fitur_baru else 0.0
    return hasil
