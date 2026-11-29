"""Modul kecerdasan kawasan spasial (Gardu + SLTR + APP) untuk GeoConnect-AI.

Menentukan kawasan layanan fisik berdasarkan himpunan Gardu, SLTR, dan APP (bukan
hanya label atribut kode), menyaring JTR/Tiang nyasar di luar kawasan, mengambil
JTR/Tiang dari layer MASTER di kawasan fisik yang sama bila data per-grup keliru
atau kosong, serta merekonstruksi JTR dari struktur Gardu + SLTR + Tiang + APP
apabila layer MASTER tidak tersedia.
"""

import math
from typing import Any, Dict, List, Optional, Tuple

try:
    from qgis.core import (
        QgsFeature,
        QgsFeatureRequest,
        QgsFields,
        QgsGeometry,
        QgsPointXY,
        QgsProject,
        QgsRectangle,
        QgsSpatialIndex,
    )
except ImportError:
    QgsFeature = None
    QgsFeatureRequest = None
    QgsFields = None
    QgsGeometry = None
    QgsPointXY = None
    QgsProject = None
    QgsRectangle = None
    QgsSpatialIndex = None

from .crs_utils import buat_transformasi, pastikan_crs_layer
from .validator import ambil_nilai_id, buat_field_qgis


def _jarak_2d(p1: Any, p2: Any) -> float:
    if hasattr(p1, "distance"):
        return float(p1.distance(p2))
    return float(math.hypot(p1.x() - p2.x(), p1.y() - p2.y()))


def _ekstrak_titik_point(geom: Any) -> Optional[Any]:
    if geom is None or geom.isNull() or geom.isEmpty():
        return None
    try:
        if hasattr(geom, "isMultipart") and geom.isMultipart():
            pts = geom.asMultiPoint()
            return QgsPointXY(pts[0].x(), pts[0].y()) if (pts and QgsPointXY) else (pts[0] if pts else None)
        if hasattr(geom, "asPoint"):
            pt = geom.asPoint()
            return QgsPointXY(pt.x(), pt.y()) if QgsPointXY else pt
    except Exception:
        return None
    return None


def _ekstrak_polyline(geom: Any) -> List[Any]:
    if geom is None or geom.isNull() or geom.isEmpty():
        return []
    pts: List[Any] = []
    try:
        if hasattr(geom, "isMultipart") and geom.isMultipart():
            multi = geom.asMultiPolyline() if hasattr(geom, "asMultiPolyline") else []
            if multi and len(multi) > 0:
                pts = list(multi[0])
        elif hasattr(geom, "asPolyline"):
            pts = list(geom.asPolyline())
    except Exception:
        pts = []
    if (not pts or len(pts) < 2) and hasattr(geom, "asMultiPolyline"):
        try:
            multi = geom.asMultiPolyline()
            if multi and len(multi) > 0:
                pts = list(multi[0])
        except Exception:
            pts = []
    return pts


class KawasanLayanan:
    """Representasi spasial kawasan layanan fisik (Gardu + APP + SLTR)."""

    def __init__(self, index: Any, geoms: Dict[int, Any], bbox: Any):
        self.index = index
        self.geoms = geoms
        self.bbox = bbox

    def jarak_ke_kawasan(self, geom: Any) -> float:
        """Menghitung jarak terpendek (meter) dari geometri ke anchor kawasan."""
        if geom is None or geom.isNull() or geom.isEmpty() or not self.geoms:
            return float("inf")
        if self.index is not None and QgsRectangle is not None:
            b = geom.boundingBox()
            for grow_m in (150.0, 450.0):
                bb = QgsRectangle(b)
                bb.grow(grow_m)
                kands = self.index.intersects(bb)
                if kands:
                    return min(geom.distance(self.geoms[k]) for k in kands if k in self.geoms)
            pt_ref = geom.boundingBox().center()
            kands = self.index.nearestNeighbor(pt_ref, 5)
            if kands:
                return min(geom.distance(self.geoms[k]) for k in kands if k in self.geoms)
        return min(geom.distance(g_ref) for g_ref in self.geoms.values())


