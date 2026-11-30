from qgis.core import QgsApplication, QgsVectorLayer
import math

qgs = QgsApplication([], False)
qgs.initQgis()

l_sltr = QgsVectorLayer("SBJ0045/SBJ0045_SLTR.gpkg", "sltr", "ogr")
l_app = QgsVectorLayer("SBJ0045/SBJ0045_APP1.gpkg", "app", "ogr")

app_info = {}
for f in l_app.getFeatures():
    pt = f.geometry().asPoint()
    app_info[f["IDPELANGGAN"]] = (pt.x(), pt.y(), f["TIANG_TR"], f["DERET_PELANGGAN"])

target_pairs = [
    ('232110047301', '232111101181'),
    ('232111135821', '232111207287'),
    ('232111135821', '232111231272'),
]

for a, b in target_pairs:
    print(f"Pair {a} <-> {b}:")
    print(f"  {a}: {app_info.get(a)}")
    print(f"  {b}: {app_info.get(b)}")

# Cek SLTR fitur untuk IDPELANGGAN tersebut
for f in l_sltr.getFeatures():
    if f["IDPELANGGAN"] in ('232110047301', '232111101181', '232111135821', '232111207287', '232111231272'):
        print(f"  SLTR idpel={f['IDPELANGGAN']} | tiang={f['KODE_TIANG_TR']} | deret_sr={f['deret_sr']} | deret={f['deret']} | len={f.geometry().length():.1f}")

qgs.exitQgis()
