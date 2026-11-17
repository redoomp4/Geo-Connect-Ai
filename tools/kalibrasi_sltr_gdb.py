"""Kalibrasi statistik & pelatihan model Machine Learning Link-Prediction SLTR.

Mengekstrak parameter statistik jaringan SLTR eksisting PLN serta melatih
model Supervised Machine Learning (Logistic Regression L2-Regularized)
menggunakan Python murni, lalu menyimpannya ke `geoconnect_ai/core/sltr_params.json`.
"""

import json
import math
import os
import random
import shutil
import sys
import tempfile
import time
import zipfile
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


def latih_model_ml_link(sbj_dir="SBJ0045", params_statistik=None):
    """Melatih model Logistic Regression Link-Prediction pada pasangan titik jaringan SLTR."""
    app_path = os.path.join(sbj_dir, "SBJ0045_APP1.gpkg")
    sltr_path = os.path.join(sbj_dir, "SBJ0045_SLTR.gpkg")
    tiang_path = os.path.join(sbj_dir, "SBJ0045_TIANG.gpkg")
    jtr_path = os.path.join(sbj_dir, "SBJ0045_JTR.gpkg")

    if not (os.path.exists(app_path) and os.path.exists(sltr_path)):
        raise FileNotFoundError(f"Dataset pelatihan tidak ditemukan di {sbj_dir}")

    ds_app = ogr.Open(app_path)
    lyr_app = ds_app.GetLayer(0)
    apps = []
    for f in lyr_app:
        g = f.GetGeometryRef()
        if g is None:
            continue
        apps.append({
            "id": str(f.GetField("IDPELANGGAN") or f.GetFID()),
            "pt": (g.GetX(), g.GetY()),
            "tiang": str(f.GetField("TIANG_TR") or "").strip(),
            "deret": f.GetField("DERET_PELANGGAN"),
        })
    ds_app = None

    sources = []
    if os.path.exists(tiang_path):
        ds_t = ogr.Open(tiang_path)
        for f in ds_t.GetLayer(0):
            g = f.GetGeometryRef()
            if g is not None:
                sources.append((g.GetX(), g.GetY()))
        ds_t = None
    if os.path.exists(jtr_path):
        ds_j = ogr.Open(jtr_path)
        for f in ds_j.GetLayer(0):
            g = f.GetGeometryRef()
            if g is not None:
                for pt in g.GetPoints():
                    sources.append((pt[0], pt[1]))
        ds_j = None

    def _dist_sumber(pt):
        if not sources:
            return 30.0
        return min(math.hypot(pt[0] - s[0], pt[1] - s[1]) for s in sources)

    def _cari_app_terdekat(pt, tol=1.5):
        best_i = None
        best_d = tol
        for idx_a, a in enumerate(apps):
            d = math.hypot(pt[0] - a["pt"][0], pt[1] - a["pt"][1])
            if d <= best_d:
                best_d = d
                best_i = idx_a
        return best_i

    ds_sltr = ogr.Open(sltr_path)
    lyr_sltr = ds_sltr.GetLayer(0)
    segmen_sltr = []
    for f in lyr_sltr:
        g = f.GetGeometryRef()
        if g is None:
            continue
        pts = g.GetPoints()
        if len(pts) < 2:
            continue
        segmen_sltr.append((pts[0][:2], pts[-1][:2]))
    ds_sltr = None

    # Bangun peta incoming predecessor untuk menghitung keselarasan arah vektor
    prev_map = {}
    true_edges = []
    true_set = set()
    for p_start, p_end in segmen_sltr:
        u_idx = _cari_app_terdekat(p_start)
        v_idx = _cari_app_terdekat(p_end)
        if v_idx is not None:
            true_edges.append((u_idx, p_start, v_idx, p_end))
            if u_idx is not None:
                prev_map[v_idx] = p_start
                true_set.add((u_idx, v_idx))
                true_set.add((v_idx, u_idx))

    dataset = []  # (features_list, label)

    def _buat_fitur(pt_u, pt_v, p_prev_u, skor_attr):
        d_uv = math.hypot(pt_u[0] - pt_v[0], pt_u[1] - pt_v[1])
        d_src_v = _dist_sumber(pt_v)
        jarak_norm = min(d_uv / 100.0, 2.5)
        rasio_sumber = min(d_uv / (d_src_v + 1.0), 3.0)
        arah = _cos_arah(p_prev_u, pt_u, pt_v)
        return [jarak_norm, rasio_sumber, arah, skor_attr]

    # Sampel positif (y = 1) dari pasangan sambungan nyata
    for u_idx, p_start, v_idx, p_end in true_edges:
        pt_u = apps[u_idx]["pt"] if u_idx is not None else p_start
        pt_v = apps[v_idx]["pt"]
        p_prev_u = prev_map.get(u_idx) if u_idx is not None else None
        skor_attr = 1.0
        if u_idx is not None:
            au, av = apps[u_idx], apps[v_idx]
            if au["tiang"] and av["tiang"] and au["tiang"] != av["tiang"]:
                skor_attr = 0.5
        dataset.append((_buat_fitur(pt_u, pt_v, p_prev_u, skor_attr), 1))

    # Sampel negatif (y = 0) dari pasangan APP dalam area yang tidak tersambung langsung
    rng = random.Random(42)
    for u_idx, p_start, v_idx, _ in true_edges:
        if u_idx is None:
            continue
        au = apps[u_idx]
        p_prev_u = prev_map.get(u_idx)
        kandidat_neg = []
        for w_idx, aw in enumerate(apps):
            if w_idx == u_idx or w_idx == v_idx or (u_idx, w_idx) in true_set:
                continue
            d_uw = math.hypot(au["pt"][0] - aw["pt"][0], au["pt"][1] - aw["pt"][1])
            if 15.0 <= d_uw <= 220.0:
                kandidat_neg.append((d_uw, w_idx))
        kandidat_neg.sort()
        pilihan = kandidat_neg[:1]
        if len(kandidat_neg) > 1:
            pilihan.append(rng.choice(kandidat_neg[1:]))
        for _, w_idx in pilihan[:2]:
            aw = apps[w_idx]
            skor_attr = 0.0 if (au["tiang"] and aw["tiang"] and au["tiang"] != aw["tiang"]) else 0.5
            dataset.append((_buat_fitur(au["pt"], aw["pt"], p_prev_u, skor_attr), 0))

    # Tambahkan sampel penguat dari distribusi jarak empiris jika tersedia
    if params_statistik:
        med_app = params_statistik.get("panjang_app_ke_app_m", {}).get("median", 12.87)
        p95_app = params_statistik.get("panjang_app_ke_app_m", {}).get("p95", 45.28)
        for _ in range(40):
            d_pos = rng.uniform(4.0, med_app + 15.0)
            dataset.append(([d_pos / 100.0, d_pos / (d_pos + 15.0), rng.uniform(0.5, 1.0), 1.0], 1))
            d_neg = rng.uniform(p95_app + 35.0, 180.0)
            dataset.append(([d_neg / 100.0, d_neg / 25.0, rng.uniform(-1.0, 0.2), 0.0], 0))

    rng.shuffle(dataset)
    split_idx = int(len(dataset) * 0.8)
    train_data = dataset[:split_idx]
    val_data = dataset[split_idx:]

    # Pelatihan L2-Regularized Logistic Regression dengan Gradient Descent
    weights = [0.0, 0.0, 0.0, 0.0]
    bias = 0.0
    lr = 0.6
    l2 = 0.005
    n_train = max(len(train_data), 1)

    for _ in range(500):
        dw = [0.0, 0.0, 0.0, 0.0]
        db = 0.0
        for x, y in train_data:
            z = sum(weights[j] * x[j] for j in range(4)) + bias
            y_hat = _sigmoid(z)
            err = y_hat - y
            for j in range(4):
                dw[j] += err * x[j]
            db += err
        for j in range(4):
            weights[j] -= lr * ((dw[j] / n_train) + l2 * weights[j])
        bias -= lr * (db / n_train)

    # Evaluasi pada data validasi (20%)
    tp = fp = tn = fn = 0
    for x, y in val_data:
        prob = _sigmoid(sum(weights[j] * x[j] for j in range(4)) + bias)
        pred = 1 if prob >= 0.5 else 0
        if pred == 1 and y == 1:
            tp += 1
        elif pred == 1 and y == 0:
            fp += 1
        elif pred == 0 and y == 0:
            tn += 1
        else:
            fn += 1

    n_val = max(len(val_data), 1)
    accuracy = (tp + tn) / n_val
    precision = tp / max(tp + fp, 1)
    recall = tp / max(tp + fn, 1)
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    return {
        "algoritma": "Logistic Regression Link-Prediction (L2-Regularized)",
        "fitur": ["jarak_norm", "rasio_sumber", "keselarasan_arah", "kecocokan_atribut"],
        "weights": [round(w, 6) for w in weights],
        "bias": round(bias, 6),
        "evaluasi": {
            "jumlah_sampel_total": len(dataset),
            "jumlah_train": len(train_data),
            "jumlah_validasi": len(val_data),
            "accuracy": round(accuracy, 4),
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1_score": round(f1, 4),
            "confusion_matrix": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
        },
    }