def bangun_geometri_kawasan(
    fitur_gardu: List[Any],
    fitur_app: List[Any],
    fitur_sltr: Optional[List[Any]] = None,
    radius_koheren_gardu_m: float = 800.0,
) -> Optional[KawasanLayanan]:
    """Membangun model kawasan layanan fisik dari Gardu, APP, dan SLTR."""
    if QgsGeometry is None or QgsSpatialIndex is None or QgsRectangle is None:
        return None

    gardu_geoms: List[Any] = []
    for fg in fitur_gardu or []:
        gg = fg.geometry() if hasattr(fg, "geometry") else None
        if gg is not None and not gg.isNull() and not gg.isEmpty():
            gardu_geoms.append(QgsGeometry(gg))

    app_geoms_raw: List[Any] = []
    for fa in fitur_app or []:
        ga = fa.geometry() if hasattr(fa, "geometry") else None
        if ga is not None and not ga.isNull() and not ga.isEmpty():
            app_geoms_raw.append(QgsGeometry(ga))

    app_geoms = app_geoms_raw
    if 1 <= len(gardu_geoms) <= 5 and len(app_geoms_raw) >= 4:
        app_dalam = [
            ga for ga in app_geoms_raw
            if min(ga.distance(gg) for gg in gardu_geoms) <= radius_koheren_gardu_m
        ]
        if len(app_dalam) >= 0.5 * len(app_geoms_raw):
            app_geoms = app_dalam

    ga_anchor = gardu_geoms + app_geoms
    sltr_geoms: List[Any] = []
    if fitur_sltr:
        idx_ga = QgsSpatialIndex()
        ga_map: Dict[int, Any] = {}
        for i, g_a in enumerate(ga_anchor, start=1):
            ga_map[i] = g_a
            f_i = QgsFeature(i)
            f_i.setGeometry(g_a)
            idx_ga.addFeature(f_i)

        for fs in fitur_sltr:
            gs = fs.geometry() if hasattr(fs, "geometry") else None
            if gs is None or gs.isNull() or gs.isEmpty():
                continue
            if not ga_map:
                sltr_geoms.append(QgsGeometry(gs))
                continue
            bb = QgsRectangle(gs.boundingBox())
            bb.grow(120.0)
            kands = idx_ga.intersects(bb)
            if any(gs.distance(ga_map[k]) <= 120.0 for k in kands if k in ga_map):
                sltr_geoms.append(QgsGeometry(gs))

    semua_anchor = gardu_geoms + app_geoms + sltr_geoms
    if not semua_anchor:
        return None

    idx_k = QgsSpatialIndex()
    geom_map: Dict[int, Any] = {}
    bbox = QgsRectangle()
    bbox.setNull()
    for i, ga in enumerate(semua_anchor, start=1):
        geom_map[i] = ga
        fi = QgsFeature(i)
        fi.setGeometry(ga)
        idx_k.addFeature(fi)
        b = ga.boundingBox()
        if not b.isNull():
            if bbox.isNull():
                bbox = QgsRectangle(b)
            else:
                bbox.combineExtentWith(b)

    return KawasanLayanan(idx_k, geom_map, bbox)


def _potong_polyline_batas_kawasan(
    fitur: Any,
    geom: Any,
    kawasan: KawasanLayanan,
    batas_potong_vertex_m: float = 95.0,
) -> Any:
    """Memotong ekor segmen JTR yang keluar terlalu jauh dari batas kawasan fisik."""
    pts = _ekstrak_polyline(geom)
    if len(pts) < 3 or QgsGeometry is None or QgsPointXY is None:
        return fitur

    dists = [
        kawasan.jarak_ke_kawasan(QgsGeometry.fromPointXY(QgsPointXY(p.x(), p.y())))
        for p in pts
    ]
    if min(dists) > 45.0 or max(dists) <= batas_potong_vertex_m:
        return fitur

    in_idx = [idx for idx, dv in enumerate(dists) if dv <= batas_potong_vertex_m]
    pts_sub: List[Any] = []
    if len(in_idx) >= 2:
        pts_sub = [QgsPointXY(p.x(), p.y()) for p in pts[in_idx[0] : in_idx[-1] + 1]]
    elif len(in_idx) == 1:
        pos = in_idx[0]
        tetangga = []
        if pos > 0:
            tetangga.append((dists[pos - 1], pos - 1))
        if pos + 1 < len(pts):
            tetangga.append((dists[pos + 1], pos + 1))
        if tetangga:
            tetangga.sort(key=lambda x: x[0])
            b_idx = tetangga[0][1]
            lo, hi = min(pos, b_idx), max(pos, b_idx)
            pts_sub = [QgsPointXY(p.x(), p.y()) for p in pts[lo : hi + 1]]

    if len(pts_sub) >= 2:
        g_sub = QgsGeometry.fromPolylineXY(pts_sub)
        if g_sub is not None and not g_sub.isEmpty() and g_sub.length() >= 5.0:
            f_baru = QgsFeature(fitur)
            f_baru.setGeometry(g_sub)
            return f_baru
    return fitur


