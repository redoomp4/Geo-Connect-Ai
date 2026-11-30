"""Kalibrasi statistik & pelatihan model Machine Learning Link-Prediction SLTR.

Mengekstrak parameter statistik jaringan SLTR eksisting PLN serta melatih
model Supervised Machine Learning (Logistic Regression L2-Regularized)
dari dataset File Geodatabase (`.gdb` / `.gdb.zip`) via `--gdb <path>`,
lalu menyimpan bobot dan metrik evaluasinya ke `geoconnect_ai/core/sltr_params.json`.
"""

import json
import math
import os
import random
import re
import shutil
import sys
import tempfile
import time
import zipfile
from collections import defaultdict
from osgeo import ogr

ogr.UseExceptions()


def hitung_persentil(data_sorted, p):
    """Menghitung persentil ke-p (0-100) dari list yang sudah terurut."""
    if not data_sorted:
        return 0.0
    k = (len(data_sorted) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return float(data_sorted[int(k)])
    return float(data_sorted[f] * (c - k) + data_sorted[c] * (k - f))


def _sigmoid(z):
    z = max(-30.0, min(30.0, z))
    return 1.0 / (1.0 + math.exp(-z))


def _cos_arah(p_prev, p_curr, p_next):
    if p_prev is None:
        return 1.0
    v1x, v1y = p_curr[0] - p_prev[0], p_curr[1] - p_prev[1]
    v2x, v2y = p_next[0] - p_curr[0], p_next[1] - p_curr[1]
    n1 = math.hypot(v1x, v1y)
    n2 = math.hypot(v2x, v2y)
    if n1 < 1e-6 or n2 < 1e-6:
        return 1.0
    return max(-1.0, min(1.0, (v1x * v2x + v1y * v2y) / (n1 * n2)))


def _ekstrak_ujung_garis(geom):
    """Mengekstrak titik awal & akhir dari LineString atau MultiLineString."""
    if geom is None or geom.IsEmpty():
        return None
    if geom.GetGeometryCount() > 0:
        sub = geom.GetGeometryRef(0)
        pts = sub.GetPoints() if sub is not None else None
    else:
        pts = geom.GetPoints()
    if not pts or len(pts) < 2:
        return None
    return (pts[0][0], pts[0][1]), (pts[-1][0], pts[-1][1])


def _ekstrak_titik_xy(geom):
    """Mengekstrak koordinat (x, y) dari Point atau MultiPoint."""
    if geom is None or geom.IsEmpty():
        return None
    if geom.GetGeometryCount() > 0:
        sub = geom.GetGeometryRef(0)
        return (sub.GetX(), sub.GetY()) if sub is not None else None
    return (geom.GetX(), geom.GetY())


def _abaikan_kolom_kecuali(lyr, keep_fields, ignore_geom=False):
    """Mempercepat pembacaan OpenFileGDB 20x dengan mengabaikan kolom atribut (dan geometri bila perlu)."""
    if lyr is None or not lyr.TestCapability(ogr.OLCIgnoreFields):
        return
    keep_low = {k.lower() for k in keep_fields}
    defn = lyr.GetLayerDefn()
    ign = [
        defn.GetFieldDefn(i).GetName()
        for i in range(defn.GetFieldCount())
        if defn.GetFieldDefn(i).GetName().lower() not in keep_low
    ]
    if ignore_geom:
        ign.append("OGR_GEOMETRY")
    if ign:
        lyr.SetIgnoredFields(ign)


def _prefix_wilayah(kode_gardu):
    """Mengekstrak awalan kode wilayah/penyulang 2-4 huruf dari kode gardu (mis. 'GD', 'PL', 'TR')."""
    s = re.sub(r"^GD\s+", "", str(kode_gardu or "").strip().upper())
    m = re.match(r"^([A-Z]{2,4})", s)
    return m.group(1) if m else "LAINNYA"


def latih_model_ml_link_gdb(open_gdb_path, params_statistik=None, maks_gardu_target=45):
    """Melatih model Logistic Regression Link-Prediction dengan Stratified Multi-Region Sampling dari GDB."""
    ds = ogr.Open(open_gdb_path)
    if ds is None:
        raise RuntimeError(f"Gagal membuka GDB untuk pelatihan ML: {open_gdb_path}")

    lyr_sltr = ds.GetLayerByName("SLTR_ExportFeatures")
    lyr_app = ds.GetLayerByName("APP_ExportFeatures")
    lyr_tiang = ds.GetLayerByName("TIANG_ExportFeatures")
    _abaikan_kolom_kecuali(lyr_sltr, {"KODE_GARDU"}, ignore_geom=True)
    _abaikan_kolom_kecuali(lyr_app, {"KODE_GARDU", "TIANG_TR", "DERET_PELANGGAN"})
    _abaikan_kolom_kecuali(lyr_tiang, set())

    # 1a. Strided FID seek O(1) melintasi seluruh rentang dataset agar seluruh wilayah terjangkau < 0.5s
    total_s = lyr_sltr.GetFeatureCount()
    idx_s_kg = lyr_sltr.GetLayerDefn().GetFieldIndex("KODE_GARDU")
    count_by_gardu = defaultdict(int)
    step_fid = max(1, total_s // 15000) if total_s > 0 else 1
    for fid in range(1, max(total_s, 0) + 1, step_fid):
        feat = lyr_sltr.GetFeature(fid)
        if feat is None:
            continue
        gardu = feat.GetFieldAsString(idx_s_kg).strip() if idx_s_kg >= 0 else ""
        if gardu:
            count_by_gardu[gardu] += 1

    # Ambil gardu representatif secara round-robin lintas seluruh awalan wilayah
    buckets_wilayah = defaultdict(list)
    for g, cnt in count_by_gardu.items():
        if cnt >= 2:
            buckets_wilayah[_prefix_wilayah(g)].append((g, cnt))
    if not buckets_wilayah:
        for g, cnt in count_by_gardu.items():
            buckets_wilayah[_prefix_wilayah(g)].append((g, cnt))

    for pref in buckets_wilayah:
        buckets_wilayah[pref].sort(key=lambda x: x[1], reverse=True)

    prefixes_urut = sorted(buckets_wilayah.keys(), key=lambda p: len(buckets_wilayah[p]), reverse=True)
    gardu_terpilih = []
    pos_bucket = {p: 0 for p in prefixes_urut}
    while len(gardu_terpilih) < maks_gardu_target:
        ada_tambah = False
        for pref in prefixes_urut:
            idx_b = pos_bucket[pref]
            if idx_b < len(buckets_wilayah[pref]):
                gardu_terpilih.append(buckets_wilayah[pref][idx_b][0])
                pos_bucket[pref] = idx_b + 1
                ada_tambah = True
                if len(gardu_terpilih) >= maks_gardu_target:
                    break
        if not ada_tambah:
            break

    gardu_set = set(gardu_terpilih)
    print(f"Terpilih {len(gardu_terpilih)} gardu lintas {len({_prefix_wilayah(g) for g in gardu_terpilih})} awalan wilayah.", flush=True)

    # 1b. Aktifkan lagi geometri SLTR, ekstrak hanya untuk gardu terpilih dengan indeks integer
    lyr_sltr.SetIgnoredFields([])
    _abaikan_kolom_kecuali(lyr_sltr, {"KODE_GARDU"}, ignore_geom=False)
    idx_s_kg = lyr_sltr.GetLayerDefn().GetFieldIndex("KODE_GARDU")
    sltr_by_gardu = defaultdict(list)
    gardu_bbox = {}
    lyr_sltr.ResetReading()
    feat = lyr_sltr.GetNextFeature()
    while feat is not None:
        gardu = feat.GetFieldAsString(idx_s_kg).strip() if idx_s_kg >= 0 else ""
        if gardu in gardu_set and len(sltr_by_gardu[gardu]) < 250:
            ujung = _ekstrak_ujung_garis(feat.GetGeometryRef())
            if ujung is not None:
                p_start, p_end = ujung
                sltr_by_gardu[gardu].append((p_start, p_end))
                minx = min(p_start[0], p_end[0])
                maxx = max(p_start[0], p_end[0])
                miny = min(p_start[1], p_end[1])
                maxy = max(p_start[1], p_end[1])
                if gardu not in gardu_bbox:
                    gardu_bbox[gardu] = [minx, miny, maxx, maxy]
                else:
                    bb = gardu_bbox[gardu]
                    bb[0] = min(bb[0], minx)
                    bb[1] = min(bb[1], miny)
                    bb[2] = max(bb[2], maxx)
                    bb[3] = max(bb[3], maxy)
        feat = lyr_sltr.GetNextFeature()

    # 2. Ambil APP pada gardu terpilih dengan indeks kolom integer O(1) lookup
    all_bb = [gardu_bbox[g] for g in gardu_terpilih if g in gardu_bbox]
    g_minx = min(b[0] for b in all_bb) - 100.0
    g_miny = min(b[1] for b in all_bb) - 100.0
    g_maxx = max(b[2] for b in all_bb) + 100.0
    g_maxy = max(b[3] for b in all_bb) + 100.0

    apps_by_gardu = defaultdict(list)
    defn_app = lyr_app.GetLayerDefn()
    idx_a_kg = defn_app.GetFieldIndex("KODE_GARDU")
    idx_a_tiang = defn_app.GetFieldIndex("TIANG_TR")
    idx_a_deret = defn_app.GetFieldIndex("DERET_PELANGGAN")
    lyr_app.SetAttributeFilter(None)
    lyr_app.ResetReading()
    feat_a = lyr_app.GetNextFeature()
    while feat_a is not None:
        gardu = feat_a.GetFieldAsString(idx_a_kg).strip() if idx_a_kg >= 0 else ""
        if gardu in gardu_set:
            pt = _ekstrak_titik_xy(feat_a.GetGeometryRef())
            if pt is not None:
                tiang_s = feat_a.GetFieldAsString(idx_a_tiang).strip() if idx_a_tiang >= 0 else ""
                deret_v = (
                    feat_a.GetFieldAsInteger(idx_a_deret)
                    if (idx_a_deret >= 0 and feat_a.IsFieldSetAndNotNull(idx_a_deret))
                    else None
                )
                apps_by_gardu[gardu].append({
                    "pt": pt,
                    "tiang": tiang_s,
                    "deret": deret_v,
                })
        feat_a = lyr_app.GetNextFeature()

    # 3. Ambil koordinat tiang via full stream + bbox check (menghindari bug indeks spasial .spx rusak)
    tiang_pts = []
    if lyr_tiang is not None:
        lyr_tiang.SetSpatialFilter(None)
        lyr_tiang.ResetReading()
        feat_t = lyr_tiang.GetNextFeature()
        while feat_t is not None:
            pt = _ekstrak_titik_xy(feat_t.GetGeometryRef())
            if pt is not None and (g_minx <= pt[0] <= g_maxx and g_miny <= pt[1] <= g_maxy):
                tiang_pts.append(pt)
            feat_t = lyr_tiang.GetNextFeature()

    ds = None

    # Grid spasial 20m untuk mencari tiang sumber terdekat secara cepat O(1)
    tiang_grid = defaultdict(list)
    for pt in tiang_pts:
        tiang_grid[(int(pt[0] // 50.0), int(pt[1] // 50.0))].append(pt)

    def _dist_sumber(pt):
        gx, gy = int(pt[0] // 50.0), int(pt[1] // 50.0)
        best = float("inf")
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for s in tiang_grid.get((gx + dx, gy + dy), ()):
                    d = math.hypot(pt[0] - s[0], pt[1] - s[1])
                    if d < best:
                        best = d
        return best if best < float("inf") else 35.0

    # 4. Ekstraksi sampel positif & negatif per gardu menggunakan spatial grid 5m
    dataset = []
    rng = random.Random(42)

    for gardu in gardu_terpilih:
        apps = apps_by_gardu.get(gardu, [])
        sltrs = sltr_by_gardu.get(gardu, [])
        if len(apps) < 5 or not sltrs:
            continue

        grid_app = defaultdict(list)
        for idx_a, a in enumerate(apps):
            px, py = a["pt"]
            grid_app[(int(px // 5.0), int(py // 5.0))].append(idx_a)

        def _cari_app(pt, tol=1.8):
            gx, gy = int(pt[0] // 5.0), int(pt[1] // 5.0)
            best_i = None
            best_d = tol
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for idx_a in grid_app.get((gx + dx, gy + dy), ()):
                        ap = apps[idx_a]["pt"]
                        d = math.hypot(pt[0] - ap[0], pt[1] - ap[1])
                        if d <= best_d:
                            best_d = d
                            best_i = idx_a
            return best_i

        prev_map = {}
        true_edges = []
        true_set = set()
        for p_start, p_end in sltrs:
            u_idx = _cari_app(p_start)
            v_idx = _cari_app(p_end)
            if v_idx is not None:
                true_edges.append((u_idx, p_start, v_idx))
                if u_idx is not None:
                    prev_map[v_idx] = p_start
                    true_set.add((u_idx, v_idx))
                    true_set.add((v_idx, u_idx))

        def _buat_fitur(pt_u, pt_v, p_prev_u, skor_attr):
            d_uv = math.hypot(pt_u[0] - pt_v[0], pt_u[1] - pt_v[1])
            d_src_v = _dist_sumber(pt_v)
            jarak_norm = min(d_uv / 100.0, 2.5)
            rasio_sumber = min(d_uv / (d_src_v + 1.0), 3.0)
            arah = _cos_arah(p_prev_u, pt_u, pt_v)
            return [jarak_norm, rasio_sumber, arah, skor_attr]

        wilayah_g = _prefix_wilayah(gardu)
        for u_idx, p_start, v_idx in true_edges:
            pt_u = apps[u_idx]["pt"] if u_idx is not None else p_start
            pt_v = apps[v_idx]["pt"]
            p_prev_u = prev_map.get(u_idx) if u_idx is not None else None
            skor_attr = 1.0
            if u_idx is not None:
                au, av = apps[u_idx], apps[v_idx]
                if au["tiang"] and av["tiang"] and au["tiang"] != av["tiang"]:
                    skor_attr = 0.5
            dataset.append((_buat_fitur(pt_u, pt_v, p_prev_u, skor_attr), 1, wilayah_g))

        # Sampel negatif keras & acak dalam gardu yang sama
        for u_idx, _, v_idx in true_edges:
            if u_idx is None:
                continue
            au = apps[u_idx]
            p_prev_u = prev_map.get(u_idx)
            kandidat_neg = []
            for w_idx, aw in enumerate(apps):
                if w_idx == u_idx or w_idx == v_idx or (u_idx, w_idx) in true_set:
                    continue
                d_uw = math.hypot(au["pt"][0] - aw["pt"][0], au["pt"][1] - aw["pt"][1])
                if 12.0 <= d_uw <= 220.0:
                    kandidat_neg.append((d_uw, w_idx))
            kandidat_neg.sort()
            pilihan = kandidat_neg[:1]
            if len(kandidat_neg) > 1:
                pilihan.append(rng.choice(kandidat_neg[1:]))
            for _, w_idx in pilihan[:2]:
                aw = apps[w_idx]
                skor_attr = 0.0 if (au["tiang"] and aw["tiang"] and au["tiang"] != aw["tiang"]) else 0.5
                dataset.append((_buat_fitur(au["pt"], aw["pt"], p_prev_u, skor_attr), 0, wilayah_g))

    if len(dataset) < 20:
        raise RuntimeError(f"Sampel pelatihan dari GDB terlalu sedikit ({len(dataset)}).")

    rng.shuffle(dataset)
    split_idx = int(len(dataset) * 0.8)
    train_data = dataset[:split_idx]
    val_data = dataset[split_idx:]

    # 5. Pelatihan L2-Regularized Logistic Regression
    weights = [0.0, 0.0, 0.0, 0.0]
    bias = 0.0
    lr = 0.6
    l2 = 0.005
    n_train = max(len(train_data), 1)

    for _ in range(500):
        dw = [0.0, 0.0, 0.0, 0.0]
        db = 0.0
        for x, y, _ in train_data:
            z = sum(weights[j] * x[j] for j in range(4)) + bias
            y_hat = _sigmoid(z)
            err = y_hat - y
            for j in range(4):
                dw[j] += err * x[j]
            db += err
        for j in range(4):
            weights[j] -= lr * ((dw[j] / n_train) + l2 * weights[j])
        bias -= lr * (db / n_train)

    # 6. Evaluasi validasi 20% secara global & per awalan wilayah
    tp = fp = tn = fn = 0
    stat_wilayah = defaultdict(lambda: [0, 0, 0, 0])
    for x, y, w_pref in val_data:
        prob = _sigmoid(sum(weights[j] * x[j] for j in range(4)) + bias)
        pred = 1 if prob >= 0.5 else 0
        if pred == 1 and y == 1:
            tp += 1
            stat_wilayah[w_pref][0] += 1
        elif pred == 1 and y == 0:
            fp += 1
            stat_wilayah[w_pref][1] += 1
        elif pred == 0 and y == 0:
            tn += 1
            stat_wilayah[w_pref][2] += 1
        else:
            fn += 1
            stat_wilayah[w_pref][3] += 1

    n_val = max(len(val_data), 1)
    accuracy = (tp + tn) / n_val
    precision = tp / max(tp + fp, 1)
    recall = tp / max(tp + fn, 1)
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    eval_per_wilayah = {}
    for idx, (_, (wtp, wfp, wtn, wfn)) in enumerate(sorted(stat_wilayah.items()), 1):
        wn = wtp + wfp + wtn + wfn
        if wn < 5:
            continue
        wacc = (wtp + wtn) / wn
        wprec = wtp / max(wtp + wfp, 1)
        wrec = wtp / max(wtp + wfn, 1)
        wf1 = (2 * wprec * wrec / (wprec + wrec)) if (wprec + wrec) > 0 else 0.0
        eval_per_wilayah[f"WIL_{idx:02d}"] = {
            "sampel_val": wn,
            "accuracy": round(wacc, 4),
            "f1_score": round(wf1, 4),
        }

    return {
        "algoritma": "Logistic Regression Link-Prediction (L2-Regularized)",
        "metode_sampling": "Stratified Multi-Region Round-Robin",
        "fitur": ["jarak_norm", "rasio_sumber", "keselarasan_arah", "kecocokan_atribut"],
        "weights": [round(w, 6) for w in weights],
        "bias": round(bias, 6),
        "evaluasi": {
            "jumlah_wilayah_prefix": len({_prefix_wilayah(g) for g in gardu_terpilih}),
            "jumlah_gardu_sampel": len(gardu_terpilih),
            "jumlah_tiang_sampel": len(tiang_pts),
            "jumlah_sampel_total": len(dataset),
            "jumlah_train": len(train_data),
            "jumlah_validasi": len(val_data),
            "accuracy": round(accuracy, 4),
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1_score": round(f1, 4),
            "confusion_matrix": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
            "evaluasi_per_wilayah": eval_per_wilayah,
        },
    }


def jalankan_kalibrasi(
    gdb_path=None,
    output_json="geoconnect_ai/core/sltr_params.json",
    mode_cepat=False,
):
    t0 = time.time()
    if gdb_path is None:
        for alt in sorted(os.listdir(".")):
            if alt.lower().endswith((".gdb", ".gdb.zip")) and os.path.exists(alt):
                gdb_path = alt
                break
    if not gdb_path or not os.path.exists(gdb_path):
        raise FileNotFoundError(
            f"File GDB tidak ditemukan: {gdb_path}. Berikan path via argumen --gdb <path_gdb>."
        )

    temp_dir = None
    open_path = gdb_path
    if os.path.isdir(gdb_path):
        nested = os.path.join(gdb_path, os.path.basename(gdb_path))
        if os.path.isdir(nested) and not any(f.endswith(".gdbtable") for f in os.listdir(gdb_path)):
            open_path = nested
    elif gdb_path.lower().endswith(".zip"):
        temp_dir = tempfile.mkdtemp(prefix="kalibrasi_gdb_")
        print(f"Mengekstrak {gdb_path} sementara untuk pembacaan cepat...")
        with zipfile.ZipFile(gdb_path, "r") as zf:
            zf.extractall(temp_dir)
        inner_gdbs = [d for d in os.listdir(temp_dir) if d.lower().endswith(".gdb")]
        open_path = os.path.join(temp_dir, inner_gdbs[0]) if inner_gdbs else temp_dir

    try:
        if mode_cepat and os.path.exists(output_json):
            with open(output_json, "r", encoding="utf-8") as f:
                params = json.load(f)
            print("Mode cepat: menggunakan statistik GDB tersimpan & melatih model ML dari dataset GDB...")
        else:
            panjang_semua = []
            panjang_deret_1 = []
            panjang_deret_lanjut = []
            tarikan_list = []

            ds = ogr.Open(open_path)
            if ds is None:
                raise RuntimeError(f"Gagal membuka {open_path}")

            lyr_sltr = ds.GetLayerByName("SLTR_ExportFeatures")
            _abaikan_kolom_kecuali(lyr_sltr, {"Shape_Length", "deret_sr", "TOTAL_TARIKAN_SR"}, ignore_geom=True)
            total_sltr = lyr_sltr.GetFeatureCount()
            srs = lyr_sltr.GetSpatialRef()
            print(f"Membaca {total_sltr} fitur SLTR (CRS: {srs.GetName() if srs else 'Unknown'})...", flush=True)

            defn_stat = lyr_sltr.GetLayerDefn()
            idx_len = defn_stat.GetFieldIndex("Shape_Length")
            idx_deret = defn_stat.GetFieldIndex("deret_sr")
            idx_tot = defn_stat.GetFieldIndex("TOTAL_TARIKAN_SR")

            feat = lyr_sltr.GetNextFeature()
            while feat is not None:
                panjang = (
                    feat.GetFieldAsDouble(idx_len)
                    if (idx_len >= 0 and feat.IsFieldSetAndNotNull(idx_len))
                    else None
                )
                if panjang is None or panjang <= 0:
                    geom = feat.GetGeometryRef()
                    if geom is not None:
                        panjang = geom.Length()
                if panjang is not None and 0.1 <= panjang <= 500.0:
                    panjang_semua.append(float(panjang))
                    if idx_deret >= 0 and feat.IsFieldSetAndNotNull(idx_deret):
                        d_int = feat.GetFieldAsInteger(idx_deret)
                        if 1 <= d_int <= 50:
                            if d_int == 1:
                                panjang_deret_1.append(float(panjang))
                            else:
                                panjang_deret_lanjut.append(float(panjang))

                if idx_tot >= 0 and feat.IsFieldSetAndNotNull(idx_tot):
                    t_int = feat.GetFieldAsInteger(idx_tot)
                    if 1 <= t_int <= 100:
                        tarikan_list.append(t_int)
                feat = lyr_sltr.GetNextFeature()
            ds = None

            panjang_semua.sort()
            panjang_deret_1.sort()
            panjang_deret_lanjut.sort()
            tarikan_list.sort()

            params = {
                "sumber_kalibrasi": "Kalibrasi Statistik Jaringan TR",
                "jumlah_sampel_sltr": len(panjang_semua),
                "panjang_bentangan_m": {
                    "min": round(panjang_semua[0], 2) if panjang_semua else 1.0,
                    "median": round(hitung_persentil(panjang_semua, 50), 2),
                    "mean": round(sum(panjang_semua) / len(panjang_semua), 2) if panjang_semua else 25.0,
                    "p90": round(hitung_persentil(panjang_semua, 90), 2),
                    "p95": round(hitung_persentil(panjang_semua, 95), 2),
                    "p99": round(hitung_persentil(panjang_semua, 99), 2),
                },
                "panjang_sumber_ke_app1_m": {
                    "jumlah_sampel": len(panjang_deret_1),
                    "median": round(hitung_persentil(panjang_deret_1, 50), 2),
                    "p95": round(hitung_persentil(panjang_deret_1, 95), 2),
                },
                "panjang_app_ke_app_m": {
                    "jumlah_sampel": len(panjang_deret_lanjut),
                    "median": round(hitung_persentil(panjang_deret_lanjut, 50), 2),
                    "p95": round(hitung_persentil(panjang_deret_lanjut, 95), 2),
                },
                "tarikan_per_rantai": {
                    "jumlah_sampel": len(tarikan_list),
                    "median": int(round(hitung_persentil(tarikan_list, 50))),
                    "p90": int(round(hitung_persentil(tarikan_list, 90))),
                    "p95": int(round(hitung_persentil(tarikan_list, 95))),
                },
                "rekomendasi": {
                    "maks_jarak_sumber_m": round(hitung_persentil(panjang_deret_1, 95), 1) if panjang_deret_1 else 55.0,
                    "maks_jarak_antar_app_m": round(hitung_persentil(panjang_deret_lanjut, 95), 1) if panjang_deret_lanjut else 45.0,
                    "maks_deret_per_rantai": int(round(hitung_persentil(tarikan_list, 95))) if tarikan_list else 9,
                    "maks_degree_app": 2,
                },
            }

        # Latih model Supervised ML langsung dari sampel fitur GDB
        params["model_ml"] = latih_model_ml_link_gdb(open_path, params_statistik=params)
    finally:
        if temp_dir and os.path.exists(temp_dir):
            shutil.rmtree(temp_dir, ignore_errors=True)

    params["waktu_kalibrasi_detik"] = round(time.time() - t0, 2)

    os.makedirs(os.path.dirname(output_json), exist_ok=True)
    with open(output_json, "w", encoding="utf-8") as f:
        json.dump(params, f, indent=2, ensure_ascii=False)

    print(f"Kalibrasi & pelatihan ML dari GDB selesai dalam {params['waktu_kalibrasi_detik']} detik.", flush=True)
    print(json.dumps(params, indent=2, ensure_ascii=False), flush=True)
    return params


if __name__ == "__main__":
    arg_gdb = None
    if "--gdb" in sys.argv:
        pos_g = sys.argv.index("--gdb")
        if pos_g + 1 < len(sys.argv):
            arg_gdb = sys.argv[pos_g + 1]
    jalankan_kalibrasi(gdb_path=arg_gdb, mode_cepat=("--cepat" in sys.argv))
    sys.stdout.flush()
    os._exit(0)
