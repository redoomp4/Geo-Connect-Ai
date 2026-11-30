from qgis.core import QgsApplication, QgsVectorLayer
from collections import Counter, defaultdict
import math

qgs = QgsApplication([], False)
qgs.initQgis()

l_sltr = QgsVectorLayer("SBJ0045/SBJ0045_SLTR.gpkg", "sltr", "ogr")
l_app = QgsVectorLayer("SBJ0045/SBJ0045_APP1.gpkg", "app", "ogr")
l_tiang = QgsVectorLayer("SBJ0045/SBJ0045_TIANG.gpkg", "tiang", "ogr")

# Hitung derajat koneksi setiap APP & Tiang di SLTR asli SBJ0045
app_pts = {}
app_attrs = {}
for f in l_app.getFeatures():
    pt = f.geometry().asPoint()
    app_pts[f["IDPELANGGAN"]] = (pt.x(), pt.y())
    app_attrs[f["IDPELANGGAN"]] = {
        "tiang": f["TIANG_TR"],
        "deret": f["DERET_PELANGGAN"],
        "sumber_awal": f["SUMBER_AWAL_SR"],
        "tiang_awal": f["TIANG_TR_AWAL"],
        "tiang_akhir": f["TIANG_TR_AKHIR"],
    }

tiang_pts = [(f["description"], f.geometry().asPoint().x(), f.geometry().asPoint().y()) for f in l_tiang.getFeatures()]

def nearest_node(x, y):
    best = None
    best_d = 999
    for pid, (ax, ay) in app_pts.items():
        d = math.hypot(x - ax, y - ay)
        if d < best_d:
            best_d = d
            best = ("APP", pid, d)
    for tid, tx, ty in tiang_pts:
        d = math.hypot(x - tx, y - ty)
        if d < best_d:
            best_d = d
            best = ("TIANG", tid, d)
    return best

out_deg = Counter()
in_deg = Counter()
deg_total = Counter()
edges = []

for f in l_sltr.getFeatures():
    g = f.geometry()
    pts = g.asMultiPolyline()[0] if g.isMultipart() else g.asPolyline()
    p0 = pts[0]
    p1 = pts[-1]
    n0 = nearest_node(p0.x(), p0.y())
    n1 = nearest_node(p1.x(), p1.y())
    edges.append((n0, n1, f["deret_sr"], f["SUMBER_AWAL"], f["KODE_TIANG_TR"], f["IDPELANGGAN"], len(pts)))
    if n0:
        out_deg[(n0[0], n0[1])] += 1
        deg_total[(n0[0], n0[1])] += 1
    if n1:
        in_deg[(n1[0], n1[1])] += 1
        deg_total[(n1[0], n1[1])] += 1

print("Total segmen SLTR:", len(edges))
print("Distribusi out_degree pada APP di MASTER:", Counter(v for (k, _), v in out_deg.items() if k == "APP"))
print("Distribusi in_degree pada APP di MASTER:", Counter(v for (k, _), v in in_deg.items() if k == "APP"))
print("Distribusi total_degree pada APP di MASTER:", Counter(v for (k, _), v in deg_total.items() if k == "APP"))
print("Distribusi jarak node ujung ke APP/Tiang:", [round(e[0][2], 3) for e in edges[:10]], [round(e[1][2], 3) for e in edges[:10]])
print("Contoh APP yang bercabang (out_deg > 1):")
for (k, pid), cnt in out_deg.items():
    if k == "APP" and cnt > 1:
        print(f"  APP {pid}: out={cnt}, attr={app_attrs.get(pid)}")
print("Contoh 15 edge di MASTER (n0 -> n1 | deret_sr | sumber_awal | kode_tiang | idpel | n_pts):")
for e in edges[:15]:
    print(f"  {e[0][0]}:{e[0][1]} -> {e[1][0]}:{e[1][1]} | deret={e[2]} | awal={e[3]} | tiang={e[4]} | idpel={e[5]} | pts={e[6]}")

qgs.exitQgis()