def saring_fitur_kawasan(
    daftar_jtr: List[Any],
    daftar_tiang: List[Any],
    kawasan: Optional[KawasanLayanan],
    batas_jtr_m: float = 130.0,
    batas_potong_vertex_m: float = 95.0,
    batas_tiang_m: float = 130.0,
) -> Tuple[List[Any], List[Any], int, int]:
    """Menyaring JTR & Tiang nyasar di luar kawasan serta memotong ekor lintas batas."""
    if kawasan is None:
        return list(daftar_jtr), list(daftar_tiang), 0, 0

    jtr_dalam: List[Any] = []
    jtr_dibuang = 0
    for f_j in daftar_jtr:
        g = f_j.geometry() if hasattr(f_j, "geometry") else None
        if g is None or g.isNull() or g.isEmpty():
            continue
        if kawasan.jarak_ke_kawasan(g) > batas_jtr_m:
            jtr_dibuang += 1
            continue
        jtr_dalam.append(
            _potong_polyline_batas_kawasan(f_j, g, kawasan, batas_potong_vertex_m=batas_potong_vertex_m)
        )

    tiang_dalam: List[Any] = []
    tiang_dibuang = 0
    for f_t in daftar_tiang:
        gt = f_t.geometry() if hasattr(f_t, "geometry") else None
        if gt is None or gt.isNull() or gt.isEmpty():
            continue
        if kawasan.jarak_ke_kawasan(gt) > batas_tiang_m:
            tiang_dibuang += 1
            continue
        tiang_dalam.append(f_t)

    return jtr_dalam, tiang_dalam, jtr_dibuang, tiang_dibuang


def _kunci_geom_garis(geom: Any) -> Optional[Tuple[Any, Any, Any]]:
    pts = _ekstrak_polyline(geom)
    if len(pts) < 2:
        return None
    p0, p1 = pts[0], pts[-1]
    bb_mid = geom.boundingBox().center()
    return (p0, p1, bb_mid)


def _sudah_ada_garis(kunci: Tuple[Any, Any, Any], daftar_kunci: List[Tuple[Any, Any, Any]]) -> bool:
    p0, p1, mid = kunci
    for q0, q1, qmid in daftar_kunci:
        if _jarak_2d(mid, qmid) <= 0.5:
            if (_jarak_2d(p0, q0) <= 0.5 and _jarak_2d(p1, q1) <= 0.5) or (
                _jarak_2d(p0, q1) <= 0.5 and _jarak_2d(p1, q0) <= 0.5
            ):
                return True
    return False