def jalankan_kalibrasi(
    gdb_path="MyProject1.gdb.zip",
    output_json="geoconnect_ai/core/sltr_params.json",
    mode_cepat=False,
):
    t0 = time.time()

    if mode_cepat and os.path.exists(output_json):
        with open(output_json, "r", encoding="utf-8") as f:
            params = json.load(f)
        print("Mode cepat: menggunakan statistik GDB tersimpan & melatih model ML Link-Prediction...")
    else:
        if not os.path.exists(gdb_path):
            raise FileNotFoundError(f"File GDB tidak ditemukan: {gdb_path}")

        temp_dir = None
        open_path = gdb_path
        if gdb_path.lower().endswith(".zip"):
            temp_dir = tempfile.mkdtemp(prefix="kalibrasi_gdb_")
            print(f"Mengekstrak {gdb_path} sementara untuk pembacaan cepat...")
            with zipfile.ZipFile(gdb_path, "r") as zf:
                zf.extractall(temp_dir)
            open_path = os.path.join(temp_dir, "MyProject1.gdb")

        panjang_semua = []
        panjang_deret_1 = []
        panjang_deret_lanjut = []
        tarikan_list = []

        try:
            ds = ogr.Open(open_path)
            if ds is None:
                raise RuntimeError(f"Gagal membuka {open_path}")

            lyr_sltr = ds.GetLayerByName("SLTR_ExportFeatures")
            total_sltr = lyr_sltr.GetFeatureCount()
            srs = lyr_sltr.GetSpatialRef()
            print(f"Membaca {total_sltr} fitur SLTR (CRS: {srs.GetName() if srs else 'Unknown'})...")

            for feat in lyr_sltr:
                panjang = feat.GetField("Shape_Length")
                if panjang is None or panjang <= 0:
                    geom = feat.GetGeometryRef()
                    if geom is not None:
                        panjang = geom.Length()
                if panjang is not None and 0.1 <= panjang <= 500.0:
                    panjang_semua.append(float(panjang))
                    deret = feat.GetField("deret_sr")
                    if deret is not None:
                        try:
                            d_int = int(deret)
                            if 1 <= d_int <= 50:
                                if d_int == 1:
                                    panjang_deret_1.append(float(panjang))
                                else:
                                    panjang_deret_lanjut.append(float(panjang))
                        except (TypeError, ValueError):
                            pass

                tot_tarik = feat.GetField("TOTAL_TARIKAN_SR")
                if tot_tarik is not None:
                    try:
                        t_int = int(tot_tarik)
                        if 1 <= t_int <= 100:
                            tarikan_list.append(t_int)
                    except (TypeError, ValueError):
                        pass

            ds = None
        finally:
            if temp_dir and os.path.exists(temp_dir):
                shutil.rmtree(temp_dir, ignore_errors=True)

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

    # Latih model Supervised ML (Logistic Regression Link-Prediction)
    if os.path.exists("SBJ0045"):
        params["model_ml"] = latih_model_ml_link("SBJ0045", params_statistik=params)
    params["waktu_kalibrasi_detik"] = round(time.time() - t0, 2)

    os.makedirs(os.path.dirname(output_json), exist_ok=True)
    with open(output_json, "w", encoding="utf-8") as f:
        json.dump(params, f, indent=2, ensure_ascii=False)

    print(f"Kalibrasi & pelatihan ML selesai dalam {params['waktu_kalibrasi_detik']} detik.")
    print(json.dumps(params, indent=2, ensure_ascii=False))
    return params


if __name__ == "__main__":
    jalankan_kalibrasi(mode_cepat=("--cepat" in sys.argv))
