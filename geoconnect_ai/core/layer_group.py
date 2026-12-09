import os
from typing import Any, List, Optional

try:
    from qgis.core import (
        QgsLayerTreeGroup,
        QgsProject,
        QgsVectorLayer,
    )
except ImportError:
    QgsLayerTreeGroup = None
    QgsProject = None
    QgsVectorLayer = None


AKHIRAN_GRUP = "_done"
NAMA_MASTER_DEFAULT = "GeoConnect-AI"


def tentukan_nama_master(layer_sumber: List[Any]) -> str:
    nama_list = []
    for lyr in layer_sumber:
        if lyr is None or not hasattr(lyr, "name"):
            continue
        nama = (lyr.name() or "").strip()
        if nama and nama not in nama_list:
            nama_list.append(nama)

    if not nama_list:
        return NAMA_MASTER_DEFAULT

    if len(nama_list) == 1:
        return nama_list[0].strip(" _-.") or NAMA_MASTER_DEFAULT

    prefix = os.path.commonprefix(nama_list)
    if not all(n == prefix or n[len(prefix):len(prefix) + 1] in "_- ." for n in nama_list):
        posisi = max(prefix.rfind(c) for c in "_- .")
        prefix = prefix[:posisi] if posisi > 0 else ""
    prefix = prefix.strip(" _-.")

    if len(prefix) >= 2:
        return prefix
    return nama_list[0].strip(" _-.") or NAMA_MASTER_DEFAULT


def _hapus_grup_lama(root: Any, prj: Any, nama_group: str) -> None:
    lama = root.findGroup(nama_group) if hasattr(root, "findGroup") else None
    while lama is not None:
        for node in lama.findLayers():
            lyr = node.layer()
            if lyr is not None:
                prj.removeMapLayer(lyr.id())
        parent = lama.parent() or root
        parent.removeChildNode(lama)
        lama = root.findGroup(nama_group)


def hapus_grup_hasil_lama(project: Optional[Any] = None, nama_master: Optional[str] = None) -> None:
    prj = project or (QgsProject.instance() if QgsProject else None)
    if prj is None:
        return
    root = prj.layerTreeRoot()
    if root is None:
        return
    master = (nama_master or "").strip() or NAMA_MASTER_DEFAULT
    _hapus_grup_lama(root, prj, f"{master}{AKHIRAN_GRUP}")


def kelompokkan_layer(
    layer_jtr_snapped: Optional[Any],
    layer_dangling: Optional[Any],
    layer_app_anomali: Optional[Any],
    layer_sltr_usulan: Optional[Any],
    project: Optional[Any] = None,
    layer_gardu_hasil: Optional[Any] = None,
    layer_tiang_hasil: Optional[Any] = None,
    nama_master: Optional[str] = None,
    layer_jaringan_gabungan: Optional[Any] = None,
) -> Optional[Any]:
    prj = project or (QgsProject.instance() if QgsProject else None)
    if prj is None:
        return None

    root = prj.layerTreeRoot()
    if root is None:
        return None

    master = (nama_master or "").strip() or NAMA_MASTER_DEFAULT
    nama_group = f"{master}{AKHIRAN_GRUP}"

    _hapus_grup_lama(root, prj, nama_group)

    group = root.insertGroup(0, nama_group)

    if layer_jaringan_gabungan is not None and hasattr(layer_jaringan_gabungan, "isValid") and layer_jaringan_gabungan.isValid():
        urutan_layer = [
            layer_app_anomali,
            layer_tiang_hasil,
            layer_gardu_hasil,
            layer_jaringan_gabungan,
        ]
    else:
        urutan_layer = [
            layer_app_anomali,
            layer_tiang_hasil,
            layer_gardu_hasil,
            layer_sltr_usulan,
            layer_jtr_snapped,
        ]

    for lyr in urutan_layer:
        if lyr is not None and hasattr(lyr, "isValid") and lyr.isValid():
            prj.addMapLayer(lyr, False)
            group.addLayer(lyr)

    return group