def ambil_jtr_dan_tiang_kawasan_dari_master(
    fitur_jtr: List[Any],
    fitur_tiang: List[Any],
    fitur_gardu: List[Any],
    kawasan: Optional[KawasanLayanan],
    crs_kerja: Any,
    layer_jtr_pilihan: Optional[Any] = None,
    layer_tiang_pilihan: Optional[Any] = None,
) -> Tuple[List[Any], List[Any], int, int]:
    """Mengambil JTR & Tiang dari layer MASTER pada kawasan fisik bila data grup kosong/melenceng."""
    if QgsProject is None or kawasan is None or kawasan.bbox is None or kawasan.bbox.isNull():
        return list(fitur_jtr), list(fitur_tiang), 0, 0

    perlu_master_jtr = len(fitur_jtr) == 0
    if not perlu_master_jtr and fitur_gardu:
        min_d = float("inf")
        for fg in fitur_gardu:
            gg = fg.geometry() if hasattr(fg, "geometry") else None
            if gg is None or gg.isNull() or gg.isEmpty():
                continue
            for fj in fitur_jtr:
                gj = fj.geometry() if hasattr(fj, "geometry") else None
                if gj is not None and not gj.isNull() and not gj.isEmpty():
                    d = gg.distance(gj)
                    if d < min_d:
                        min_d = d
        if min_d > 60.0:
            perlu_master_jtr = True

    nama_hasil = {
        "sltr usulan", "sltr berantai usulan", "sltr terbaru", "sltr final",
        "penyambungan dangling", "jtr snapping", "jtr terbaru", "jtr final",
        "jtr & sltr terpadu", "app anomali", "tiang tr", "gardu distribusi",
    }

    fitur_jtr_out = list(fitur_jtr)
    fitur_tiang_out = list(fitur_tiang)
    jml_jtr_master = 0
    jml_tiang_master = 0

    def _query_rect_aman(lyr: Any, bb_kerja: Any, grow_m: float) -> List[Any]:
        crs_src = pastikan_crs_layer(lyr)
        bb_utm = QgsRectangle(bb_kerja)
        bb_utm.grow(grow_m)
        bb_src = QgsRectangle(bb_utm)
        try:
            t_balik = buat_transformasi(crs_kerja, crs_src)
            if t_balik is not None:
                bb_src = t_balik.transformBoundingBox(bb_utm)
        except Exception:
            pass
        hasil_raw: List[Any] = []
        if QgsFeatureRequest is not None:
            hasil_raw = list(lyr.getFeatures(QgsFeatureRequest().setFilterRect(bb_src)))
            if not hasil_raw and next(lyr.getFeatures(), None) is not None:
                hasil_raw = [
                    f for f in lyr.getFeatures()
                    if f.geometry() and not f.geometry().isNull() and f.geometry().boundingBox().intersects(bb_src)
                ]
        else:
            hasil_raw = list(lyr.getFeatures())
        t_ke_kerja = buat_transformasi(crs_src, crs_kerja)
        hasil_tx: List[Any] = []
        for f in hasil_raw:
            g = f.geometry() if hasattr(f, "geometry") else None
            if g is None or g.isNull() or g.isEmpty():
                continue
            gc = QgsGeometry(g)
            if t_ke_kerja is not None:
                gc.transform(t_ke_kerja)
            fc = QgsFeature(f)
            fc.setGeometry(gc)
            hasil_tx.append(fc)
        return hasil_tx

    all_layers = list(QgsProject.instance().mapLayers().values())

    if perlu_master_jtr:
        kunci_eksisting = [k for f in fitur_jtr_out if (k := _kunci_geom_garis(f.geometry())) is not None]
        kandidat_jtr = []
        for lyr in all_layers:
            if lyr == layer_jtr_pilihan or not hasattr(lyr, "geometryType"):
                continue
            if int(getattr(lyr.geometryType(), "value", lyr.geometryType())) != 1:
                continue
            nl = (lyr.name() or "").strip().lower()
            if nl in nama_hasil:
                continue
            if any(p in nl for p in ("jtr", "sutr", "jaringan_tr", "kabel_tr")):
                prio = 0 if ("exportfeatures" in nl or nl in ("jtr", "sutr")) else 1
                cnt = lyr.featureCount() if hasattr(lyr, "featureCount") else 0
                kandidat_jtr.append((prio, -int(cnt), nl, lyr))
        kandidat_jtr.sort(key=lambda x: (x[0], x[1], x[2]))

        for _, _, _, lyr_j in kandidat_jtr:
            diambil_layer = []
            for fc in _query_rect_aman(lyr_j, kawasan.bbox, 80.0):
                gc = fc.geometry()
                if kawasan.jarak_ke_kawasan(gc) <= 45.0:
                    fc_trim = _potong_polyline_batas_kawasan(fc, gc, kawasan, batas_potong_vertex_m=95.0)
                    k_baru = _kunci_geom_garis(fc_trim.geometry())
                    if k_baru is not None and not _sudah_ada_garis(k_baru, kunci_eksisting):
                        kunci_eksisting.append(k_baru)
                        diambil_layer.append(fc_trim)
            if diambil_layer:
                fitur_jtr_out.extend(diambil_layer)
                jml_jtr_master = len(diambil_layer)
                break

    perlu_master_tiang = len(fitur_tiang_out) == 0 and (jml_jtr_master > 0 or layer_tiang_pilihan is not None)
    if perlu_master_tiang:
        kandidat_tiang = []
        for lyr in all_layers:
            if lyr == layer_tiang_pilihan or not hasattr(lyr, "geometryType"):
                continue
            if int(getattr(lyr.geometryType(), "value", lyr.geometryType())) != 0:
                continue
            nl = (lyr.name() or "").strip().lower()
            if nl in nama_hasil:
                continue
            if any(p in nl for p in ("tiang", "pole")):
                prio = 0 if ("exportfeatures" in nl or nl in ("tiang", "tiang_tr")) else 1
                cnt = lyr.featureCount() if hasattr(lyr, "featureCount") else 0
                kandidat_tiang.append((prio, -int(cnt), nl, lyr))
        kandidat_tiang.sort(key=lambda x: (x[0], x[1], x[2]))

        for _, _, _, lyr_t in kandidat_tiang:
            diambil_t = [
                fc for fc in _query_rect_aman(lyr_t, kawasan.bbox, 60.0)
                if kawasan.jarak_ke_kawasan(fc.geometry()) <= 45.0
            ]
            if diambil_t:
                fitur_tiang_out.extend(diambil_t)
                jml_tiang_master = len(diambil_t)
                break

    return fitur_jtr_out, fitur_tiang_out, jml_jtr_master, jml_tiang_master


