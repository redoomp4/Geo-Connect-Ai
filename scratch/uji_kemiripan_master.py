from qgis.core import QgsApplication, QgsVectorLayer, QgsGeometry, QgsPointXY
import math, heapq
from collections import defaultdict

qgs = QgsApplication([], False)
qgs.initQgis()

l_sltr = QgsVectorLayer("SBJ0045/SBJ0045_SLTR.gpkg", "sltr", "ogr")
l_app = QgsVectorLayer("SBJ0045/SBJ0045_APP1.gpkg", "app", "ogr")
l_tiang = QgsVectorLayer("SBJ0045/SBJ0045_TIANG.gpkg", "tiang", "ogr")
l_jtr = QgsVectorLayer("SBJ0045/SBJ0045_JTR.gpkg", "jtr", "ogr")

from geoconnect_ai.core.sltr_berantai import prediksi_probabilitas_ml, hitung_keselarasan_arah, muat_parameter_terkalibrasi

app_feats = list(l_app.getFeatures())
app_coords = {}
for f in app_feats:
    pt = f.geometry().asPoint()
    app_coords[f["IDPELANGGAN"]] = (pt.x(), pt.y())

def snap_node_id(x, y):
    best_id, best_d = None, 2.0
    for pid, (ax, ay) in app_coords.items():
        d = math.hypot(x - ax, y - ay)
        if d < best_d:
            best_d = d
            best_id = f"APP:{pid}"
    if best_id:
        return best_id
    return "SRC"

master_edges = set()
master_len = 0.0
for f in l_sltr.getFeatures():
    g = f.geometry()
    pts = g.asMultiPolyline()[0] if g.isMultipart() else g.asPolyline()
    u = snap_node_id(pts[0].x(), pts[0].y())
    v = snap_node_id(pts[-1].x(), pts[-1].y())
    master_len += g.length()
    if u == "SRC":
        master_edges.add(("SRC", v))
    else:
        master_edges.add(tuple(sorted((u, v))))

params = muat_parameter_terkalibrasi()
model_ml = params.get("model_ml", {})
tiang_feats = list(l_tiang.getFeatures())
jtr_geoms = [fj.geometry() for fj in l_jtr.getFeatures()]
tiang_pts = []
tiang_map = {}
for ft in tiang_feats:
    parts_d = str(ft["description"] or "").strip().split()
    desc = parts_d[-1] if parts_d else ""
    pt = ft.geometry().asPoint()
    tiang_pts.append((desc, pt.x(), pt.y()))
    if desc:
        tiang_map[desc] = (pt.x(), pt.y())

def nearest_src(n_pt, t_kode):
    # Gunakan tiang atribut jika tersedia & dekat ke JTR/sumber, atau terdekat dari semua tiang + JTR
    best_d = 9999.0
    best_sp = None
    if t_kode and t_kode in tiang_map:
        tx, ty = tiang_map[t_kode]
        d = math.hypot(n_pt[0] - tx, n_pt[1] - ty)
        return d, (tx, ty)
    for _, tx, ty in tiang_pts:
        d = math.hypot(n_pt[0] - tx, n_pt[1] - ty)
        if d < best_d:
            best_d = d
            best_sp = (tx, ty)
    qpt = QgsGeometry.fromPointXY(QgsPointXY(n_pt[0], n_pt[1]))
    for gj in jtr_geoms:
        d_sq, p_near, _, _ = gj.closestSegmentWithContext(QgsPointXY(n_pt[0], n_pt[1]))
        if d_sq >= 0:
            dj = d_sq ** 0.5
            if dj < best_d:
                best_d = dj
                best_sp = (p_near.x(), p_near.y())
    return best_d, best_sp

nodes = []
for idx, f in enumerate(app_feats):
    pt = f.geometry().asPoint()
    nodes.append({
        "idx": idx,
        "id": f["IDPELANGGAN"],
        "pt": (pt.x(), pt.y()),
        "tiang": str(f["TIANG_TR"] or "").strip(),
        "deret": f["DERET_PELANGGAN"],
    })

# Kelompokkan per TIANG_TR jika atribut ada, dan jalankan ML-Guided Branching Tree
visited = set()
tree_edges = set()
tree_len = 0.0
pq = []
seq = 0
parent_pt_map = {}

for n in nodes:
    d_src, sp = nearest_src(n["pt"], n["tiang"])
    if n["deret"] == 1:
        # APP deret 1 di data MASTER langsung ditarik dari sumber Tiang/JTR!
        visited.add(n["idx"])
        tree_len += d_src
        tree_edges.add(("SRC", f"APP:{n['id']}"))
    else:
        prob = prediksi_probabilitas_ml(d_src, d_src, 1.0, 0.5, model_ml)
        cost = d_src * (1.0 - 0.03 * prob) * 1.2
        seq += 1
        heapq.heappush(pq, (cost, d_src, seq, None, sp, n))

# Ekspansi awal dari semua APP deret=1 (sudah visited)
def push_neighbors(u_node):
    global seq
    pt_prev = parent_pt_map.get(u_node["idx"])
    for cand in nodes:
        if cand["idx"] in visited:
            continue
        if u_node["tiang"] and cand["tiang"] and u_node["tiang"] != cand["tiang"]:
            continue
        if u_node["deret"] is not None and cand["deret"] is not None and cand["deret"] <= u_node["deret"]:
            continue
        d_vc = math.hypot(u_node["pt"][0] - cand["pt"][0], u_node["pt"][1] - cand["pt"][1])
        if d_vc > 150.0:
            continue
        diff_d = (cand["deret"] - u_node["deret"]) if (u_node["deret"] and cand["deret"]) else 1
        cos_a = hitung_keselarasan_arah(pt_prev, u_node["pt"], cand["pt"])
        prob = prediksi_probabilitas_ml(d_vc, d_vc, cos_a, 1.0 if diff_d == 1 else 0.5, model_ml)
        # Prioritaskan selisih deret == 1 (berurutan persis!) dan skor ML tinggi
        faktor_deret = 0.7 if diff_d == 1 else (1.0 + 0.35 * (diff_d - 1))
        c_edge = d_vc * faktor_deret * (1.0 + 0.08 * max(0.0, -cos_a)) * (1.0 - 0.03 * prob)
        seq += 1
        heapq.heappush(pq, (c_edge, d_vc, seq, u_node, u_node["pt"], cand))

for n in nodes:
    if n["idx"] in visited:
        push_neighbors(n)

while pq and len(visited) < len(nodes):
    cost, d_raw, _, u_node, u_pt, v_node = heapq.heappop(pq)
    if v_node["idx"] in visited:
        continue
    visited.add(v_node["idx"])
    tree_len += d_raw
    if u_node is None:
        tree_edges.add(("SRC", f"APP:{v_node['id']}"))
    else:
        tree_edges.add(tuple(sorted((f"APP:{u_node['id']}", f"APP:{v_node['id']}"))))
        parent_pt_map[v_node["idx"]] = u_node["pt"]
    push_neighbors(v_node)

cocok = len(master_edges & tree_edges)
print(f"Total MASTER edges: {len(master_edges)}, len: {master_len:.1f}m")
print(f"Total POHON BARU  : {len(tree_edges)}, len: {tree_len:.1f}m")
print(f"COCOK PERSIS      : {cocok}/{len(master_edges)} ({100*cocok/len(master_edges):.1f}%)")
print("Contoh edge yang masih berbeda:")
diff_m = list(master_edges - tree_edges)[:10]
for dm in diff_m:
    print("  Master only:", dm)

qgs.exitQgis()
