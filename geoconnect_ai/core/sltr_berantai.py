"""Modul pembuatan jalur SLTR berantai (daisy-chain) dengan batasan topologi.

Menghasilkan usulan garis SLTR dari JTR/Tiang ke titik APP secara berantai
dengan aturan ketat: setiap titik APP maksimal terhubung ke 2 garis
(1 garis input dari sumber/APP sebelumnya, dan maksimal 1 garis output ke APP berikutnya).
"""

import heapq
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
from .validator import (
    ambil_nilai_id,
    bangun_skema_gabungan,
    buat_field_qgis,
    susun_atribut_dengan_asal,
    tambah_fitur_memori_aman,
)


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
    skala_jarak_m: float = 100.0,
) -> float:
    """Menghitung probabilitas sambungan ML Logistic Regression sigma(w^T x + b)."""
    if model_ml is None:
        model_ml = muat_parameter_terkalibrasi().get("model_ml", {})
    weights = model_ml.get("weights", [-1.198871, -0.72259, 0.800034, 4.725991])
    bias = float(model_ml.get("bias", -2.439496))
    skala_efektif = float(model_ml.get("skala_jarak_m", skala_jarak_m) or 100.0)
    skala_efektif = max(skala_efektif, 25.0)

    x = [
        min(max(jarak_m, 0.0) / skala_efektif, 2.5),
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
            "kwhserialnum", "nometer", "nomormeter", "assetnum", "tujdnumber",
            "ssotnumber", "nia", "externalrefid", "gid", "location",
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
        "gardu": [
            "kodegardu", "namagardu", "idgardu", "gardu", "locationgardu",
            "tujdnumbergardu", "ssotnumbergardu", "parentlocation", "location",
        ],
        "kode_tiang": [
            "kodetiangtr", "kodetiang", "notiang", "namatiang", "idtiang",
            "tiangtr", "tujdnumber", "assetnum", "ssotnumber", "description", "kodehantaran",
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
    """Menormalisasi kode tiang lintas wilayah (mis. 'C004', 'C012L001', 'T0109R01L15')."""
    s = str(kode or "").strip().upper()
    if not s:
        return ""
    parts = [p for p in re.split(r"[\s_]+", s) if p]
    if len(parts) > 1 and re.match(r"^[A-Z]{1,2}\d{2,5}(?:[LR]\d{1,4})*[A-Z]?$", parts[-1]):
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
        self.auto_tuned: bool = False
        self.info_tuning: Dict[str, Any] = {}
        self.degree_app: Dict[str, Dict[str, int]] = {}
        self.detail_segmen: List[Dict[str, Any]] = []


def _persentil_daftar(vals: List[float], p: float) -> float:
    """Menghitung persentil ke-p dari daftar nilai float."""
    if not vals:
        return 0.0
    s = sorted(vals)
    k = (len(s) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return float(s[int(k)])
    return float(s[f] * (c - k) + s[c] * (k - f))


def auto_tune_ml_runtime(
    app_items: List[Dict[str, Any]],
    ex_items: List[Dict[str, Any]],
    daftar_sltr_asli: Optional[List[Any]],
    anchor_cache: Dict[int, Tuple[str, Tuple[float, float], float]],
    base_params: Dict[str, Any],
) -> Dict[str, Any]:
    """Melakukan auto-tuning ML & parameter jarak secara on-the-fly pada dataset baru."""
    base_model = dict(base_params.get("model_ml") or {})
    w_prior = [float(x) for x in base_model.get("weights", [-1.198871, -0.72259, 0.800034, 4.725991])]
    b_prior = float(base_model.get("bias", -2.439496))
    weights = list(w_prior)
    bias = b_prior

    base_sumber = float(base_params.get("maks_jarak_sumber_m", 55.0))
    base_antar = float(base_params.get("maks_jarak_antar_app_m", 45.0))
    base_p99 = float(base_params.get("p99_bentangan_m", 100.0))

    # 1. Kumpulkan statistik kepadatan spasial & panjang SLTR eksisting pada data saat ini
    len_asli: List[float] = []
    for f_s in (daftar_sltr_asli or ()):
        g_s = f_s.geometry() if hasattr(f_s, "geometry") else None
        for pl in ekstrak_daftar_polyline(g_s):
            panjang = sum(
                _jarak_euclid((pl[k].x(), pl[k].y()), (pl[k + 1].x(), pl[k + 1].y()))
                for k in range(len(pl) - 1)
            )
            if 0.8 <= panjang <= 300.0:
                len_asli.append(panjang)

    semua_pt = [it["pt"] for it in app_items] + [it["pt"] for it in ex_items]
    d_nn: List[float] = []
    if len(semua_pt) >= 2:
        pts_sample = semua_pt if len(semua_pt) <= 3000 else semua_pt[:: max(1, len(semua_pt) // 3000)]
        grid_pt: Dict[Tuple[int, int], List[int]] = defaultdict(list)
        for idx_p, pt in enumerate(pts_sample):
            grid_pt[(int(pt[0] // 25.0), int(pt[1] // 25.0))].append(idx_p)
        for idx_p, pt in enumerate(pts_sample):
            gx, gy = int(pt[0] // 25.0), int(pt[1] // 25.0)
            best_d = float("inf")
            for r in (1, 3):
                for dx in range(-r, r + 1):
                    for dy in range(-r, r + 1):
                        for cand in grid_pt.get((gx + dx, gy + dy), ()):
                            if cand != idx_p:
                                d = _jarak_euclid(pt, pts_sample[cand])
                                if d < best_d:
                                    best_d = d
                if math.isfinite(best_d):
                    break
            if not math.isfinite(best_d):
                for cand, pt_c in enumerate(pts_sample):
                    if cand != idx_p:
                        d = _jarak_euclid(pt, pt_c)
                        if d < best_d:
                            best_d = d
            if math.isfinite(best_d) and 0.1 <= best_d <= 300.0:
                d_nn.append(best_d)

    d_src = [
        anchor_cache[it["idx"]][2]
        for it in app_items
        if it["idx"] in anchor_cache and math.isfinite(anchor_cache[it["idx"]][2]) and anchor_cache[it["idx"]][2] <= 300.0
    ]

    p95_lokal = _persentil_daftar(len_asli, 95.0) if len_asli else _persentil_daftar(d_nn, 95.0)
    p99_lokal = _persentil_daftar(len_asli, 99.0) if len_asli else _persentil_daftar(d_nn, 99.0)
    p95_src = _persentil_daftar(d_src, 95.0) if len(d_src) >= 5 else 0.0

    tuned_sumber = max(base_sumber, min(p95_src * 1.15, 200.0)) if p95_src > 0 else base_sumber
    tuned_antar = max(base_antar, min(p95_lokal * 1.15, 180.0)) if p95_lokal > 0 else base_antar
    tuned_p99 = max(base_p99, min(p99_lokal * 1.15, 250.0)) if p99_lokal > 0 else base_p99

    # 2. Online Warm-Start L2 Fine-Tuning bobot Logistic Regression jika ada >= 10 sampel SLTR eksisting
    mode_tuning = "BASELINE_TERKALIBRASI"
    if len(len_asli) >= 10 and (app_items or ex_items):
        sampel_x: List[Tuple[List[float], float]] = []
        step_s = max(1, len(len_asli) // 300)
        for L in len_asli[::step_s][:300]:
            x_pos = [min(L / 100.0, 2.5), min(L / (L + 1.0), 3.0), 0.9, 0.85]
            L_neg = min(max(L * 2.4, p95_lokal * 1.8, 35.0), 240.0)
            x_neg = [min(L_neg / 100.0, 2.5), min(L_neg / (max(L, 1.0) + 1.0), 3.0), -0.4, 0.0]
            sampel_x.append((x_pos, 1.0))
            sampel_x.append((x_neg, 0.0))

        lr = 0.08
        lam_prior = 0.6
        n_sam = float(len(sampel_x))
        for _ in range(15):
            grad_w = [0.0, 0.0, 0.0, 0.0]
            grad_b = 0.0
            for x_v, y in sampel_x:
                z = max(-30.0, min(30.0, sum(weights[j] * x_v[j] for j in range(4)) + bias))
                pred = 1.0 / (1.0 + math.exp(-z))
                err = pred - y
                for j in range(4):
                    grad_w[j] += err * x_v[j]
                grad_b += err
            for j in range(4):
                weights[j] -= lr * ((grad_w[j] / n_sam) + lam_prior * (weights[j] - w_prior[j]))
            bias -= lr * ((grad_b / n_sam) + lam_prior * (bias - b_prior))
            weights[0] = min(-0.2, weights[0])
            weights[2] = max(0.1, weights[2])
            weights[3] = max(0.5, weights[3])
        mode_tuning = "ONLINE_FINE_TUNE_SLTR_EKSISTING"
    elif len(semua_pt) >= 5:
        mode_tuning = "AUTO_KALIBRASI_KEPADATAN_SPASIAL"

    tuned_model = dict(base_model)
    tuned_model["weights"] = [round(w, 6) for w in weights]
    tuned_model["bias"] = round(bias, 6)
    if len(len_asli) < 10 and max(p95_lokal, p95_src) > 0:
        tuned_model["skala_jarak_m"] = round(max(100.0, min(max(p95_lokal, p95_src) * 1.25, 220.0)), 2)
    else:
        tuned_model["skala_jarak_m"] = 100.0

    return {
        "maks_jarak_sumber_m": round(tuned_sumber, 2),
        "maks_jarak_antar_app_m": round(tuned_antar, 2),
        "p99_bentangan_m": round(tuned_p99, 2),
        "model_ml": tuned_model,
        "info_tuning": {
            "mode": mode_tuning,
            "sampel_sltr": len(len_asli),
            "sampel_app": len(semua_pt),
            "p95_lokal_m": round(p95_lokal, 2),
            "maks_sumber_m": round(tuned_sumber, 2),
            "maks_antar_app_m": round(tuned_antar, 2),
        },
    }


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


def ekstrak_daftar_polyline(geom: Any) -> List[List[Any]]:
    """Mengekstrak daftar bagian polyline tunggal 2D dari geometri LineString atau MultiLineString."""
    if geom is None or (hasattr(geom, "isNull") and geom.isNull()) or (hasattr(geom, "isEmpty") and geom.isEmpty()):
        return []

    parts: List[List[Any]] = []
    try:
        if hasattr(geom, "isMultipart") and geom.isMultipart():
            multi = geom.asMultiPolyline() if hasattr(geom, "asMultiPolyline") else []
            for seg in multi or ():
                if seg and len(seg) >= 2:
                    parts.append([
                        QgsPointXY(p.x(), p.y()) if QgsPointXY is not None else p
                        for p in seg
                    ])
        elif hasattr(geom, "asPolyline"):
            pl = geom.asPolyline()
            if pl and len(pl) >= 2:
                parts.append([
                    QgsPointXY(p.x(), p.y()) if QgsPointXY is not None else p
                    for p in pl
                ])
    except Exception:
        parts = []

    if not parts and hasattr(geom, "asMultiPolyline"):
        try:
            for seg in geom.asMultiPolyline() or ():
                if seg and len(seg) >= 2:
                    parts.append([
                        QgsPointXY(p.x(), p.y()) if QgsPointXY is not None else p
                        for p in seg
                    ])
        except Exception:
            parts = []
    return parts


def _segmen_berpotongan(
    a: Tuple[float, float],
    b: Tuple[float, float],
    c: Tuple[float, float],
    d: Tuple[float, float],
) -> bool:
    """Mengembalikan True bila dua segmen terbuka (a, b) dan (c, d) saling bersilangan."""
    if max(a[0], b[0]) <= min(c[0], d[0]) + 1e-9 or max(c[0], d[0]) <= min(a[0], b[0]) + 1e-9:
        return False
    if max(a[1], b[1]) <= min(c[1], d[1]) + 1e-9 or max(c[1], d[1]) <= min(a[1], b[1]) + 1e-9:
        return False

    def _ccw(p1: Tuple[float, float], p2: Tuple[float, float], p3: Tuple[float, float]) -> float:
        return (p2[0] - p1[0]) * (p3[1] - p1[1]) - (p2[1] - p1[1]) * (p3[0] - p1[0])

    o1 = _ccw(a, b, c)
    o2 = _ccw(a, b, d)
    o3 = _ccw(c, d, a)
    o4 = _ccw(c, d, b)
    eps = 1e-9
    return ((o1 > eps and o2 < -eps) or (o1 < -eps and o2 > eps)) and (
        (o3 > eps and o4 < -eps) or (o3 < -eps and o4 > eps)
    )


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
    daftar_app_eksisting: Optional[List[Any]] = None,
    daftar_sltr_asli: Optional[List[Any]] = None,
    izinkan_bercabang: bool = False,
) -> HasilSLTRBerantai:
    """Membuat garis SLTR berantai (daisy-chain atau pohon bercabang berurutan pola Master).

    Jika `izinkan_bercabang=True`, menggunakan AI/ML Link-Prediction Tree yang memperbolehkan
    percabangan berurutan pada APP (mengikuti pola jaringan PLN di Master `.gdb`) dan
    menuntaskan sambungan ke 100% APP. Jika False, menjaga aturan ketat maks 1 output per APP.
    """
    sumber_default = maks_jarak_sumber_m is None
    antar_default = maks_jarak_antar_app_m is None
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
    peta_salin_sltr: List[Tuple[int, int]] = []
    peta_nama_sltr: Dict[str, int] = {}
    jumlah_kolom_out = 7
    if QgsVectorLayer is not None:
        layer_out = QgsVectorLayer(
            f"LineString?crs={auth_id}", "SLTR Final", "memory"
        )
        pr = layer_out.dataProvider()
        fields_dasar = [
            buat_field_qgis("ID_SUMBER", "string"),
            buat_field_qgis("ID_TARGET", "string"),
            buat_field_qgis("DERET_KE", "int"),
            buat_field_qgis("JARAK_M", "double", prec=3),
            buat_field_qgis("SKOR_ML", "double", prec=4),
            buat_field_qgis("METODE", "string"),
            buat_field_qgis("STATUS", "string"),
        ]
        fields_out, peta_salin_sltr, peta_nama_sltr = bangun_skema_gabungan(
            fields_dasar, daftar_sltr_asli
        )
        pr.addAttributes(fields_out.toList() if hasattr(fields_out, "toList") else fields_out)
        layer_out.updateFields()
        jumlah_kolom_out = layer_out.fields().count()

    hasil.layer_hasil = layer_out
    if (not daftar_app and not daftar_app_eksisting) or not daftar_jaringan_aktif:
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
            id_jtr[i] = str(ambil_nilai_id(feat, field_id_jaringan, jenis="JTR") or f"JTR_{i}")
            if idx_jtr:
                f_idx = QgsFeature(feat)
                f_idx.setId(i)
                idx_jtr.addFeature(f_idx)

    if not geom_jtr:
        hasil.jumlah_app_tanpa_usulan = len(daftar_app) if daftar_app else 0
        return hasil

    # Deteksi otomatis kolom skema PLN pada layer Tiang dan APP
    kolom_tiang = deteksi_kolom_pln(_daftar_nama_kolom(daftar_tiang[0])) if daftar_tiang else {}
    contoh_app = daftar_app[0] if daftar_app else daftar_app_eksisting[0]
    kolom_app = deteksi_kolom_pln(_daftar_nama_kolom(contoh_app)) if contoh_app else {}
    kol_id_app_efektif = field_id_app or kolom_app.get("id_app")
    kol_tiang_app = kolom_app.get("tiang_tr")
    kol_deret_app = kolom_app.get("deret")
    kol_jurusan_app = kolom_app.get("jurusan")
    kol_gardu_app = kolom_app.get("gardu")

    # Kumpulkan Tiang yang valid & menempel/dekat ke JTR aktif (<= 10m) dengan QgsSpatialIndex O(log N)
    tiang_nodes: List[Dict[str, Any]] = []
    tiang_by_kode: Dict[str, Dict[str, Any]] = {}
    idx_tiang = QgsSpatialIndex() if QgsSpatialIndex else None
    tiang_by_idx: Dict[int, Dict[str, Any]] = {}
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
                t_fid = len(tiang_nodes) + 1
                info = {"id": tid, "kode": kode_norm or tid, "pt": pt, "geom": g}
                tiang_nodes.append(info)
                tiang_by_idx[t_fid] = info
                if idx_tiang is not None and QgsFeature is not None and QgsGeometry is not None and QgsPointXY is not None:
                    ft_idx = QgsFeature(t_fid)
                    ft_idx.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(pt[0], pt[1])))
                    idx_tiang.addFeature(ft_idx)
                if kode_norm:
                    tiang_by_kode[kode_norm] = info
                if kode_raw:
                    tiang_by_kode[kode_raw.strip().upper()] = info

    def _ekstrak_info_app(feat: Any, seq_no: int, default_prefix: str = "APP") -> Optional[Dict[str, Any]]:
        if isinstance(feat, dict):
            aid = str(
                (feat.get(kol_id_app_efektif) if kol_id_app_efektif else None)
                or feat.get("id_app")
                or f"{default_prefix}_{seq_no}"
            )
            g = feat.get("geom")
            tiang_raw = _ambil_atribut_str(feat, kol_tiang_app) if kol_tiang_app else str(feat.get("tiang_tr", "")).strip()
            deret_attr = _ambil_atribut_int(feat, kol_deret_app) if kol_deret_app else feat.get("deret_pelanggan")
            if deret_attr is not None:
                deret_attr = int(deret_attr)
            jurusan_attr = _ambil_atribut_str(feat, kol_jurusan_app) if kol_jurusan_app else str(feat.get("jurusan", "")).strip()
            gardu_attr = _ambil_atribut_str(feat, kol_gardu_app) if kol_gardu_app else str(feat.get("kode_gardu", "")).strip()
        else:
            aid = str(ambil_nilai_id(feat, kol_id_app_efektif, jenis="APP") or f"{default_prefix}_{seq_no}")
            g = feat.geometry() if hasattr(feat, "geometry") else None
            tiang_raw = _ambil_atribut_str(feat, kol_tiang_app) if kol_tiang_app else _ambil_atribut_str(feat, "TIANG_TR")
            deret_attr = _ambil_atribut_int(feat, kol_deret_app) if kol_deret_app else _ambil_atribut_int(feat, "DERET_PELANGGAN")
            jurusan_attr = _ambil_atribut_str(feat, kol_jurusan_app) if kol_jurusan_app else ""
            gardu_attr = _ambil_atribut_str(feat, kol_gardu_app) if kol_gardu_app else ""

        pt = _ekstrak_titik(g)
        if pt is None:
            return None
        return {
            "id_app": aid,
            "pt": pt,
            "geom": g,
            "tiang_tr": _normalisasi_kode_tiang(tiang_raw),
            "deret": deret_attr,
            "jurusan": jurusan_attr.upper(),
            "gardu": re.sub(r"^GD\s+", "", gardu_attr.upper()).strip(),
        }

    # Normalisasi data APP dengan pemetaan kolom adaptif
    app_items: List[Dict[str, Any]] = []
    for i, feat in enumerate(daftar_app or (), start=1):
        info_a = _ekstrak_info_app(feat, i, "APP")
        if info_a is None:
            continue
        info_a["idx"] = len(app_items) + 1
        app_items.append(info_a)
        hasil.degree_app[info_a["id_app"]] = {"in": 0, "out": 0, "total": 0}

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
            f_out = QgsFeature(layer_out.fields()) if layer_out is not None else QgsFeature(seg_counter)
            f_out.setGeometry(geom_line)
            override_u = {
                "idpelanggan": str(id_tgt),
                "kode_gardu": target_item.get("gardu") or "",
                "kode_tiang_tr": target_item.get("tiang_tr") or "",
                "deret_sr": int(deret_ke),
                "deret": str(deret_ke),
                "kodejurusan": target_item.get("jurusan") or "",
                "description": f"STLTR {id_src} {id_tgt}".strip(),
                "feature": "STLTR",
                "panjang_hantaran": round(jarak / 1000.0, 4),
                "status_asli": "USULAN",
                "validasi": "USULAN_AI",
            }
            f_out.setAttributes(susun_atribut_dengan_asal(
                jumlah_kolom_out,
                [
                    str(id_src),
                    str(id_tgt),
                    int(deret_ke),
                    round(jarak, 3),
                    round(skor_ml, 4),
                    metode,
                    "USULAN",
                ],
                peta_nama_lower=peta_nama_sltr,
                override_asal=override_u,
            ))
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
            if idx_tiang is not None and QgsPointXY is not None:
                cand_tids = idx_tiang.nearestNeighbor(QgsPointXY(pt_xy[0], pt_xy[1]), 4)
                for tid_k in cand_tids:
                    t = tiang_by_idx.get(tid_k)
                    if t is None:
                        continue
                    d = _jarak_euclid(pt_xy, t["pt"])
                    if d < best_dist:
                        best_dist = d
                        best_id = t["id"]
                        best_pt = t["pt"]
            else:
                for t in tiang_nodes:
                    d = _jarak_euclid(pt_xy, t["pt"])
                    if d < best_dist:
                        best_dist = d
                        best_id = t["id"]
                        best_pt = t["pt"]

        fid_j, pt_j, dist_j = cari_terdekat(geom_pt, idx_jtr, geom_jtr, k=8)
        if fid_j is not None and pt_j is not None:
            j_xy = (pt_j.x(), pt_j.y())
            # Pilih sumber murni terdekat (prioritaskan Tiang hanya jika selisih <= 2.0 m)
            if not tiang_nodes or dist_j < best_dist - 2.0:
                best_dist = dist_j
                best_id = id_jtr.get(fid_j, f"JTR_{fid_j}")
                best_pt = j_xy

        return best_id, best_pt, best_dist

    # Hitung derajat awal pada APP eksisting (ADA) dari garis SLTR asli agar titik berderajat 1
    # dapat meneruskan tepat 1 garis output ke APP Merah terdekat.
    ekor_eksisting: List[Tuple[Dict[str, Any], int]] = []
    ex_items: List[Dict[str, Any]] = []
    if daftar_app_eksisting:
        ex_grid: Dict[Tuple[int, int], List[int]] = defaultdict(list)
        for i_ex, feat_ex in enumerate(daftar_app_eksisting, start=1):
            info_ex = _ekstrak_info_app(feat_ex, i_ex, "APP_EX")
            if info_ex is None:
                continue
            ex_idx = len(ex_items)
            info_ex["idx"] = -(ex_idx + 1)
            info_ex["deg"] = 0
            info_ex["other_pt"] = None
            info_ex["neighbors"] = set()
            ex_items.append(info_ex)
            pt_ex = info_ex["pt"]
            ex_grid[(int(pt_ex[0] // 5.0), int(pt_ex[1] // 5.0))].append(ex_idx)

        idx_sltr_valid = QgsSpatialIndex() if QgsSpatialIndex else None
        geom_sltr_valid: Dict[int, Any] = {}
        if daftar_sltr_asli and ex_items:
            def _cari_ex_terdekat(pt_end: Tuple[float, float], tol: float = 1.5) -> Optional[int]:
                gx, gy = int(pt_end[0] // 5.0), int(pt_end[1] // 5.0)
                best_ei = None
                best_d = tol
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        for ei in ex_grid.get((gx + dx, gy + dy), ()):
                            d = _jarak_euclid(pt_end, ex_items[ei]["pt"])
                            if d <= best_d:
                                best_d = d
                                best_ei = ei
                return best_ei

            for f_sltr in daftar_sltr_asli:
                g_s = f_sltr.geometry() if hasattr(f_sltr, "geometry") else None
                for pl in ekstrak_daftar_polyline(g_s):
                    p0 = (pl[0].x(), pl[0].y())
                    p1 = (pl[-1].x(), pl[-1].y())
                    panjang_pl = sum(
                        _jarak_euclid((pl[k].x(), pl[k].y()), (pl[k + 1].x(), pl[k + 1].y()))
                        for k in range(len(pl) - 1)
                    )
                    if panjang_pl < 0.8 or _jarak_euclid(p0, p1) < 0.8:
                        continue
                    ei0 = _cari_ex_terdekat(p0)
                    ei1 = _cari_ex_terdekat(p1)
                    if ei0 is not None and ei0 == ei1:
                        continue
                    if ei0 is not None:
                        nbr0 = (round(p1[0] * 2), round(p1[1] * 2))
                        if nbr0 not in ex_items[ei0]["neighbors"]:
                            ex_items[ei0]["neighbors"].add(nbr0)
                            ex_items[ei0]["deg"] += 1
                            ex_items[ei0]["other_pt"] = p1
                    if ei1 is not None and ei1 != ei0:
                        nbr1 = (round(p0[0] * 2), round(p0[1] * 2))
                        if nbr1 not in ex_items[ei1]["neighbors"]:
                            ex_items[ei1]["neighbors"].add(nbr1)
                            ex_items[ei1]["deg"] += 1
                            ex_items[ei1]["other_pt"] = p0
                    if QgsGeometry is not None and QgsFeature is not None:
                        g_pl = QgsGeometry.fromPolylineXY(pl)
                        sid_v = len(geom_sltr_valid) + 1
                        geom_sltr_valid[sid_v] = g_pl
                        if idx_sltr_valid is not None:
                            f_sv = QgsFeature(sid_v)
                            f_sv.setGeometry(g_pl)
                            idx_sltr_valid.addFeature(f_sv)

        for ex in ex_items:
            eid = ex["id_app"]
            if ex["deg"] == 1:
                hasil.degree_app[eid] = {"in": 1, "out": 0, "total": 1}
                if ex["other_pt"] is not None:
                    prev_pt_map[eid] = ex["other_pt"]
                ekor_eksisting.append((ex, 1))
            elif ex["deg"] >= 2:
                hasil.degree_app[eid] = {"in": 1, "out": 1, "total": 2}
            else:
                # Cek apakah APP deg=0 benar-benar menempel pada JTR atau SLTR valid (<= 1.0 m)
                geom_cari = ex["geom"] or (
                    QgsPointXY(ex["pt"][0], ex["pt"][1]) if QgsPointXY is not None else None
                )
                _, _, dist_jtr = cari_terdekat(geom_cari, idx_jtr, geom_jtr, k=4)
                _, _, dist_sltr = (
                    cari_terdekat(geom_cari, idx_sltr_valid, geom_sltr_valid, k=4)
                    if geom_sltr_valid
                    else (None, None, float("inf"))
                )
                if dist_jtr <= 1.0 or dist_sltr <= 1.0:
                    hasil.degree_app[eid] = {"in": 1, "out": 0, "total": 1}
                    ekor_eksisting.append((ex, 1))
                else:
                    # Orphan Rescue: APP belum menyentuh garis mana pun, pindahkan ke target rantai
                    ex_target = {
                        "idx": len(app_items) + 1,
                        "id_app": eid,
                        "pt": ex["pt"],
                        "geom": ex["geom"],
                        "tiang_tr": ex.get("tiang_tr", ""),
                        "deret": ex.get("deret"),
                        "jurusan": ex.get("jurusan", ""),
                        "gardu": ex.get("gardu", ""),
                    }
                    app_items.append(ex_target)
                    hasil.degree_app[eid] = {"in": 0, "out": 0, "total": 0}

    # Gabungan Unified Nearest-First Priority-Queue Chaining (heapq)
    # Semua pemilihan garis dikendalikan oleh jarak terpendek global + skor ML
    # sehingga tidak pernah melompati titik dekat demi mengejar titik jauh.
    sisa_items = list(app_items)
    if sisa_items:
        idx_sisa = QgsSpatialIndex() if QgsSpatialIndex else None
        map_sisa: Dict[int, Dict[str, Any]] = {}
        anchor_cache: Dict[int, Tuple[str, Tuple[float, float], float]] = {}

        for it in sisa_items:
            map_sisa[it["idx"]] = it
            best_src_id, best_src_pt, best_src_d = _sumber_terdekat(it["pt"], it["geom"])
            if gunakan_atribut_deret and it.get("tiang_tr"):
                t_attr = tiang_by_kode.get(it["tiang_tr"])
                if t_attr is not None:
                    d_attr_t = _jarak_euclid(it["pt"], t_attr["pt"])
                    if d_attr_t <= best_src_d * 1.25:
                        best_src_id, best_src_pt, best_src_d = t_attr["id"], t_attr["pt"], d_attr_t
            anchor_cache[it["idx"]] = (best_src_id, best_src_pt, best_src_d)
            if idx_sisa is not None and QgsFeature is not None:
                f_s = QgsFeature(it["idx"])
                f_s.setGeometry(it["geom"])
                idx_sisa.addFeature(f_s)

        # On-the-fly ML Auto-Tuning pada dataset yang sedang dijalankan
        tuned = auto_tune_ml_runtime(
            app_items=sisa_items,
            ex_items=ex_items,
            daftar_sltr_asli=daftar_sltr_asli,
            anchor_cache=anchor_cache,
            base_params=params,
        )
        model_ml = tuned["model_ml"]
        hasil.auto_tuned = True
        hasil.info_tuning = tuned["info_tuning"]
        params["p99_bentangan_m"] = tuned["p99_bentangan_m"]
        if sumber_default:
            maks_jarak_sumber_m = tuned["maks_jarak_sumber_m"]
        elif adaptive_rescue:
            maks_jarak_sumber_m = max(float(maks_jarak_sumber_m), tuned["maks_jarak_sumber_m"])
        if antar_default:
            maks_jarak_antar_app_m = tuned["maks_jarak_antar_app_m"]
        elif adaptive_rescue:
            maks_jarak_antar_app_m = max(float(maks_jarak_antar_app_m), tuned["maks_jarak_antar_app_m"])

        def _kandidat_tetangga(pt_curr: Tuple[float, float], radius_m: float):
            if idx_sisa is not None and QgsRectangle is not None:
                cx, cy = pt_curr
                return idx_sisa.intersects(QgsRectangle(cx - radius_m, cy - radius_m, cx + radius_m, cy + radius_m))
            return list(map_sisa.keys())

        unvisited: Set[int] = {it["idx"] for it in sisa_items}

        if izinkan_bercabang:
            # Mode Pola Master PLN: Pohon Bercabang Berurutan (AI/ML Link-Prediction Tree)
            # Setiap node APP induk (termasuk APP eksisting di SLTR master) boleh bercabang ke >1 APP anak.
            pq_tree: List[Tuple[float, float, int, Optional[Dict[str, Any]], str, Tuple[float, float], Dict[str, Any], int, str]] = []
            seq_t = 0
            parent_pt_tree: Dict[int, Tuple[float, float]] = {}
            deret_node: Dict[int, int] = {}
            sumber_root_set: Set[str] = set()

            def _push_cabang_tree(u_it: Optional[Dict[str, Any]], u_id: str, u_pt: Tuple[float, float], u_deret: int, radius_cari: float, ketat: bool, is_app_node: bool):
                nonlocal seq_t
                pt_prev = parent_pt_tree.get(u_it["idx"]) if (u_it is not None and "idx" in u_it) else None
                for kid in _kandidat_tetangga(u_pt, radius_cari):
                    if kid not in unvisited:
                        continue
                    v_it = map_sisa[kid]
                    if ketat and u_it is not None:
                        if gunakan_atribut_deret and u_it.get("tiang_tr") and v_it.get("tiang_tr"):
                            if u_it["tiang_tr"] != v_it["tiang_tr"]:
                                continue
                        if gunakan_atribut_deret and u_it.get("deret") is not None and v_it.get("deret") is not None:
                            if v_it["deret"] <= u_it["deret"]:
                                continue
                    d_uv = _jarak_euclid(u_pt, v_it["pt"])
                    if d_uv > radius_cari:
                        continue
                    _, _, d_v_src = anchor_cache[kid]
                    cos_a = hitung_keselarasan_arah(pt_prev, u_pt, v_it["pt"])
                    diff_d = 1
                    same_tiang = bool(u_it and u_it.get("tiang_tr") and v_it.get("tiang_tr") and u_it["tiang_tr"] == v_it["tiang_tr"])
                    if u_it and u_it.get("deret") is not None and v_it.get("deret") is not None:
                        diff_d = max(1, v_it["deret"] - u_it["deret"])
                    cocok_seq = same_tiang and (diff_d >= 1)
                    skor_attr = 1.0 if (cocok_seq and diff_d == 1) else (0.75 if cocok_seq else 0.5)
                    prob_ml = prediksi_probabilitas_ml(d_uv, d_v_src, cos_a, skor_attr, model_ml)
                    faktor_deret = 0.65 if (cocok_seq and diff_d == 1) else (1.0 + 0.35 * max(0, diff_d - 1))
                    c_edge = d_uv * faktor_deret * (1.0 + 0.08 * max(0.0, -cos_a)) * (1.0 - 0.03 * prob_ml)
                    metode_e = "ATRIBUT_DERET" if cocok_seq else "SPASIAL_BERCABANG_ML"
                    seq_t += 1
                    heapq.heappush(pq_tree, (c_edge, d_uv, seq_t, u_it, u_id, u_pt, v_it, u_deret + 1, metode_e))

            # 1. APP deret=1 berakar langsung ke Tiang/JTR sumber sesuai pola DATA MASTER
            akar_d1 = []
            for it in sisa_items:
                if gunakan_atribut_deret and it.get("deret") == 1:
                    s_id, s_pt, s_d = anchor_cache[it["idx"]]
                    if s_d <= max(150.0, maks_jarak_sumber_m):
                        unvisited.remove(it["idx"])
                        visited_idx.add(it["idx"])
                        deret_node[it["idx"]] = 1
                        prob_s = prediksi_probabilitas_ml(s_d, s_d, 1.0, 1.0, model_ml)
                        _tambah_segmen(s_id, s_pt, it, 1, "ATRIBUT_DERET", skor_ml=prob_s)
                        sumber_root_set.add(s_id)
                        akar_d1.append(it)

            # 2. Seed dari APP eksisting yang valid menempel SLTR/JTR (boleh bercabang)
            seed_eksisting = [ex for ex, _ in ekor_eksisting]
            for ex_it in ex_items:
                eid = ex_it["id_app"]
                if hasil.degree_app.get(eid, {}).get("total", 0) >= 1:
                    if ex_it not in seed_eksisting:
                        seed_eksisting.append(ex_it)

            def _jalankan_tree_pass(radius_src: float, radius_hop: float, ketat: bool):
                nonlocal seq_t
                pq_tree.clear()
                seg_grid: Dict[Tuple[int, int], List[Tuple[Tuple[float, float], Tuple[float, float]]]] = defaultdict(list)

                def _catat_segmen_grid(pa: Tuple[float, float], pb: Tuple[float, float]):
                    x0, x1 = int(min(pa[0], pb[0]) // 25.0), int(max(pa[0], pb[0]) // 25.0)
                    y0, y1 = int(min(pa[1], pb[1]) // 25.0), int(max(pa[1], pb[1]) // 25.0)
                    for gx in range(x0, x1 + 1):
                        for gy in range(y0, y1 + 1):
                            seg_grid[(gx, gy)].append((pa, pb))

                def _ada_silang_segmen(pa: Tuple[float, float], pb: Tuple[float, float]) -> bool:
                    x0, x1 = int(min(pa[0], pb[0]) // 25.0), int(max(pa[0], pb[0]) // 25.0)
                    y0, y1 = int(min(pa[1], pb[1]) // 25.0), int(max(pa[1], pb[1]) // 25.0)
                    for gx in range(x0, x1 + 1):
                        for gy in range(y0, y1 + 1):
                            for qa, qb in seg_grid.get((gx, gy), ()):
                                if _segmen_berpotongan(pa, pb, qa, qb):
                                    return True
                    return False

                for seg_d in hasil.detail_segmen:
                    pass
                for fb in fitur_baru:
                    gb = fb.geometry() if hasattr(fb, "geometry") else None
                    for plb in ekstrak_daftar_polyline(gb):
                        if len(plb) >= 2:
                            _catat_segmen_grid((plb[0].x(), plb[0].y()), (plb[-1].x(), plb[-1].y()))

                # Dari node APP deret=1 atau sudah dikunjungi
                for uid in list(visited_idx):
                    u_it = map_sisa.get(uid)
                    if u_it:
                        _push_cabang_tree(u_it, u_it["id_app"], u_it["pt"], deret_node.get(uid, 1), radius_hop, ketat, True)
                # Dari APP eksisting di SLTR master
                for ex_it in seed_eksisting:
                    _push_cabang_tree(ex_it, ex_it["id_app"], ex_it["pt"], int(ex_it.get("deret") or 1), radius_hop, ketat, True)
                # Dari Tiang / JTR sumber untuk node tersisa
                for vid in list(unvisited):
                    v_it = map_sisa[vid]
                    s_id, s_pt, s_d = anchor_cache[vid]
                    if s_d <= radius_src:
                        ada_attr = bool(gunakan_atribut_deret and v_it.get("tiang_tr") and v_it.get("deret") is not None)
                        deret_1 = bool(ada_attr and v_it.get("deret") == 1)
                        prob_s = prediksi_probabilitas_ml(s_d, s_d, 1.0, 1.0 if deret_1 else 0.5, model_ml)
                        faktor_s = 0.8 if deret_1 else 1.25
                        c_s = s_d * faktor_s * (1.0 - 0.03 * prob_s)
                        seq_t += 1
                        heapq.heappush(pq_tree, (c_s, s_d, seq_t, None, s_id, s_pt, v_it, 1, "ATRIBUT_DERET" if deret_1 else "SPASIAL_BERCABANG_ML"))

                ditunda_silang: Set[Tuple[str, int]] = set()
                while pq_tree and unvisited:
                    cost_e, d_raw, _, u_it, u_id, u_pt, v_it, der_k, m_e = heapq.heappop(pq_tree)
                    vid = v_it["idx"]
                    if vid not in unvisited:
                        continue
                    kunci_cand = (str(u_id), vid)
                    if m_e != "ATRIBUT_DERET" and kunci_cand not in ditunda_silang and _ada_silang_segmen(u_pt, v_it["pt"]):
                        ditunda_silang.add(kunci_cand)
                        seq_t += 1
                        heapq.heappush(pq_tree, (cost_e * 2.6 + 15.0, d_raw, seq_t, u_it, u_id, u_pt, v_it, der_k, m_e))
                        continue
                    unvisited.remove(vid)
                    visited_idx.add(vid)
                    deret_node[vid] = der_k
                    if u_it is None:
                        sumber_root_set.add(u_id)
                    else:
                        parent_pt_tree[vid] = u_pt
                    _, _, d_v_src = anchor_cache[vid]
                    pt_prev = parent_pt_tree.get(u_it["idx"]) if (u_it is not None and "idx" in u_it) else None
                    cos_a = hitung_keselarasan_arah(pt_prev, u_pt, v_it["pt"])
                    prob_ml = prediksi_probabilitas_ml(d_raw, d_v_src, cos_a, 1.0 if m_e == "ATRIBUT_DERET" else 0.5, model_ml)
                    _tambah_segmen(u_id, u_pt, v_it, der_k, m_e, skor_ml=prob_ml)
                    _catat_segmen_grid(u_pt, v_it["pt"])
                    _push_cabang_tree(v_it, v_it["id_app"], v_it["pt"], der_k, radius_hop, ketat, True)

            _jalankan_tree_pass(max(maks_jarak_sumber_m, 60.0), max(maks_jarak_antar_app_m, 150.0), ketat=True)
            if adaptive_rescue and unvisited:
                p99_val = float(params.get("p99_bentangan_m", 100.0))
                rescue_d = max(maks_jarak_sumber_m, maks_jarak_antar_app_m, p99_val, 150.0)
                _jalankan_tree_pass(rescue_d, rescue_d, ketat=False)
            # Pass Penuntasan Penuh: sambungkan APP jauh tersisa agar 100% tersambung ke SLTR Final
            if adaptive_rescue and unvisited:
                _jalankan_tree_pass(10000.0, 10000.0, ketat=False)

            hasil.jumlah_rantai = max(len(sumber_root_set), 1 if fitur_baru else 0)
        else:
            chains: List[Dict[str, Any]] = []
            for ex, ex_len in ekor_eksisting:
                chains.append({
                    "cid": len(chains),
                    "src_id": ex["id_app"],
                    "src_pt": ex["pt"],
                    "src_is_app": True,
                    "src_item": ex,
                    "src_prev_pt": prev_pt_map.get(ex["id_app"]),
                    "base_len": ex_len,
                    "nodes": [],
                })

            def _cocok_atribut(u_it: Optional[Dict[str, Any]], v_it: Dict[str, Any]) -> bool:
                if u_it is None:
                    return bool(
                        gunakan_atribut_deret
                        and v_it.get("tiang_tr")
                        and v_it.get("deret") is not None
                    )
                return bool(
                    gunakan_atribut_deret
                    and u_it.get("tiang_tr")
                    and v_it.get("tiang_tr")
                    and u_it["tiang_tr"] == v_it["tiang_tr"]
                    and u_it.get("deret") is not None
                    and v_it.get("deret") is not None
                    and v_it["deret"] > u_it["deret"]
                )

            def _hitung_cost(
                jarak_eff: float,
                prob_ml: float,
                cos_arah: float,
                cocok_attr: bool,
                deret_satu: bool = False,
            ) -> float:
                # Biaya proporsional jarak tanpa potongan tetap agar titik dekat tidak pernah dilompati
                faktor_arah = 1.0 + 0.08 * max(0.0, -cos_arah)
                faktor_ml = 1.0 - 0.03 * prob_ml - (0.04 if (cocok_attr or deret_satu) else 0.0)
                return jarak_eff * faktor_arah * faktor_ml

            def _bangun_nearest_first(radius_sumber: float, radius_hop: float, maks_len: int, ketat: bool = True):
                # pq: (cost, d_raw, push_seq, mode, cid, left_idx, right_idx, v_item)
                # mode 0=mulai rantai dari sumber, 1=sambung ekor, 2=sisip tengah segmen left->right
                pq: List[Tuple[float, float, int, int, int, Any, Any, Any]] = []
                push_seq = 0

                def _push_dari_tail(cid: int):
                    nonlocal push_seq
                    c = chains[cid]
                    if c["base_len"] + len(c["nodes"]) >= maks_len:
                        return
                    if c["nodes"]:
                        u_item = c["nodes"][-1]
                        left_idx = u_item["idx"]
                        u_pt = u_item["pt"]
                        pt_prev = c["nodes"][-2]["pt"] if len(c["nodes"]) >= 2 else c["src_pt"]
                    elif c["src_is_app"]:
                        u_item = c["src_item"]
                        left_idx = None
                        u_pt = c["src_pt"]
                        pt_prev = c["src_prev_pt"]
                    else:
                        return

                    for kid in _kandidat_tetangga(u_pt, radius_hop):
                        if kid not in unvisited:
                            continue
                        v_item = map_sisa[kid]
                        d_uv = _jarak_euclid(u_pt, v_item["pt"])
                        if d_uv > radius_hop:
                            continue
                        cos_arah = hitung_keselarasan_arah(pt_prev, u_pt, v_item["pt"])
                        _, _, d_v_src = anchor_cache[kid]
                        if ketat and d_uv > d_v_src * 1.25 + 4.0:
                            continue

                        cocok_attr = _cocok_atribut(u_item, v_item)
                        skor_attr = 1.0 if cocok_attr else 0.5
                        prob_ml = prediksi_probabilitas_ml(d_uv, d_v_src, cos_arah, skor_attr, model_ml)
                        cost = _hitung_cost(d_uv, prob_ml, cos_arah, cocok_attr)
                        push_seq += 1
                        heapq.heappush(pq, (cost, d_uv, push_seq, 1, cid, left_idx, None, v_item))

                def _push_sisip_segmen(
                    cid: int,
                    left_idx: Optional[int],
                    left_item: Optional[Dict[str, Any]],
                    left_pt: Tuple[float, float],
                    right_item: Dict[str, Any],
                ):
                    """Menawarkan penyisipan titik tengah w pada segmen left -> right (menjadi left -> w -> right)."""
                    nonlocal push_seq
                    c = chains[cid]
                    if c["base_len"] + len(c["nodes"]) >= maks_len:
                        return
                    right_idx = right_item["idx"]
                    right_pt = right_item["pt"]
                    d_uv = _jarak_euclid(left_pt, right_pt)
                    mid_pt = ((left_pt[0] + right_pt[0]) * 0.5, (left_pt[1] + right_pt[1]) * 0.5)
                    radius_cari = min(radius_hop + d_uv * 0.5, radius_hop * 1.5)

                    for kid in _kandidat_tetangga(mid_pt, radius_cari):
                        if kid not in unvisited:
                            continue
                        w_item = map_sisa[kid]
                        w_pt = w_item["pt"]
                        d_uw = _jarak_euclid(left_pt, w_pt)
                        d_wv = _jarak_euclid(w_pt, right_pt)
                        if d_uw > radius_hop or d_wv > radius_hop:
                            continue

                        delta = max(0.0, d_uw + d_wv - d_uv)
                        eff_len = max(delta, 0.35 * min(d_uw, d_wv))
                        _, _, d_w_src = anchor_cache[kid]
                        if ketat:
                            if eff_len > d_w_src * 1.25 + 4.0:
                                continue
                            batas_busur = max(d_uv + 12.0, 22.0)
                            if (d_uw > batas_busur or d_wv > batas_busur) and min(d_uw, d_wv) > 0.85 * d_w_src:
                                continue

                        cocok_attr = _cocok_atribut(left_item, w_item) and _cocok_atribut(w_item, right_item)
                        cos_w = hitung_keselarasan_arah(left_pt, w_pt, right_pt)
                        prob_ml = prediksi_probabilitas_ml(eff_len, d_w_src, cos_w, 1.0 if cocok_attr else 0.5, model_ml)
                        cost = _hitung_cost(eff_len, prob_ml, cos_w, cocok_attr)
                        push_seq += 1
                        heapq.heappush(pq, (cost, eff_len, push_seq, 2, cid, left_idx, right_idx, w_item))

                for v_idx in unvisited:
                    v_item = map_sisa[v_idx]
                    _, _, dist_src = anchor_cache[v_idx]
                    if dist_src <= radius_sumber:
                        ada_attr = _cocok_atribut(None, v_item)
                        deret_1 = bool(ada_attr and v_item.get("deret") == 1)
                        skor_attr_s = 1.0 if deret_1 else 0.5
                        prob_s = prediksi_probabilitas_ml(dist_src, dist_src, 1.0, skor_attr_s, model_ml)
                        cost_s = _hitung_cost(dist_src, prob_s, 1.0, ada_attr, deret_satu=deret_1)
                        push_seq += 1
                        heapq.heappush(pq, (cost_s, dist_src, push_seq, 0, -1, None, None, v_item))

                for cid, c in enumerate(chains):
                    _push_dari_tail(cid)
                    nodes_c = c["nodes"]
                    if nodes_c:
                        left_it0 = c.get("src_item") if c["src_is_app"] else None
                        _push_sisip_segmen(cid, None, left_it0, c["src_pt"], nodes_c[0])
                        for p_idx in range(1, len(nodes_c)):
                            _push_sisip_segmen(
                                cid,
                                nodes_c[p_idx - 1]["idx"],
                                nodes_c[p_idx - 1],
                                nodes_c[p_idx - 1]["pt"],
                                nodes_c[p_idx],
                            )

                while pq and unvisited:
                    _, _, _, mode, cid, left_idx, right_idx, v_item = heapq.heappop(pq)
                    v_idx = v_item["idx"]
                    if v_idx not in unvisited:
                        continue

                    if mode == 0:
                        src_id, src_pt, _ = anchor_cache[v_idx]
                        new_cid = len(chains)
                        chains.append({
                            "cid": new_cid,
                            "src_id": src_id,
                            "src_pt": src_pt,
                            "src_is_app": False,
                            "src_item": None,
                            "src_prev_pt": None,
                            "base_len": 0,
                            "nodes": [v_item],
                        })
                        unvisited.remove(v_idx)
                        visited_idx.add(v_idx)
                        _push_dari_tail(new_cid)
                        _push_sisip_segmen(new_cid, None, None, src_pt, v_item)

                    elif mode == 1:
                        c = chains[cid]
                        if c["base_len"] + len(c["nodes"]) >= maks_len:
                            continue
                        cur_tail_idx = c["nodes"][-1]["idx"] if c["nodes"] else None
                        if cur_tail_idx != left_idx:
                            continue
                        prev_it = c["nodes"][-1] if c["nodes"] else (c.get("src_item") if c["src_is_app"] else None)
                        prev_pt = c["nodes"][-1]["pt"] if c["nodes"] else c["src_pt"]
                        c["nodes"].append(v_item)
                        unvisited.remove(v_idx)
                        visited_idx.add(v_idx)
                        _push_dari_tail(cid)
                        _push_sisip_segmen(cid, left_idx, prev_it, prev_pt, v_item)

                    elif mode == 2:
                        c = chains[cid]
                        if c["base_len"] + len(c["nodes"]) >= maks_len:
                            continue
                        nodes_c = c["nodes"]
                        pos_sisip = None
                        if left_idx is None:
                            if nodes_c and nodes_c[0]["idx"] == right_idx:
                                pos_sisip = 0
                        else:
                            for p_idx in range(1, len(nodes_c)):
                                if nodes_c[p_idx - 1]["idx"] == left_idx and nodes_c[p_idx]["idx"] == right_idx:
                                    pos_sisip = p_idx
                                    break
                        if pos_sisip is None:
                            continue

                        if pos_sisip == 0:
                            left_it = c.get("src_item") if c["src_is_app"] else None
                            left_pt = c["src_pt"]
                        else:
                            left_it = nodes_c[pos_sisip - 1]
                            left_pt = left_it["pt"]
                        right_it = nodes_c[pos_sisip]

                        nodes_c.insert(pos_sisip, v_item)
                        unvisited.remove(v_idx)
                        visited_idx.add(v_idx)
                        _push_sisip_segmen(cid, left_idx, left_it, left_pt, v_item)
                        _push_sisip_segmen(cid, v_idx, v_item, v_item["pt"], right_it)

            # Pass 1 (ketat berdasarkan kalibrasi P95 GDB)
            _bangun_nearest_first(maks_jarak_sumber_m, maks_jarak_antar_app_m, maks_deret_per_rantai, ketat=True)

            # Pass 2 (Adaptive Rescue - P99 kalibrasi GDB) untuk titik ekstrem di dalam gang
            if adaptive_rescue and unvisited:
                p99_val = float(params.get("p99_bentangan_m", 100.0))
                rescue_dist = max(maks_jarak_sumber_m, maks_jarak_antar_app_m, p99_val, 120.0)
                rescue_deret = max(maks_deret_per_rantai, 20)
                _bangun_nearest_first(rescue_dist, rescue_dist, rescue_deret, ketat=False)

            # Pass 3 (Penuntasan Penuh): sambungkan sisa APP sangat jauh agar 0 tanpa usulan
            if adaptive_rescue and unvisited:
                _bangun_nearest_first(10000.0, 10000.0, max(maks_deret_per_rantai, len(app_items) + 10), ketat=False)

            # Tahap perapihan geometri 2-Opt per rantai untuk menghilangkan persilangan / zigzag
            for c in chains:
                nodes_c = c["nodes"]
                k = len(nodes_c)
                if k < 2:
                    continue
                for _ in range(20):
                    improved = False
                    for i in range(k - 1):
                        pt_a = c["src_pt"] if i == 0 else nodes_c[i - 1]["pt"]
                        for j in range(i + 1, k):
                            sub_terurut_attr = all(
                                _cocok_atribut(nodes_c[m], nodes_c[m + 1])
                                for m in range(i, j)
                            )
                            d_curr = _jarak_euclid(pt_a, nodes_c[i]["pt"])
                            d_new = _jarak_euclid(pt_a, nodes_c[j]["pt"])
                            bersilangan = False
                            if j < k - 1:
                                pt_next = nodes_c[j + 1]["pt"]
                                d_curr += _jarak_euclid(nodes_c[j]["pt"], pt_next)
                                d_new += _jarak_euclid(nodes_c[i]["pt"], pt_next)
                                bersilangan = _segmen_berpotongan(
                                    pt_a, nodes_c[i]["pt"], nodes_c[j]["pt"], pt_next
                                )

                            if sub_terurut_attr and not bersilangan and d_new >= d_curr - 0.5:
                                continue
                            if bersilangan or d_new < d_curr - 1e-4:
                                nodes_c[i:j + 1] = list(reversed(nodes_c[i:j + 1]))
                                improved = True
                    if not improved:
                        break

            # Emit segmen akhir yang telah rapi dan bebas persilangan
            for c in chains:
                nodes_c = c["nodes"]
                if not nodes_c:
                    continue
                if not c["src_is_app"]:
                    hasil.jumlah_rantai += 1
                cur_id = c["src_id"]
                cur_pt = c["src_pt"]
                cur_item = c.get("src_item") if c["src_is_app"] else None
                for step_idx, v_item in enumerate(nodes_c):
                    deret_ke = c["base_len"] + step_idx + 1
                    if step_idx == 0 and not c["src_is_app"]:
                        cocok_attr = _cocok_atribut(None, v_item)
                        skor_attr = 1.0 if (cocok_attr and v_item.get("deret") == 1) else 0.5
                        pt_prev = None
                    else:
                        cocok_attr = _cocok_atribut(cur_item, v_item)
                        skor_attr = 1.0 if cocok_attr else 0.5
                        pt_prev = (
                            c["src_prev_pt"]
                            if step_idx == 0
                            else (c["src_pt"] if step_idx == 1 else nodes_c[step_idx - 2]["pt"])
                        )
                    metode_edge = "ATRIBUT_DERET" if cocok_attr else "SPASIAL_RANTAI"
                    d_edge = _jarak_euclid(cur_pt, v_item["pt"])
                    _, _, d_v_src = anchor_cache[v_item["idx"]]
                    d_ref = d_edge if (step_idx == 0 and not c["src_is_app"]) else d_v_src
                    cos_arah = hitung_keselarasan_arah(pt_prev, cur_pt, v_item["pt"])
                    prob_ml = prediksi_probabilitas_ml(d_edge, d_ref, cos_arah, skor_attr, model_ml)
                    _tambah_segmen(cur_id, cur_pt, v_item, deret_ke, metode_edge, skor_ml=prob_ml)
                    cur_id = v_item["id_app"]
                    cur_pt = v_item["pt"]
                    cur_item = v_item

    fitur_asli_salinan: List[Any] = []
    if daftar_sltr_asli and QgsFeature is not None and QgsGeometry is not None:
        for idx_a, f_asli in enumerate(daftar_sltr_asli, start=1):
            g_a = f_asli.geometry() if hasattr(f_asli, "geometry") else None
            parts = ekstrak_daftar_polyline(g_a)
            if not parts:
                continue
            sid = str(ambil_nilai_id(f_asli, None, jenis="SLTR") or f"SLTR_{idx_a}")
            idpel_asli = _ambil_atribut_str(f_asli, "IDPELANGGAN")
            deret_asli = _ambil_atribut_int(f_asli, "deret_sr") or _ambil_atribut_int(f_asli, "deret") or 1
            for part in parts:
                p0_a = (part[0].x(), part[0].y())
                p1_a = (part[-1].x(), part[-1].y())
                geom_part = QgsGeometry.fromPolylineXY(part)
                if (
                    geom_part is None
                    or geom_part.isNull()
                    or geom_part.isEmpty()
                    or geom_part.length() < 0.8
                    or _jarak_euclid(p0_a, p1_a) < 0.8
                ):
                    continue
                f_copy = (
                    QgsFeature(layer_out.fields())
                    if layer_out is not None
                    else QgsFeature(len(fitur_baru) + len(fitur_asli_salinan) + 1)
                )
                f_copy.setGeometry(geom_part)
                f_copy.setAttributes(susun_atribut_dengan_asal(
                    jumlah_kolom_out,
                    [sid, idpel_asli, int(deret_asli), round(geom_part.length(), 3), 1.0, "EKSISTING", "ASLI"],
                    fitur_asal=f_asli,
                    peta_salin=peta_salin_sltr,
                ))
                fitur_asli_salinan.append(f_copy)

    if layer_out is not None and (fitur_baru or fitur_asli_salinan):
        tambah_fitur_memori_aman(layer_out, fitur_baru + fitur_asli_salinan)

    hasil.fitur_hasil = fitur_baru
    hasil.jumlah_segmen = len(fitur_baru)
    hasil.jumlah_app_tersambung = len(visited_idx)
    hasil.jumlah_app_tanpa_usulan = len(app_items) - len(visited_idx)
    hasil.rata_skor_ml = round(total_skor_ml / len(fitur_baru), 4) if fitur_baru else 0.0
    return hasil