def rekonstruksi_jtr_dari_kawasan(
    fitur_gardu: List[Any],
    fitur_sltr: List[Any],
    fitur_tiang: List[Any],
    fitur_app: List[Any],
    field_id_gardu: Optional[str] = None,
    crs: Optional[Any] = None,
) -> List[Any]:
    """Merekonstruksi backbone JTR dari Gardu + ujung SLTR + Tiang + klaster APP bila JTR kosong."""
    if QgsGeometry is None or QgsPointXY is None or QgsFeature is None or QgsFields is None:
        return []

    gardu_pts: List[Any] = []
    kode_gardu_utama = "KAWASAN"
    for fg in fitur_gardu or []:
        pt = _ekstrak_titik_point(fg.geometry() if hasattr(fg, "geometry") else None)
        if pt is not None:
            gardu_pts.append(pt)
            if kode_gardu_utama == "KAWASAN":
                kd = ambil_nilai_id(fg, field_id_gardu, jenis="GARDU")
                if kd:
                    kode_gardu_utama = str(kd).replace(" ", "_").strip()

    app_pts: List[Any] = []
    for fa in fitur_app or []:
        pt = _ekstrak_titik_point(fa.geometry() if hasattr(fa, "geometry") else None)
        if pt is not None:
            app_pts.append(pt)

    if not gardu_pts and not app_pts:
        return []

    idx_app = QgsSpatialIndex() if QgsSpatialIndex else None
    app_map: Dict[int, Any] = {}
    if idx_app is not None and app_pts:
        for ia, pa in enumerate(app_pts, start=1):
            app_map[ia] = pa
            f_a = QgsFeature(ia)
            f_a.setGeometry(QgsGeometry.fromPointXY(pa))
            idx_app.addFeature(f_a)

    def _jarak_app(pt: Any) -> float:
        if not app_pts:
            return float("inf")
        if idx_app is not None:
            kands = idx_app.nearestNeighbor(pt, 3)
            if kands:
                return min(_jarak_2d(pt, app_map[k]) for k in kands if k in app_map)
        return min(_jarak_2d(pt, pa) for pa in app_pts)

    simpul_tap: List[Any] = []

    def _tambah_simpul_unik(pt: Any) -> None:
        if any(_jarak_2d(pt, pg) <= 2.5 for pg in gardu_pts):
            return
        if any(_jarak_2d(pt, ps) <= 2.5 for ps in simpul_tap):
            return
        simpul_tap.append(QgsPointXY(pt.x(), pt.y()))

    # 1. Pangkal SLTR yang tidak menempel pada APP (menunjuk posisi tiang / tap JTR fisik)
    for fs in fitur_sltr or []:
        pts = _ekstrak_polyline(fs.geometry() if hasattr(fs, "geometry") else None)
        if len(pts) < 2:
            continue
        for pt in (pts[0], pts[-1]):
            if _jarak_app(pt) > 1.5:
                _tambah_simpul_unik(pt)

    # 2. Titik Tiang TR di kawasan
    for ft in fitur_tiang or []:
        pt_t = _ekstrak_titik_point(ft.geometry() if hasattr(ft, "geometry") else None)
        if pt_t is not None:
            _tambah_simpul_unik(pt_t)

    # 3. Fallback klaster APP 35m jika simpul tiang/SLTR kosong
    if not simpul_tap and app_pts:
        sudah = [False] * len(app_pts)
        for i, pi in enumerate(app_pts):
            if sudah[i]:
                continue
            grp = [pi]
            sudah[i] = True
            for j in range(i + 1, len(app_pts)):
                if not sudah[j] and _jarak_2d(pi, app_pts[j]) <= 35.0:
                    sudah[j] = True
                    grp.append(app_pts[j])
            cx = sum(p.x() for p in grp) / len(grp)
            cy = sum(p.y() for p in grp) / len(grp)
            _tambah_simpul_unik(QgsPointXY(cx, cy))

    if not simpul_tap:
        return []

    nodes = gardu_pts + simpul_tap
    n = len(nodes)
    n_roots = len(gardu_pts)
    in_tree = [False] * n
    if n_roots > 0:
        for i in range(n_roots):
            in_tree[i] = True
    else:
        in_tree[0] = True

    children: Dict[int, List[int]] = {i: [] for i in range(n)}
    parent_dir: Dict[int, Optional[Tuple[float, float]]] = {}

    while not all(in_tree):
        best_cost = float("inf")
        best_pair: Optional[Tuple[int, int, Tuple[float, float]]] = None
        for u in range(n):
            if not in_tree[u]:
                continue
            p_u = nodes[u]
            dir_u = parent_dir.get(u)
            for v in range(n):
                if in_tree[v]:
                    continue
                p_v = nodes[v]
                d = _jarak_2d(p_u, p_v)
                if d > 250.0:
                    continue
                if d > 1e-6:
                    vx = (p_v.x() - p_u.x()) / d
                    vy = (p_v.y() - p_u.y()) / d
                else:
                    vx, vy = 1.0, 0.0
                cost = d
                if dir_u is not None and (dir_u[0] * vx + dir_u[1] * vy) < -0.3:
                    cost = d * 1.2
                if cost < best_cost:
                    best_cost = cost
                    best_pair = (u, v, (vx, vy))
        if best_pair is None:
            break
        u_sel, v_sel, dir_v = best_pair
        in_tree[v_sel] = True
        children[u_sel].append(v_sel)
        parent_dir[v_sel] = dir_v

    # Gabungkan rantai berderajat-1 menjadi polyline utuh yang rapi
    chains: List[List[Any]] = []
    start_nodes = [
        u for u in range(n)
        if children[u] and (u < max(1, n_roots) or len(children[u]) != 1)
    ]
    for u in start_nodes:
        for v in children[u]:
            pts_chain = [QgsPointXY(nodes[u].x(), nodes[u].y()), QgsPointXY(nodes[v].x(), nodes[v].y())]
            curr = v
            while len(children[curr]) == 1:
                nxt = children[curr][0]
                pts_chain.append(QgsPointXY(nodes[nxt].x(), nodes[nxt].y()))
                curr = nxt
            chains.append(pts_chain)

    if not chains:
        return []

    fields = QgsFields()
    fields.append(buat_field_qgis("ID_JTR", "string"))
    fields.append(buat_field_qgis("STATUS", "string"))

    fitur_out: List[Any] = []
    for idx, pts_c in enumerate(chains, start=1):
        geom_c = QgsGeometry.fromPolylineXY(pts_c)
        if geom_c is None or geom_c.isEmpty() or geom_c.length() <= 1e-4:
            continue
        f_j = QgsFeature(fields)
        f_j.setId(idx)
        f_j.setGeometry(geom_c)
        f_j.setAttributes([f"JTR_KAWASAN_{kode_gardu_utama}_{idx}", "REKONSTRUKSI_KAWASAN"])
        fitur_out.append(f_j)

    return fitur_out
