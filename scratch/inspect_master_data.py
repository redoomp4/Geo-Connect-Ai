from qgis.core import QgsApplication, QgsVectorLayer
import os

qgs = QgsApplication([], False)
qgs.initQgis()

# Cek SBJ0045 dulu
for name in ["SBJ0045_GARDU.gpkg", "SBJ0045_TIANG.gpkg", "SBJ0045_JTR.gpkg", "SBJ0045_SLTR.gpkg", "SBJ0045_APP1.gpkg"]:
    p = os.path.join("SBJ0045", name)
    if os.path.exists(p):
        l = QgsVectorLayer(p, name, "ogr")
        print(f"SBJ0045/{name}: count={l.featureCount()}, fields={[f.name() for f in l.fields()]}")
        feats = list(l.getFeatures())[:3]
        for ft in feats:
            print("  sample:", dict(zip([f.name() for f in l.fields()], ft.attributes())) if len(l.fields()) < 15 else {f.name(): ft[f.name()] for f in list(l.fields())[:8]})

# Cek MyProject1.gdb layer list
from osgeo import ogr
ds = ogr.Open("MyProject1.gdb")
if ds:
    print("\nMyProject1.gdb layers:")
    for i in range(ds.GetLayerCount()):
        lyr = ds.GetLayerByIndex(i)
        print(f"  - {lyr.GetName()}: count={lyr.GetFeatureCount()}, geom={ogr.GeometryTypeToName(lyr.GetGeomType())}")

qgs.exitQgis()
