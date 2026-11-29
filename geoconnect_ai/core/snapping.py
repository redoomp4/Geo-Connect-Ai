"""Modul auto-snapping non-destruktif segmen JTR ke Gardu distribusi.

Menggeser vertex ujung JTR langsung ke koordinat Gardu jika jarak <= toleransi_m,
menjaga jangkar Tiang/SLTR tetap tersambung, dan membuat jalur baru jika Gardu
berada di samping lintasan JTR yang jalurnya belum terhubung.
"""

import re
from typing import Any, Dict, List, Optional, Tuple

try:
    from qgis.core import (
        QgsCoordinateReferenceSystem,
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
    QgsCoordinateReferenceSystem = None
    QgsFeature = None
    QgsField = None
    QgsFields = None
    QgsGeometry = None
    QgsPointXY = None
    QgsRectangle = None
    QgsSpatialIndex = None
    QgsVectorLayer = None
    QVariant = None

from .validator import (
    ambil_nilai_id,
    bangun_skema_gabungan,
    buat_field_qgis,
    susun_atribut_dengan_asal,
    tambah_fitur_memori_aman,
)

_POLA_KODE_GARDU = re.compile(r"\b([A-Z]{2,6})[\s\-_]*0*(\d{1,6})\b")
_KATA_ABAI_KODE = {
    "SUTR", "SLTR", "STLTR", "GD", "TG", "GARDU", "TIANG", "APP", "TR", "TM",
    "DIST", "CND", "KV", "PH", "NO", "ID", "PRK", "RT", "RW", "JL", "BLOK",
}
_TOKEN_KOLOM_GARDU = (
    "gardu", "trafo", "location", "ssot", "desc", "nama", "name", "kode",
    "kd_", "penyulang", "feeder", "hantaran", "jurusan", "sirkuit", "induk",
    "parent", "sumber", "relasi", "realasi",
)
_NILAI_ABAI_RELASI = {
    "OPERATING", "ACTIVE", "AKTIF", "ASLI", "USULAN", "ADA", "TIDAK ADA",
    "SNAPPED", "UTUH", "NULL", "NONE",
}


def _ekstrak_kumpulan_kode_gardu(fitur: Any, id_fallback: Any = None) -> frozenset:
    """Mengambil himpunan kode Gardu ternormalisasi lintas beragam skema dataset."""
    kandidat_teks: List[Tuple[str, str]] = []
    if hasattr(fitur, "fields") and hasattr(fitur, "attribute"):
        for f in fitur.fields():
            fname = f.name()
            f_low = fname.lower()
            if any(tok in f_low for tok in _TOKEN_KOLOM_GARDU):
                val = fitur.attribute(fname)
                if val is not None:
                    s_val = str(val).strip()
                    if s_val and not (s_val.isdigit() and len(s_val) >= 10):
                        kandidat_teks.append((f_low, s_val))
    if id_fallback is not None and str(id_fallback).strip():
        s_fb = str(id_fallback).strip()
        if not (s_fb.isdigit() and len(s_fb) >= 10):
            kandidat_teks.append(("fallback", s_fb))

    kode_set = set()
    for f_low, teks in kandidat_teks:
        t_up = teks.upper()
        for cocok in _POLA_KODE_GARDU.finditer(t_up):
            pref, num = cocok.group(1), cocok.group(2)
            if pref not in _KATA_ABAI_KODE and len(num) <= 6:
                kode_set.add(f"{pref}{int(num)}")
        if ("gardu" in f_low or "hantaran" in f_low) and len(t_up) >= 5 and t_up not in _NILAI_ABAI_RELASI:
            if not t_up.startswith("{"):
                kode_set.add(t_up)

    if not kode_set:
        for _, teks in kandidat_teks:
            bersih = teks.upper().replace("GD ", "").replace("GARDU ", "").strip()
            if bersih and len(bersih) >= 4 and not bersih.startswith("GD01.") and bersih not in _NILAI_ABAI_RELASI:
                kode_set.add(bersih)
                break
    return frozenset(kode_set)


def _perkaya_kode_spasial(
    daftar_target: List[Dict[str, Any]],
    daftar_referensi: Optional[List[Any]],
    radius_m: float = 35.0,
) -> None:
    """Memperkaya entri yang belum memiliki kode Gardu dengan cross-check referensi spasial."""
    if not daftar_target or not daftar_referensi or QgsSpatialIndex is None or QgsGeometry is None:
        return
    ref_items: List[Tuple[Any, frozenset]] = []
    idx_ref = QgsSpatialIndex()
    for f_ref in daftar_referensi:
        g_ref = f_ref.geometry() if hasattr(f_ref, "geometry") else None
        if g_ref is None or g_ref.isNull() or g_ref.isEmpty():
            continue
        kodes = _ekstrak_kumpulan_kode_gardu(f_ref)
        if not kodes:
            continue
        fid_r = len(ref_items) + 1
        ref_items.append((g_ref, kodes))
        fr = QgsFeature(fid_r)
        fr.setGeometry(g_ref)
        idx_ref.addFeature(fr)

    if not ref_items or QgsRectangle is None:
        return

    for item in daftar_target:
        if item.get("kodes"):
            continue
        geom = item.get("geom")
        if geom is None or geom.isNull() or geom.isEmpty():
            continue
        bb = geom.boundingBox()
        bb.grow(radius_m)
        kumpulan = set()
        for rid in idx_ref.intersects(bb):
            if 1 <= rid <= len(ref_items):
                g_ref, k_ref = ref_items[rid - 1]
                if geom.distance(g_ref) <= radius_m:
                    kumpulan.update(k_ref)
        if kumpulan:
            item["kodes"] = frozenset(kumpulan)


def _jarak_2d(p1: Any, p2: Any) -> float:
    """Menghitung jarak Euclidean 2D antara dua titik."""
    if hasattr(p1, "distance"):
        return float(p1.distance(p2))
    return float(((p1.x() - p2.x()) ** 2 + (p1.y() - p2.y()) ** 2) ** 0.5)


class HasilSnapping:
    """Hasil pemrosesan auto-snapping JTR ke Gardu."""

    def __init__(self):
        self.layer_hasil: Optional[Any] = None
        self.fitur_hasil: List[Any] = []
        self.jumlah_snapped: int = 0
        self.jumlah_utuh: int = 0
        self.detail_log: List[Dict[str, Any]] = []


def auto_snap_jtr_ke_gardu(
    daftar_jtr: List[Any],
    daftar_gardu: List[Any],
    toleransi_m: float = 50.0,
    field_id_jtr: Optional[str] = None,
    field_id_gardu: Optional[str] = None,
    crs: Optional[Any] = None,
    titik_jangkar: Optional[List[Any]] = None,
    epsilon_jangkar_m: float = 0.05,
) -> HasilSnapping:
    """Melakukan auto-snapping JTR ke Gardu distribusi terdekat secara presisi.

    Tahap 1: Menarik ujung JTR dalam `toleransi_m` langsung ke koordinat Gardu (`GESER`)
    agar tidak membelok di satu titik tumpu, sambil mengutamakan Gardu dengan kode
    feeder yang cocok bila ada lebih dari satu kandidat.
    Tahap 2: Menambahkan satu jalur penghubung tunggal (`SAMBUNG_TIANG`) hanya jika
    titik jangkar Tiang/SLTR di ujung asal menjadi terlepas dari JTR.
    Tahap 3: Bagi Gardu yang jalurnya masih kosong (mis. bersebelahan dengan tengah
    segmen JTR), menarik jalur baru (`GARIS_BARU_GARDU`) dari Gardu ke titik tap
    tegak lurus pada lintasan JTR terdekat dan menyisipkan vertex sambungan.
    """
    hasil = HasilSnapping()
    auth_id = crs.authid() if (crs and hasattr(crs, "authid")) else "EPSG:32750"

    index_gardu = QgsSpatialIndex() if QgsSpatialIndex else None
    dict_gardu_pt: Dict[Any, QgsPointXY] = {}
    dict_gardu_id: Dict[Any, Any] = {}
    dict_gardu_kode: Dict[Any, frozenset] = {}

    for g_idx, g in enumerate(daftar_gardu, start=1):
        gid_val = ambil_nilai_id(g, field_id_gardu, jenis="GARDU")
        fid = g.id() if hasattr(g, "id") and g.id() > 0 else g_idx
        geom = g.geometry() if hasattr(g, "geometry") else None
        if geom is None or geom.isNull() or geom.isEmpty():
            continue

        pt = None
        try:
            if hasattr(geom, "isMultipart") and geom.isMultipart():
                mpts = geom.asMultiPoint()
                pt = mpts[0] if mpts else None
            elif hasattr(geom, "asPoint"):
                pt = geom.asPoint()
        except Exception:
            pt = None
        if pt is None:
            continue

        pt_bersih = QgsPointXY(pt.x(), pt.y()) if QgsPointXY else pt
        dict_gardu_pt[fid] = pt_bersih
        dict_gardu_id[fid] = gid_val
        dict_gardu_kode[fid] = _ekstrak_kumpulan_kode_gardu(g, gid_val)
        if index_gardu is not None:
            g_feature = QgsFeature(g)
            g_feature.setId(fid)
            index_gardu.addFeature(g_feature)

    eps_j = max(float(epsilon_jangkar_m), 1e-6)
    grid_jangkar: Dict[Tuple[int, int], List[Any]] = {}
    for pj in titik_jangkar or []:
        kunci_g = (int(pj.x() // eps_j), int(pj.y() // eps_j))
        grid_jangkar.setdefault(kunci_g, []).append(pj)

    def ujung_terjangkar(pt: Any) -> bool:
        if not grid_jangkar:
            return False
        cx, cy = int(pt.x() // eps_j), int(pt.y() // eps_j)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for pj in grid_jangkar.get((cx + dx, cy + dy), []):
                    if _jarak_2d(pt, pj) <= eps_j:
                        return True
        return False

    layer_snapped = None
    peta_salin_jtr: List[Tuple[int, int]] = []
    jumlah_kolom_out = 5
    if QgsVectorLayer is not None:
        layer_snapped = QgsVectorLayer(
            f"LineString?crs={auth_id}", "JTR Final", "memory"
        )
        pr = layer_snapped.dataProvider()
        fields_dasar = [
            buat_field_qgis("ID_JTR", "string"),
            buat_field_qgis("STATUS", "string"),
            buat_field_qgis("ID_GARDU", "string"),
            buat_field_qgis("JARAK_M", "double", prec=3),
            buat_field_qgis("METODE", "string"),
        ]
        fields_out, peta_salin_jtr, _ = bangun_skema_gabungan(fields_dasar, daftar_jtr)
        pr.addAttributes(fields_out.toList() if hasattr(fields_out, "toList") else fields_out)
        layer_snapped.updateFields()
        jumlah_kolom_out = layer_snapped.fields().count()

    def _buat_fitur_garis(
        fid_mem: int,
        jid_str: str,
        status_str: str,
        gid_val: Any,
        jarak_val: float,
        metode_str: str,
        pts_line: List[Any],
        fitur_asal: Any,
    ) -> Tuple[Any, Any]:
        geom_line = QgsGeometry.fromPolylineXY(pts_line) if QgsGeometry else None
        feat = (
            QgsFeature(layer_snapped.fields())
            if (QgsFeature and layer_snapped is not None)
            else (QgsFeature(fid_mem) if QgsFeature else None)
        )
        if feat is not None:
            feat.setId(fid_mem)
            feat.setGeometry(geom_line)
            feat.setAttributes(susun_atribut_dengan_asal(
                jumlah_kolom_out,
                [
                    str(jid_str),
                    status_str,
                    str(gid_val) if gid_val is not None else "",
                    round(float(jarak_val), 3),
                    metode_str,
                ],
                fitur_asal=fitur_asal,
                peta_salin=peta_salin_jtr,
            ))
        return feat, geom_line

    # Praindeks geometri asal JTR untuk mendeteksi lintasan menerus & pola cabang-V
    parsed_asal: List[Dict[str, Any]] = []
    index_jtr_asal = QgsSpatialIndex() if QgsSpatialIndex else None
    for idx_j, jtr_obj in enumerate(daftar_jtr):
        jid_v = ambil_nilai_id(jtr_obj, field_id_jtr, jenis="JTR")
        geom_orig = jtr_obj.geometry() if hasattr(jtr_obj, "geometry") else None
        if geom_orig is None or geom_orig.isNull() or geom_orig.isEmpty():
            continue
        pts_orig: List[Any] = []
        try:
            if hasattr(geom_orig, "isMultipart") and geom_orig.isMultipart():
                multi = geom_orig.asMultiPolyline() if hasattr(geom_orig, "asMultiPolyline") else []
                if multi and len(multi) > 0:
                    pts_orig = list(multi[0])
            elif hasattr(geom_orig, "asPolyline"):
                pts_orig = list(geom_orig.asPolyline())
        except Exception:
            pts_orig = []
        if (not pts_orig or len(pts_orig) < 2) and hasattr(geom_orig, "asMultiPolyline"):
            try:
                multi = geom_orig.asMultiPolyline()
                if multi and len(multi) > 0:
                    pts_orig = list(multi[0])
            except Exception:
                pts_orig = []
        if len(pts_orig) < 2:
            continue

        pts_clean = [QgsPointXY(p.x(), p.y()) if QgsPointXY else p for p in pts_orig]
        geom_clean = QgsGeometry.fromPolylineXY(pts_clean) if QgsGeometry else geom_orig
        entry_id = len(parsed_asal)
        parsed_asal.append({
            "orig_idx": idx_j,
            "jtr": jtr_obj,
            "jid_val": jid_v,
            "kodes": _ekstrak_kumpulan_kode_gardu(jtr_obj, jid_v),
            "pts": pts_clean,
            "geom": geom_clean,
        })
        if index_jtr_asal is not None and geom_clean is not None and QgsFeature is not None:
            f_asal = QgsFeature(entry_id + 1)
            f_asal.setGeometry(geom_clean)
            index_jtr_asal.addFeature(f_asal)

    def _membuat_cabang_v_di_lintasan(
        self_idx: int,
        pt_ujung_asal: Any,
        pt_sebelahnya: Any,
        pt_gardu: Any,
        d_ujung_g: float,
    ) -> bool:
        """Cegah GESER jika menarik ujung membuat garis V sejajar lintasan JTR atau menekuk balik."""
        if QgsGeometry is None or QgsPointXY is None:
            return False
        g_diri = parsed_asal[self_idx]["geom"]
        pts_diri = parsed_asal[self_idx]["pts"]
        # 1. Jika badan segmen (>= 3 simpul) melintas lebih dekat ke Gardu daripada ujungnya
        if len(pts_diri) >= 3 and g_diri is not None and hasattr(g_diri, "closestSegmentWithContext"):
            d_sq_b, pt_b, _, _ = g_diri.closestSegmentWithContext(pt_gardu)
            if d_sq_b >= 0:
                d_body = float(d_sq_b ** 0.5)
                seg_ujung_geom = (
                    QgsGeometry.fromPolylineXY([
                        QgsPointXY(pt_ujung_asal.x(), pt_ujung_asal.y()),
                        QgsPointXY(pt_sebelahnya.x(), pt_sebelahnya.y()),
                    ])
                    if pt_sebelahnya is not None
                    else None
                )
                di_segmen_ujung = (
                    seg_ujung_geom is not None
                    and seg_ujung_geom.distance(QgsGeometry.fromPointXY(QgsPointXY(pt_b.x(), pt_b.y()))) <= 0.25
                )
                if (
                    not di_segmen_ujung
                    and d_body <= (toleransi_m + 1e-6)
                    and d_body <= (d_ujung_g - 1.5)
                    and _jarak_2d(pt_b, pt_ujung_asal) > 1.5
                ):
                    return True

        # 2. Jika menarik ujung ke samping membuat simpangan V > 1.5m di atas jalur JTR lain yang menerus
        if pt_sebelahnya is None:
            return False
        seg_bent = QgsGeometry.fromPolylineXY([
            QgsPointXY(pt_sebelahnya.x(), pt_sebelahnya.y()),
            QgsPointXY(pt_gardu.x(), pt_gardu.y()),
        ])
        pt_u_geom = QgsGeometry.fromPointXY(pt_ujung_asal)
        if seg_bent.distance(pt_u_geom) <= 1.5:
            return False

        if index_jtr_asal is not None and QgsRectangle is not None:
            bb_u = QgsRectangle(
                pt_ujung_asal.x() - 1.6, pt_ujung_asal.y() - 1.6,
                pt_ujung_asal.x() + 1.6, pt_ujung_asal.y() + 1.6,
            )
            kands = [k - 1 for k in index_jtr_asal.intersects(bb_u) if 1 <= k <= len(parsed_asal)]
        else:
            kands = list(range(len(parsed_asal)))

        span_len = _jarak_2d(pt_sebelahnya, pt_ujung_asal)
        pt_s_geom = QgsGeometry.fromPointXY(pt_sebelahnya)
        for o_idx in kands:
            if o_idx == self_idx:
                continue
            item_o = parsed_asal[o_idx]
            g_other = item_o["geom"]
            pts_o = item_o["pts"]
            if g_other is None or g_other.distance(pt_u_geom) > 1.5:
                continue
            d_o0 = _jarak_2d(pt_ujung_asal, pts_o[0])
            d_o1 = _jarak_2d(pt_ujung_asal, pts_o[-1])
            pada_interior = (d_o0 > 1.5 and d_o1 > 1.5)
            menerus_searah = (
                g_other.distance(pt_s_geom) <= 1.5
                and g_other.length() > (span_len + 2.0)
            )
            if (pada_interior or menerus_searah) and g_other.distance(QgsGeometry.fromPointXY(pt_gardu)) <= (toleransi_m + 1e-6):
                return True
        return False

    daftar_fitur_baru: List[Any] = []
    # Simpan referensi paralel (fitur, pts_line, geom, fitur_asal, log_idx) untuk Fase 2 & 3
    entri_jtr: List[Dict[str, Any]] = []
    gardu_tersambung = set()
    jangkar_terlepas: List[Tuple[Any, Any, Any, Any]] = []

    # --- FASE 1: Direct endpoint snapping ke koordinat Gardu ---
    for idx_parsed, item_asal in enumerate(parsed_asal):
        idx_jtr = idx_parsed + 1
        jtr = item_asal["jtr"]
        jid_val = item_asal["jid_val"]
        kodes_jtr = item_asal["kodes"]
        pts_baru = [QgsPointXY(p.x(), p.y()) for p in item_asal["pts"]]
        ter_snap = False
        id_gardu_terpilih = None
        jarak_snap_terpilih = 0.0
        metode_snap = ""

        # Evaluasi kandidat kedua ujung terlebih dahulu untuk mencegah kedua ujung
        # segmen pendek kolaps ke satu koordinat Gardu yang sama.
        kandidat_ujung: Dict[int, Optional[Tuple[Any, float, Any]]] = {}
        for idx_ujung in (0, -1):
            pt_ujung = pts_baru[idx_ujung]
            pt_sebelahnya = pts_baru[1] if idx_ujung == 0 else pts_baru[-2]
            pt_ujung_asal = QgsPointXY(pt_ujung.x(), pt_ujung.y())
            geom_ujung = QgsGeometry.fromPointXY(pt_ujung) if QgsGeometry else None

            if index_gardu is not None and geom_ujung is not None:
                kandidat_set = set(index_gardu.nearestNeighbor(geom_ujung, 8))
                if QgsRectangle is not None:
                    bbox_cari = QgsRectangle(
                        pt_ujung.x() - toleransi_m,
                        pt_ujung.y() - toleransi_m,
                        pt_ujung.x() + toleransi_m,
                        pt_ujung.y() + toleransi_m,
                    )
                    kandidat_set.update(index_gardu.intersects(bbox_cari))
                kandidat = list(kandidat_set)
            else:
                kandidat = list(dict_gardu_pt.keys())

            terdekat_fid = None
            min_jarak = float("inf")
            terdekat_cocok_fid = None
            min_jarak_cocok = float("inf")

            for g_fid in kandidat:
                pt_g = dict_gardu_pt.get(g_fid)
                if pt_g is None:
                    continue
                jarak = _jarak_2d(pt_ujung, pt_g)
                if jarak > (toleransi_m + 1e-9):
                    continue

                g_kodes = dict_gardu_kode.get(g_fid, frozenset())
                cocok_kode = bool(kodes_jtr and g_kodes and (kodes_jtr & g_kodes))

                if jarak < (min_jarak - 1e-9) or (
                    abs(jarak - min_jarak) <= 1e-9
                    and (terdekat_fid is None or str(g_fid) < str(terdekat_fid))
                ):
                    min_jarak = jarak
                    terdekat_fid = g_fid

                if cocok_kode:
                    if jarak < (min_jarak_cocok - 1e-9) or (
                        abs(jarak - min_jarak_cocok) <= 1e-9
                        and (terdekat_cocok_fid is None or str(g_fid) < str(terdekat_cocok_fid))
                    ):
                        min_jarak_cocok = jarak
                        terdekat_cocok_fid = g_fid

            if terdekat_cocok_fid is not None:
                terdekat_fid = terdekat_cocok_fid
                min_jarak = min_jarak_cocok

            if terdekat_fid is not None and min_jarak > 0.5:
                if _membuat_cabang_v_di_lintasan(
                    idx_parsed, pt_ujung_asal, pt_sebelahnya, dict_gardu_pt[terdekat_fid], min_jarak
                ):
                    terdekat_fid = None

            kandidat_ujung[idx_ujung] = (
                (terdekat_fid, min_jarak, pt_ujung_asal) if terdekat_fid is not None else None
            )

        # Jaga agar segmen pendek tidak membuat kedua ujung jatuh ke titik Gardu yang sama
        k0 = kandidat_ujung.get(0)
        k1 = kandidat_ujung.get(-1)
        if k0 is not None and k1 is not None:
            same_gardu = (k0[0] == k1[0]) or (
                _jarak_2d(dict_gardu_pt[k0[0]], dict_gardu_pt[k1[0]]) <= 1e-4
            )
            if same_gardu:
                if k0[1] <= k1[1]:
                    kandidat_ujung[-1] = None
                else:
                    kandidat_ujung[0] = None

        for idx_ujung in (0, -1):
            pilihan = kandidat_ujung.get(idx_ujung)
            if pilihan is None:
                continue
            terdekat_fid, min_jarak, pt_ujung_asal = pilihan
            pt_gardu = dict_gardu_pt[terdekat_fid]
            pt_gardu_baru = QgsPointXY(pt_gardu.x(), pt_gardu.y())
            pts_baru[idx_ujung] = pt_gardu_baru
            metode_snap = "GESER"
            ter_snap = True
            id_gardu_terpilih = dict_gardu_id[terdekat_fid]
            jarak_snap_terpilih = min_jarak
            gardu_tersambung.add(terdekat_fid)

            if min_jarak > eps_j and ujung_terjangkar(pt_ujung_asal):
                jangkar_terlepas.append((terdekat_fid, pt_ujung_asal, jtr, jid_val))

        status_str = "SNAPPED" if ter_snap else "UTUH"
        f_baru, geom_baru = _buat_fitur_garis(
            idx_jtr,
            str(jid_val),
            status_str,
            id_gardu_terpilih,
            jarak_snap_terpilih,
            metode_snap,
            pts_baru,
            jtr,
        )
        if f_baru is not None:
            daftar_fitur_baru.append(f_baru)

        if ter_snap:
            hasil.jumlah_snapped += 1
        else:
            hasil.jumlah_utuh += 1

        log_idx = len(hasil.detail_log)
        hasil.detail_log.append({
            "id_jtr": jid_val,
            "status": status_str,
            "id_gardu": id_gardu_terpilih,
            "jarak_m": round(jarak_snap_terpilih, 3),
            "metode": metode_snap,
            "geom_baru": geom_baru,
        })
        entri_jtr.append({
            "feat": f_baru,
            "pts": pts_baru,
            "geom": geom_baru,
            "asal": jtr,
            "kodes_jtr": kodes_jtr,
            "log_idx": log_idx,
        })

    # Indeks spasial JTR hasil Fase 1 untuk Fase 2 & Fase 3
    index_jtr_aktif = QgsSpatialIndex() if QgsSpatialIndex else None
    if index_jtr_aktif is not None:
        for idx_e, item in enumerate(entri_jtr, start=1):
            if item["feat"] is not None:
                f_idx = QgsFeature(item["feat"])
                f_idx.setId(idx_e)
                index_jtr_aktif.addFeature(f_idx)

    def _ada_jtr_menyentuh(pt: Any, tol: float) -> bool:
        if QgsGeometry is None:
            return False
        g_pt = QgsGeometry.fromPointXY(pt)
        if index_jtr_aktif is not None and QgsRectangle is not None:
            kandidat_ids = index_jtr_aktif.intersects(
                QgsRectangle(pt.x() - tol, pt.y() - tol, pt.x() + tol, pt.y() + tol)
            )
            kandidat_list = [entri_jtr[k - 1] for k in kandidat_ids if 1 <= k <= len(entri_jtr)]
        else:
            kandidat_list = entri_jtr
        for item in kandidat_list:
            g_line = item["geom"]
            if g_line is not None and g_line.distance(g_pt) <= (tol + 1e-6):
                return True
        return False

    next_fid = len(daftar_jtr) + 1

    # --- FASE 2: Satu garis penghubung tunggal untuk titik jangkar Tiang/SLTR yang terlepas ---
    jangkar_unik_per_gardu: Dict[Any, List[Tuple[Any, Any, Any]]] = {}
    for g_fid, pt_anchor, fitur_asal, jid_asal in jangkar_terlepas:
        daftar_ada = jangkar_unik_per_gardu.setdefault(g_fid, [])
        if any(_jarak_2d(pt_anchor, p_ada) <= eps_j for p_ada, _, _ in daftar_ada):
            continue
        daftar_ada.append((pt_anchor, fitur_asal, jid_asal))

    for g_fid, daftar_anchor in jangkar_unik_per_gardu.items():
        pt_gardu = dict_gardu_pt.get(g_fid)
        if pt_gardu is None:
            continue
        for pt_anchor, fitur_asal, jid_asal in daftar_anchor:
            if _ada_jtr_menyentuh(pt_anchor, eps_j):
                continue
            jarak_tap = _jarak_2d(pt_gardu, pt_anchor)
            pts_tap = [
                QgsPointXY(pt_gardu.x(), pt_gardu.y()),
                QgsPointXY(pt_anchor.x(), pt_anchor.y()),
            ]
            f_tap, geom_tap = _buat_fitur_garis(
                next_fid,
                str(jid_asal),
                "SNAPPED",
                dict_gardu_id[g_fid],
                jarak_tap,
                "SAMBUNG_TIANG",
                pts_tap,
                fitur_asal,
            )
            next_fid += 1
            if f_tap is not None:
                daftar_fitur_baru.append(f_tap)
            log_idx = len(hasil.detail_log)
            hasil.detail_log.append({
                "id_jtr": jid_asal,
                "status": "SNAPPED",
                "id_gardu": dict_gardu_id[g_fid],
                "jarak_m": round(jarak_tap, 3),
                "metode": "SAMBUNG_TIANG",
                "geom_baru": geom_tap,
            })
            entri_jtr.append({
                "feat": f_tap,
                "pts": pts_tap,
                "geom": geom_tap,
                "asal": fitur_asal,
                "kodes_jtr": _ekstrak_kumpulan_kode_gardu(fitur_asal, jid_asal),
                "log_idx": log_idx,
            })
            if index_jtr_aktif is not None and f_tap is not None:
                f_idx = QgsFeature(f_tap)
                f_idx.setId(len(entri_jtr))
                index_jtr_aktif.addFeature(f_idx)

    # --- FASE 3: Gardu tanpa jalur tersambung & penuntasan jalur terpotong di Gardu ---
    if toleransi_m > 0 and entri_jtr:
        # Bangun Union-Find keterhubungan entri_jtr agar segmen yang berhenti di Gardu
        # otomatis terhubung ke lintasan JTR terdekat setelah Gardu.
        n_entri = len(entri_jtr)
        parent_e = list(range(n_entri))

        def _find_e(x: int) -> int:
            while parent_e[x] != x:
                parent_e[x] = parent_e[parent_e[x]]
                x = parent_e[x]
            return x

        def _union_e(a: int, b: int) -> None:
            ra, rb = _find_e(a), _find_e(b)
            if ra != rb:
                parent_e[rb] = ra

        if QgsGeometry is not None:
            for idx_a in range(n_entri):
                g_a = entri_jtr[idx_a]["geom"]
                if g_a is None:
                    continue
                if index_jtr_aktif is not None and QgsRectangle is not None:
                    bb_a = g_a.boundingBox()
                    bb_a.grow(0.25)
                    kands_a = [k - 1 for k in index_jtr_aktif.intersects(bb_a) if 1 <= k <= n_entri]
                else:
                    kands_a = range(n_entri)
                for idx_b in kands_a:
                    if idx_a < idx_b and entri_jtr[idx_b]["geom"] is not None:
                        if g_a.distance(entri_jtr[idx_b]["geom"]) <= 0.2:
                            _union_e(idx_a, idx_b)

        for g_fid in sorted(dict_gardu_pt.keys(), key=lambda x: str(x)):
            pt_gardu = dict_gardu_pt[g_fid]
            g_pt_g = QgsGeometry.fromPointXY(pt_gardu) if QgsGeometry else None
            comps_di_gardu = set()
            if g_pt_g is not None:
                for idx_e, item_e in enumerate(entri_jtr):
                    if item_e["geom"] is not None and item_e["geom"].distance(g_pt_g) <= (eps_j + 0.1):
                        comps_di_gardu.add(_find_e(idx_e))

            gardu_kosong = (g_fid not in gardu_tersambung) and (not comps_di_gardu)
            tol_tap = toleransi_m if gardu_kosong else min(toleransi_m, 25.0)
            if tol_tap <= 0:
                continue

            if index_jtr_aktif is not None and QgsRectangle is not None:
                bbox_tap = QgsRectangle(
                    pt_gardu.x() - tol_tap,
                    pt_gardu.y() - tol_tap,
                    pt_gardu.x() + tol_tap,
                    pt_gardu.y() + tol_tap,
                )
                kandidat_ids = index_jtr_aktif.intersects(bbox_tap)
                kandidat_entri = [
                    (k - 1, entri_jtr[k - 1])
                    for k in kandidat_ids
                    if 1 <= k <= len(entri_jtr)
                ]
            else:
                kandidat_entri = list(enumerate(entri_jtr))

            best_idx = None
            best_dist = float("inf")
            best_pt_tap = None
            best_next_v = None
            best_cocok_kode = False
            g_kodes = dict_gardu_kode.get(g_fid, frozenset())

            for e_idx, item in kandidat_entri:
                # Jika Gardu sudah terhubung ke suatu komponen, hanya cari komponen lain yang terputus
                if not gardu_kosong and _find_e(e_idx) in comps_di_gardu:
                    continue
                g_line = item["geom"]
                if g_line is None or not hasattr(g_line, "closestSegmentWithContext"):
                    continue
                dist_sq, pt_near, next_v, _ = g_line.closestSegmentWithContext(pt_gardu)
                if dist_sq < 0:
                    continue
                dist = float(dist_sq ** 0.5)
                if dist > (tol_tap + 1e-9):
                    continue
                if not gardu_kosong and dist <= 0.5:
                    continue

                cocok_kode = bool(g_kodes and (g_kodes & item.get("kodes_jtr", frozenset())))
                lebih_dekat = dist < (best_dist - 1e-9)
                seri_jarak = abs(dist - best_dist) <= 1e-9
                menang_tie = seri_jarak and (
                    (cocok_kode and not best_cocok_kode)
                    or (cocok_kode == best_cocok_kode and (best_idx is None or e_idx < best_idx))
                )
                if lebih_dekat or menang_tie:
                    best_idx = e_idx
                    best_dist = dist
                    best_pt_tap = QgsPointXY(pt_near.x(), pt_near.y())
                    best_next_v = int(next_v)
                    best_cocok_kode = cocok_kode

            if best_idx is None or best_pt_tap is None:
                continue

            item_target = entri_jtr[best_idx]
            pts_target = item_target["pts"]
            # Sisipkan vertex tap pada segmen JTR agar T-junction tersambung di graf jaringan
            indeks_sisip = max(1, min(best_next_v, len(pts_target)))
            sudah_ada_vertex = (
                _jarak_2d(pts_target[indeks_sisip - 1], best_pt_tap) <= 1e-4
                or (
                    indeks_sisip < len(pts_target)
                    and _jarak_2d(pts_target[indeks_sisip], best_pt_tap) <= 1e-4
                )
            )
            if not sudah_ada_vertex:
                pts_target.insert(indeks_sisip, QgsPointXY(best_pt_tap.x(), best_pt_tap.y()))
                geom_update = QgsGeometry.fromPolylineXY(pts_target)
                item_target["geom"] = geom_update
                if item_target["feat"] is not None:
                    item_target["feat"].setGeometry(geom_update)
                hasil.detail_log[item_target["log_idx"]]["geom_baru"] = geom_update

            if best_dist > 1e-4:
                gid_str = str(dict_gardu_id[g_fid] or g_fid).strip()
                pts_baru_gardu = [
                    QgsPointXY(pt_gardu.x(), pt_gardu.y()),
                    QgsPointXY(best_pt_tap.x(), best_pt_tap.y()),
                ]
                f_baru_g, geom_baru_g = _buat_fitur_garis(
                    next_fid,
                    f"JTR_BARU_{gid_str}",
                    "SNAPPED",
                    dict_gardu_id[g_fid],
                    best_dist,
                    "GARIS_BARU_GARDU",
                    pts_baru_gardu,
                    item_target["asal"],
                )
                next_fid += 1
                if f_baru_g is not None:
                    daftar_fitur_baru.append(f_baru_g)
                hasil.jumlah_snapped += 1
                hasil.detail_log.append({
                    "id_jtr": f"JTR_BARU_{gid_str}",
                    "status": "SNAPPED",
                    "id_gardu": dict_gardu_id[g_fid],
                    "jarak_m": round(best_dist, 3),
                    "metode": "GARIS_BARU_GARDU",
                    "geom_baru": geom_baru_g,
                })

            gardu_tersambung.add(g_fid)

    if layer_snapped is not None and daftar_fitur_baru:
        tambah_fitur_memori_aman(layer_snapped, daftar_fitur_baru)
        hasil.fitur_hasil = list(layer_snapped.getFeatures())
    else:
        hasil.fitur_hasil = daftar_fitur_baru

    hasil.layer_hasil = layer_snapped
    return hasil


def rapatkan_celah_jtr(
    layer_jtr: Any,
    daftar_gardu: Optional[List[Any]] = None,
    toleransi_rapat_m: float = 12.0,
    snap_langsung_m: float = 3.5,
    toleransi_rapat_kode_m: float = 0.0,
    daftar_referensi_kode: Optional[List[Any]] = None,
) -> int:
    """Menyambungkan celah putus antar segmen JTR langsung di dalam layer `JTR Final`.

    - Ujung bebas JTR yang berjarak <= `snap_langsung_m` langsung digeser menempel
      ke segmen tetangga dan menyisipkan vertex T-junction.
    - Ujung bebas hingga `toleransi_rapat_m` ke komponen terputus disambung langsung.
    - Jika `toleransi_rapat_kode_m > toleransi_rapat_m`, komponen JTR yang memiliki
      kode Gardu cocok (cross-check atribut & spasial) turut disambungkan.
    """
    if (
        layer_jtr is None
        or QgsPointXY is None
        or QgsGeometry is None
        or not hasattr(layer_jtr, "getFeatures")
    ):
        return 0

    entri: List[Dict[str, Any]] = []
    for f in layer_jtr.getFeatures():
        g = f.geometry() if hasattr(f, "geometry") else None
        if g is None or g.isNull() or g.isEmpty():
            continue
        pts_raw = g.asPolyline() if not g.isMultipart() else (g.asMultiPolyline()[0] if g.asMultiPolyline() else [])
        pts = [QgsPointXY(p.x(), p.y()) for p in pts_raw]
        if len(pts) < 2:
            continue
        metode = ""
        if hasattr(f, "fields") and f.fields().indexOf("METODE") != -1:
            metode = str(f["METODE"] or "").upper()
        jid_txt = ""
        if hasattr(f, "fields") and f.fields().indexOf("ID_JTR") != -1:
            jid_txt = str(f["ID_JTR"] or "")
        entri.append({
            "fid": f.id(),
            "feat": f,
            "pts": pts,
            "geom": QgsGeometry.fromPolylineXY(pts),
            "metode": metode,
            "kodes": _ekstrak_kumpulan_kode_gardu(f, jid_txt),
            "diubah": False,
        })

    n = len(entri)
    if n < 2:
        return 0

    if daftar_referensi_kode:
        _perkaya_kode_spasial(entri, daftar_referensi_kode, radius_m=35.0)

    # Titik Gardu sebagai titik jangkar (jangan geser ujung yang menempel Gardu)
    gardu_pts: List[Any] = []
    for fg in (daftar_gardu or []):
        gg = fg.geometry() if hasattr(fg, "geometry") else None
        if gg is None or gg.isNull() or gg.isEmpty():
            continue
        pt_g = gg.asPoint() if not gg.isMultipart() else (gg.asMultiPoint()[0] if gg.asMultiPoint() else None)
        if pt_g is not None:
            gardu_pts.append(pt_g)

    def _di_gardu(pt: Any, tol_g: float = 0.5) -> bool:
        return any(_jarak_2d(pt, pg) <= tol_g for pg in gardu_pts)

    # Union-Find antar segmen yang sudah saling terhubung (berbagi simpul atau jarak <= 0.15m)
    parent = list(range(n))

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(a: int, b: int) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[rb] = ra

    # Hitung koneksi simpul awal (toleransi 0.15m) & bangun indeks spasial
    eps_node = 0.15
    grid_v: Dict[Tuple[int, int], List[Tuple[int, Any]]] = {}
    for idx_e, item in enumerate(entri):
        for pt in item["pts"]:
            gx, gy = int(pt.x() // eps_node), int(pt.y() // eps_node)
            grid_v.setdefault((gx, gy), []).append((idx_e, pt))

    for (gx, gy), bucket in grid_v.items():
        for idx_a, pt_a in bucket:
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for idx_b, pt_b in grid_v.get((gx + dx, gy + dy), ()):
                        if idx_a < idx_b and _jarak_2d(pt_a, pt_b) <= eps_node:
                            _union(idx_a, idx_b)

    idx_sp = QgsSpatialIndex() if QgsSpatialIndex else None
    if idx_sp is not None:
        for i_e, item in enumerate(entri, start=1):
            fi = QgsFeature(i_e)
            fi.setGeometry(item["geom"])
            idx_sp.addFeature(fi)

    def _ujung_terhubung(my_idx: int, pt_u: Any) -> bool:
        if idx_sp is not None and QgsRectangle is not None:
            bb = QgsRectangle(pt_u.x() - 0.2, pt_u.y() - 0.2, pt_u.x() + 0.2, pt_u.y() + 0.2)
            kands = [k - 1 for k in idx_sp.intersects(bb) if 1 <= k <= len(entri)]
        else:
            kands = list(range(len(entri)))
        g_pt = QgsGeometry.fromPointXY(pt_u)
        for k in kands:
            if k == my_idx:
                continue
            if entri[k]["geom"].distance(g_pt) <= 0.15:
                _union(my_idx, k)
                return True
        return False

    tol_rapat = max(float(toleransi_rapat_m), 1.0)
    tol_snap = min(float(snap_langsung_m), tol_rapat)
    fitur_tambahan: List[Any] = []
    jumlah_rapat = 0

    sample_f = entri[0]["feat"]
    fields_lyr = layer_jtr.fields()
    idx_status = fields_lyr.indexOf("STATUS")
    idx_metode = fields_lyr.indexOf("METODE")
    idx_jarak = fields_lyr.indexOf("JARAK_M")
    idx_id_jtr = fields_lyr.indexOf("ID_JTR")

    for i_e in range(n):
        item_i = entri[i_e]
        if item_i["metode"] in ("SAMBUNG_TIANG", "GARIS_BARU_GARDU"):
            continue
        for pos_idx in (0, -1):
            pts_i = item_i["pts"]
            pt_u = pts_i[pos_idx]
            pt_lawan = pts_i[-1 if pos_idx == 0 else 0]
            if _di_gardu(pt_u) or _ujung_terhubung(i_e, pt_u):
                continue

            if idx_sp is not None and QgsRectangle is not None:
                bb = QgsRectangle(
                    pt_u.x() - tol_rapat, pt_u.y() - tol_rapat,
                    pt_u.x() + tol_rapat, pt_u.y() + tol_rapat,
                )
                kands = [k - 1 for k in idx_sp.intersects(bb) if 1 <= k <= len(entri)]
            else:
                kands = list(range(len(entri)))

            best_j = None
            best_d = float("inf")
            best_tap = None
            best_nv = 1

            for j_e in kands:
                if j_e == i_e:
                    continue
                d_sq, p_near, nv, _ = entri[j_e]["geom"].closestSegmentWithContext(pt_u)
                if d_sq < 0:
                    continue
                d = float(d_sq ** 0.5)
                if d <= (tol_rapat + 1e-6) and d < best_d:
                    best_d = d
                    best_j = j_e
                    best_tap = QgsPointXY(p_near.x(), p_near.y())
                    best_nv = int(nv)

            if best_j is None or best_tap is None or best_d <= 0.15:
                continue

            item_j = entri[best_j]
            pts_j = item_j["pts"]
            sisip_j = max(1, min(best_nv, len(pts_j)))

            def _sisip_di_target():
                sudah = (
                    _jarak_2d(pts_j[sisip_j - 1], best_tap) <= 1e-4
                    or (sisip_j < len(pts_j) and _jarak_2d(pts_j[sisip_j], best_tap) <= 1e-4)
                )
                if not sudah:
                    pts_j.insert(sisip_j, QgsPointXY(best_tap.x(), best_tap.y()))
                    item_j["geom"] = QgsGeometry.fromPolylineXY(pts_j)
                    item_j["diubah"] = True

            # Celah sempit (<= 3.5 m): sambung tanpa memiringkan badan segmen utama
            if best_d <= tol_snap and _jarak_2d(pt_lawan, best_tap) > 0.5:
                if best_d <= 0.35:
                    pts_i[pos_idx] = QgsPointXY(best_tap.x(), best_tap.y())
                elif pos_idx == 0:
                    pts_i.insert(0, QgsPointXY(best_tap.x(), best_tap.y()))
                else:
                    pts_i.append(QgsPointXY(best_tap.x(), best_tap.y()))
                item_i["geom"] = QgsGeometry.fromPolylineXY(pts_i)
                item_i["diubah"] = True
                _sisip_di_target()
                _union(i_e, best_j)
                jumlah_rapat += 1
            # Celah agak lebar (<= 12 m) pada komponen JTR yang terputus: sambung garis langsung di JTR Final
            elif _find(i_e) != _find(best_j) and QgsFeature is not None:
                nf = QgsFeature(fields_lyr)
                nf.setGeometry(QgsGeometry.fromPolylineXY([
                    QgsPointXY(pt_u.x(), pt_u.y()),
                    QgsPointXY(best_tap.x(), best_tap.y()),
                ]))
                attrs = list(item_i["feat"].attributes()) if hasattr(item_i["feat"], "attributes") else [None] * fields_lyr.count()
                if len(attrs) < fields_lyr.count():
                    attrs.extend([None] * (fields_lyr.count() - len(attrs)))
                if idx_status != -1:
                    attrs[idx_status] = "SNAPPED"
                if idx_metode != -1:
                    attrs[idx_metode] = "SAMBUNG_JTR"
                if idx_jarak != -1:
                    attrs[idx_jarak] = round(best_d, 3)
                if idx_id_jtr != -1:
                    attrs[idx_id_jtr] = f"JTR_SAMBUNG_{jumlah_rapat + 1}"
                nf.setAttributes(attrs[:fields_lyr.count()])
                fitur_tambahan.append(nf)
                _sisip_di_target()
                _union(i_e, best_j)
                jumlah_rapat += 1

    if float(toleransi_rapat_kode_m) > tol_rapat and QgsFeature is not None:
        tol_kode_jtr = float(toleransi_rapat_kode_m)
        comp_members: Dict[int, List[int]] = {}
        comp_kodes: Dict[int, set] = {}
        for idx_c in range(n):
            rc = _find(idx_c)
            comp_members.setdefault(rc, []).append(idx_c)
            comp_kodes.setdefault(rc, set()).update(entri[idx_c]["kodes"])

        kode_to_comps: Dict[str, List[int]] = {}
        for rc, ks in comp_kodes.items():
            for kd in ks:
                kode_to_comps.setdefault(kd, []).append(rc)

        pasangan_kandidat: List[Tuple[float, int, int, Any, Any, int]] = []
        pasangan_dicek = set()
        for kd, comps in kode_to_comps.items():
            if len(comps) < 2:
                continue
            for ca_idx in range(len(comps)):
                for cb_idx in range(ca_idx + 1, len(comps)):
                    ra, rb = comps[ca_idx], comps[cb_idx]
                    key_p = (min(ra, rb), max(ra, rb))
                    if key_p in pasangan_dicek:
                        continue
                    pasangan_dicek.add(key_p)
                    best_p = None
                    for src_c, tgt_c in ((ra, rb), (rb, ra)):
                        for i_src in comp_members[src_c]:
                            for pos_s in (0, -1):
                                pt_s = entri[i_src]["pts"][pos_s]
                                for j_tgt in comp_members[tgt_c]:
                                    d_sq, p_near, nv, _ = entri[j_tgt]["geom"].closestSegmentWithContext(pt_s)
                                    if d_sq < 0:
                                        continue
                                    d = float(d_sq ** 0.5)
                                    if 0.15 < d <= tol_kode_jtr:
                                        if best_p is None or d < best_p[0]:
                                            best_p = (
                                                d, i_src, j_tgt,
                                                QgsPointXY(pt_s.x(), pt_s.y()),
                                                QgsPointXY(p_near.x(), p_near.y()),
                                                int(nv),
                                            )
                    if best_p is not None:
                        pasangan_kandidat.append(best_p)

        pasangan_kandidat.sort(key=lambda x: x[0])
        for d, i_src, j_tgt, pt_s, pt_tap, nv in pasangan_kandidat:
            if _find(i_src) == _find(j_tgt):
                continue
            item_tgt = entri[j_tgt]
            pts_tgt = item_tgt["pts"]
            sisip_t = max(1, min(nv, len(pts_tgt)))
            sudah = (
                _jarak_2d(pts_tgt[sisip_t - 1], pt_tap) <= 1e-4
                or (sisip_t < len(pts_tgt) and _jarak_2d(pts_tgt[sisip_t], pt_tap) <= 1e-4)
            )
            if not sudah:
                pts_tgt.insert(sisip_t, QgsPointXY(pt_tap.x(), pt_tap.y()))
                item_tgt["geom"] = QgsGeometry.fromPolylineXY(pts_tgt)
                item_tgt["diubah"] = True

            nf = QgsFeature(fields_lyr)
            nf.setGeometry(QgsGeometry.fromPolylineXY([
                QgsPointXY(pt_s.x(), pt_s.y()),
                QgsPointXY(pt_tap.x(), pt_tap.y()),
            ]))
            attrs = list(entri[i_src]["feat"].attributes()) if hasattr(entri[i_src]["feat"], "attributes") else [None] * fields_lyr.count()
            if len(attrs) < fields_lyr.count():
                attrs.extend([None] * (fields_lyr.count() - len(attrs)))
            if idx_status != -1:
                attrs[idx_status] = "SNAPPED"
            if idx_metode != -1:
                attrs[idx_metode] = "SAMBUNG_JTR_KODE"
            if idx_jarak != -1:
                attrs[idx_jarak] = round(d, 3)
            if idx_id_jtr != -1:
                attrs[idx_id_jtr] = f"JTR_SAMBUNG_KODE_{jumlah_rapat + 1}"
            nf.setAttributes(attrs[:fields_lyr.count()])
            fitur_tambahan.append(nf)
            _union(i_src, j_tgt)
            jumlah_rapat += 1

    perubahan_geom = {item["fid"]: item["geom"] for item in entri if item["diubah"]}
    if perubahan_geom:
        layer_jtr.dataProvider().changeGeometryValues(perubahan_geom)
    if fitur_tambahan:
        tambah_fitur_memori_aman(layer_jtr, fitur_tambahan)

    return jumlah_rapat


def sambung_komponen_jauh_ke_gardu(
    layer_jtr: Any,
    daftar_gardu: Optional[List[Any]] = None,
    field_id_gardu: Optional[str] = None,
    toleransi_jauh_m: float = 150.0,
    toleransi_jauh_kode_m: float = 300.0,
    daftar_tiang: Optional[List[Any]] = None,
    daftar_app: Optional[List[Any]] = None,
) -> int:
    """Menyambungkan Gardu tanpa jalur JTR atau komponen JTR terisolasi yang jaraknya jauh.

    Tahap penyelamatan ini memadukan pencocokan kode Gardu lintas skema + cross-check
    spasial dari Tiang/APP di sekitar serta merutekan melewati Tiang TR perantara
    pada koridor garis apabila tersedia.
    """
    if (
        layer_jtr is None
        or not daftar_gardu
        or QgsPointXY is None
        or QgsGeometry is None
        or not hasattr(layer_jtr, "getFeatures")
    ):
        return 0

    entri: List[Dict[str, Any]] = []
    for f in layer_jtr.getFeatures():
        g = f.geometry() if hasattr(f, "geometry") else None
        if g is None or g.isNull() or g.isEmpty():
            continue
        pts_raw = g.asPolyline() if not g.isMultipart() else (g.asMultiPolyline()[0] if g.asMultiPolyline() else [])
        pts = [QgsPointXY(p.x(), p.y()) for p in pts_raw]
        if len(pts) < 2:
            continue
        jid_txt = ""
        if hasattr(f, "fields") and f.fields().indexOf("ID_JTR") != -1:
            jid_txt = str(f["ID_JTR"] or "")
        entri.append({
            "fid": f.id(),
            "feat": f,
            "pts": pts,
            "geom": QgsGeometry.fromPolylineXY(pts),
            "kodes": _ekstrak_kumpulan_kode_gardu(f, jid_txt),
            "diubah": False,
        })

    n_seg = len(entri)
    if n_seg == 0:
        return 0

    gardu_info: List[Dict[str, Any]] = []
    for g_idx, fg in enumerate(daftar_gardu, start=1):
        gg = fg.geometry() if hasattr(fg, "geometry") else None
        if gg is None or gg.isNull() or gg.isEmpty():
            continue
        pt_g = gg.asPoint() if not gg.isMultipart() else (gg.asMultiPoint()[0] if gg.asMultiPoint() else None)
        if pt_g is None:
            continue
        gid = ambil_nilai_id(fg, field_id_gardu, jenis="GARDU")
        pt_q = QgsPointXY(pt_g.x(), pt_g.y())
        gardu_info.append({
            "id": gid or f"G-{g_idx}",
            "pt": pt_q,
            "geom": QgsGeometry.fromPointXY(pt_q),
            "kodes": _ekstrak_kumpulan_kode_gardu(fg, gid),
        })

    if not gardu_info:
        return 0

    ref_spasial = list(daftar_tiang or []) + list(daftar_app or [])
    if ref_spasial:
        _perkaya_kode_spasial(entri, ref_spasial, radius_m=35.0)
        _perkaya_kode_spasial(gardu_info, ref_spasial, radius_m=35.0)

    tiang_pts: List[Any] = []
    for ft in (daftar_tiang or []):
        gt = ft.geometry() if hasattr(ft, "geometry") else None
        if gt is None or gt.isNull() or gt.isEmpty():
            continue
        pt_t = gt.asPoint() if not gt.isMultipart() else (gt.asMultiPoint()[0] if gt.asMultiPoint() else None)
        if pt_t is not None:
            tiang_pts.append(QgsPointXY(pt_t.x(), pt_t.y()))

    idx_seg = QgsSpatialIndex() if QgsSpatialIndex else None
    if idx_seg is not None:
        for i_e, item in enumerate(entri, start=1):
            fi = QgsFeature(i_e)
            fi.setGeometry(item["geom"])
            idx_seg.addFeature(fi)

    # Union-Find komponen JTR (toleransi sentuh 0.25m)
    parent = list(range(n_seg))

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(a: int, b: int) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[rb] = ra

    for i_e in range(n_seg):
        gi = entri[i_e]["geom"]
        if idx_seg is not None and QgsRectangle is not None:
            bb = gi.boundingBox()
            bb.grow(0.3)
            kands = [k - 1 for k in idx_seg.intersects(bb) if 1 <= k <= n_seg]
        else:
            kands = range(n_seg)
        for j_e in kands:
            if i_e < j_e and gi.distance(entri[j_e]["geom"]) <= 0.25:
                _union(i_e, j_e)

    gardu_punya_jtr = [False] * len(gardu_info)
    comp_punya_gardu = set()
    for gi_idx, ginfo in enumerate(gardu_info):
        gpt = ginfo["geom"]
        if idx_seg is not None and QgsRectangle is not None:
            bb = gpt.boundingBox()
            bb.grow(0.55)
            kands = [k - 1 for k in idx_seg.intersects(bb) if 1 <= k <= n_seg]
        else:
            kands = range(n_seg)
        for s_idx in kands:
            if entri[s_idx]["geom"].distance(gpt) <= 0.5:
                gardu_punya_jtr[gi_idx] = True
                comp_punya_gardu.add(_find(s_idx))

    tol_umum = max(float(toleransi_jauh_m), 0.0)
    tol_kode = max(float(toleransi_jauh_kode_m), tol_umum)
    fields_lyr = layer_jtr.fields()
    idx_status = fields_lyr.indexOf("STATUS")
    idx_metode = fields_lyr.indexOf("METODE")
    idx_jarak = fields_lyr.indexOf("JARAK_M")
    idx_id_jtr = fields_lyr.indexOf("ID_JTR")
    idx_id_gardu = fields_lyr.indexOf("ID_GARDU")

    fitur_tambahan: List[Any] = []
    jumlah_tersambung = 0

    def _rute_via_tiang_koridor(pt_awal: Any, pt_akhir: Any, dist_lurus: float) -> List[Any]:
        if dist_lurus <= 25.0 or not tiang_pts:
            return [QgsPointXY(pt_awal.x(), pt_awal.y()), QgsPointXY(pt_akhir.x(), pt_akhir.y())]
        vx, vy = pt_akhir.x() - pt_awal.x(), pt_akhir.y() - pt_awal.y()
        panjang_seg = (vx * vx + vy * vy) ** 0.5
        if panjang_seg <= 1e-6:
            return [QgsPointXY(pt_awal.x(), pt_awal.y()), QgsPointXY(pt_akhir.x(), pt_akhir.y())]
        ux, uy = vx / panjang_seg, vy / panjang_seg
        kandidat_t: List[Tuple[float, Any]] = []
        for pt_t in tiang_pts:
            dx, dy = pt_t.x() - pt_awal.x(), pt_t.y() - pt_awal.y()
            proj = dx * ux + dy * uy
            if proj <= 2.0 or proj >= (panjang_seg - 2.0):
                continue
            perp = abs(dx * uy - dy * ux)
            if perp <= 12.0:
                kandidat_t.append((proj, pt_t))
        kandidat_t.sort(key=lambda x: x[0])
        pts_out = [QgsPointXY(pt_awal.x(), pt_awal.y())]
        last_pt = pts_out[0]
        for _, pt_t in kandidat_t:
            step = _jarak_2d(last_pt, pt_t)
            if 1.0 <= step <= 100.0 and _jarak_2d(pt_t, pt_akhir) < _jarak_2d(last_pt, pt_akhir):
                pts_out.append(QgsPointXY(pt_t.x(), pt_t.y()))
                last_pt = pts_out[-1]
        pts_out.append(QgsPointXY(pt_akhir.x(), pt_akhir.y()))
        return pts_out

    def _tambah_tap_jauh(s_idx: int, g_idx: int, pt_tap: Any, next_v: int, dist_m: float, prefix_id: str) -> None:
        nonlocal jumlah_tersambung
        item_t = entri[s_idx]
        pts_t = item_t["pts"]
        sisip = max(1, min(int(next_v), len(pts_t)))
        sudah = (
            _jarak_2d(pts_t[sisip - 1], pt_tap) <= 1e-4
            or (sisip < len(pts_t) and _jarak_2d(pts_t[sisip], pt_tap) <= 1e-4)
        )
        if not sudah:
            pts_t.insert(sisip, QgsPointXY(pt_tap.x(), pt_tap.y()))
            item_t["geom"] = QgsGeometry.fromPolylineXY(pts_t)
            item_t["diubah"] = True

        pt_gardu = gardu_info[g_idx]["pt"]
        pts_jalur = _rute_via_tiang_koridor(pt_gardu, pt_tap, dist_m)
        geom_jalur = QgsGeometry.fromPolylineXY(pts_jalur)
        panjang_jalur = float(geom_jalur.length()) if geom_jalur is not None else dist_m
        nf = QgsFeature(fields_lyr)
        nf.setGeometry(geom_jalur)
        attrs = list(item_t["feat"].attributes()) if hasattr(item_t["feat"], "attributes") else [None] * fields_lyr.count()
        if len(attrs) < fields_lyr.count():
            attrs.extend([None] * (fields_lyr.count() - len(attrs)))
        if idx_status != -1:
            attrs[idx_status] = "SNAPPED"
        if idx_metode != -1:
            attrs[idx_metode] = "GARIS_JAUH_GARDU"
        if idx_jarak != -1:
            attrs[idx_jarak] = round(panjang_jalur, 3)
        if idx_id_jtr != -1:
            attrs[idx_id_jtr] = f"{prefix_id}_{gardu_info[g_idx]['id']}"
        if idx_id_gardu != -1:
            attrs[idx_id_gardu] = str(gardu_info[g_idx]["id"])
        nf.setAttributes(attrs[:fields_lyr.count()])
        fitur_tambahan.append(nf)
        gardu_punya_jtr[g_idx] = True
        comp_punya_gardu.add(_find(s_idx))
        jumlah_tersambung += 1

    # Tahap A: Gardu yang sama sekali belum punya jalur JTR
    for gi_idx, ginfo in enumerate(gardu_info):
        if gardu_punya_jtr[gi_idx]:
            continue
        pt_g = ginfo["pt"]
        g_kodes = ginfo["kodes"]
        if idx_seg is not None and QgsRectangle is not None:
            bb = QgsRectangle(pt_g.x() - tol_kode, pt_g.y() - tol_kode, pt_g.x() + tol_kode, pt_g.y() + tol_kode)
            kands = [k - 1 for k in idx_seg.intersects(bb) if 1 <= k <= n_seg]
        else:
            kands = list(range(n_seg))

        best_umum = None
        best_kode = None
        for s_idx in kands:
            d_sq, p_near, nv, _ = entri[s_idx]["geom"].closestSegmentWithContext(pt_g)
            if d_sq < 0:
                continue
            d = float(d_sq ** 0.5)
            cocok = bool(g_kodes and (g_kodes & entri[s_idx]["kodes"]))
            if cocok and d <= tol_kode:
                if best_kode is None or d < best_kode[0]:
                    best_kode = (d, s_idx, QgsPointXY(p_near.x(), p_near.y()), int(nv))
            if d <= tol_umum:
                if best_umum is None or d < best_umum[0]:
                    best_umum = (d, s_idx, QgsPointXY(p_near.x(), p_near.y()), int(nv))

        pilihan = best_kode or best_umum
        if pilihan is not None:
            d, s_idx, pt_tap, nv = pilihan
            _tambah_tap_jauh(s_idx, gi_idx, pt_tap, nv, d, "JTR_JAUH")

    # Tahap B: Komponen JTR terisolasi yang belum menyentuh Gardu manapun
    comp_members: Dict[int, List[int]] = {}
    for s_idx in range(n_seg):
        comp_members.setdefault(_find(s_idx), []).append(s_idx)

    for root_id, members in comp_members.items():
        if root_id in comp_punya_gardu:
            continue
        best_kode = None
        best_umum = None
        for gi_idx, ginfo in enumerate(gardu_info):
            pt_g = ginfo["pt"]
            g_kodes = ginfo["kodes"]
            for s_idx in members:
                d_sq, p_near, nv, _ = entri[s_idx]["geom"].closestSegmentWithContext(pt_g)
                if d_sq < 0:
                    continue
                d = float(d_sq ** 0.5)
                cocok = bool(g_kodes and (g_kodes & entri[s_idx]["kodes"]))
                if cocok and d <= tol_kode:
                    if best_kode is None or d < best_kode[0]:
                        best_kode = (d, s_idx, gi_idx, QgsPointXY(p_near.x(), p_near.y()), int(nv))
                if d <= tol_umum:
                    if best_umum is None or d < best_umum[0]:
                        best_umum = (d, s_idx, gi_idx, QgsPointXY(p_near.x(), p_near.y()), int(nv))

        pilihan = best_kode or best_umum
        if pilihan is not None:
            d, s_idx, gi_idx, pt_tap, nv = pilihan
            _tambah_tap_jauh(s_idx, gi_idx, pt_tap, nv, d, "JTR_KOMP_JAUH")

    perubahan_geom = {item["fid"]: item["geom"] for item in entri if item["diubah"]}
    if perubahan_geom:
        layer_jtr.dataProvider().changeGeometryValues(perubahan_geom)
    if fitur_tambahan:
        tambah_fitur_memori_aman(layer_jtr, fitur_tambahan)

    return jumlah_tersambung


