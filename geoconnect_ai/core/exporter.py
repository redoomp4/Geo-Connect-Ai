import os
from typing import Any, Dict, List, Optional, Tuple

try:
    from osgeo import gdal
    from qgis.core import (
        QgsCoordinateReferenceSystem,
        QgsProject,
        QgsVectorFileWriter,
        QgsVectorLayer,
    )
except ImportError:
    gdal = None
    QgsCoordinateReferenceSystem = None
    QgsProject = None
    QgsVectorFileWriter = None
    QgsVectorLayer = None


FORMAT_DRIVERS = {
    "GPKG": ("GPKG", ".gpkg"),
    "SHP": ("ESRI Shapefile", ".shp"),
    "GEOJSON": ("GeoJSON", ".geojson"),
    "GDB": ("OpenFileGDB", ".gdb"),
}


def cek_dukungan_tulis_gdb() -> Tuple[bool, str]:
    if gdal is None:
        return False, "GDAL tidak dapat dimuat."

    driver = gdal.GetDriverByName("OpenFileGDB")
    if driver is None:
        return (
            False,
            "Driver OpenFileGDB tidak ditemukan pada instalasi GDAL ini. "
            "Disarankan menggunakan format GeoPackage (.gpkg).",
        )

    dcap_create = driver.GetMetadataItem(gdal.DCAP_CREATE)
    if dcap_create == "YES":
        return True, "Driver OpenFileGDB mendukung operasi penulisan."

    return (
        False,
        "Driver OpenFileGDB pada versi GDAL ini bersifat read-only (butuh GDAL >= 3.6). "
        "Silakan pilih format GeoPackage (.gpkg) sebagai alternatif standar industri.",
    )


def ekspor_layer(
    layer: Any,
    output_path: str,
    format_nama: str = "GPKG",
    crs_target: Optional[Any] = None,
) -> Tuple[bool, str]:
    if layer is None or not hasattr(layer, "isValid") or not layer.isValid():
        return False, "Layer sumber tidak valid atau kosong."

    if QgsVectorFileWriter is None:
        return False, "QgsVectorFileWriter tidak tersedia."

    fmt_key = format_nama.upper()
    if fmt_key not in FORMAT_DRIVERS:
        return False, f"Format ekspor tidak dikenal: {format_nama}"

    driver_name, default_ext = FORMAT_DRIVERS[fmt_key]

    if fmt_key == "GDB":
        bisa_gdb, pesan_gdb = cek_dukungan_tulis_gdb()
        if not bisa_gdb:
            return False, pesan_gdb

    parent_dir = os.path.dirname(os.path.abspath(output_path))
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)

    crs_ekspor = crs_target or layer.crs()
    transform_context = (
        QgsProject.instance().transformContext() if QgsProject else None
    )

    try:
        options = QgsVectorFileWriter.SaveVectorOptions()
        options.driverName = driver_name
        options.fileEncoding = "UTF-8"
        if transform_context is not None:
            options.transformContext = transform_context

        if fmt_key == "GPKG" and os.path.exists(output_path):
            action_val = getattr(
                getattr(QgsVectorFileWriter, "ActionOnExistingFile", None),
                "CreateOrOverwriteLayer",
                1,
            )
            options.actionOnExistingFile = action_val
            options.layerName = layer.name()

        ret = QgsVectorFileWriter.writeAsVectorFormatV3(
            layer,
            output_path,
            transform_context,
            options,
        )

        err_code = ret[0] if isinstance(ret, (tuple, list)) else ret
        err_msg = ret[1] if isinstance(ret, (tuple, list)) and len(ret) > 1 else ""

        is_no_error = (err_code == 0) or (
            hasattr(QgsVectorFileWriter, "WriterError")
            and err_code == getattr(QgsVectorFileWriter.WriterError, "NoError", 0)
        )

        if is_no_error:
            return True, f"Berhasil mengekspor layer ke {output_path}"
        return False, f"Gagal mengekspor layer: {err_msg} (Kode: {err_code})"

    except Exception as e:
        try:
            options_v2 = QgsVectorFileWriter.SaveVectorOptions()
            options_v2.driverName = driver_name
            options_v2.fileEncoding = "UTF-8"
            ret_v2 = QgsVectorFileWriter.writeAsVectorFormatV2(
                layer,
                output_path,
                transform_context,
                options_v2,
            )
            err_code_v2 = ret_v2[0] if isinstance(ret_v2, (tuple, list)) else ret_v2
            if err_code_v2 == 0:
                return True, f"Berhasil mengekspor layer ke {output_path}"
            return False, f"Gagal mengekspor: Kode error {err_code_v2}"
        except Exception as e_fallback:
            return False, f"Pengecualian saat mengekspor layer: {str(e_fallback)}"


def ekspor_semua_hasil(
    hasil_pipeline: Any,
    folder_atau_file: str,
    format_nama: str = "GPKG",
    crs_target: Optional[Any] = None,
) -> Dict[str, Tuple[bool, str]]:
    hasil_ekspor = {}
    daftar_layer = [
        ("JTR_Final", hasil_pipeline.layer_jtr_snapped),
        ("SLTR_Final", hasil_pipeline.layer_sltr_usulan),
        ("APP_Anomali", hasil_pipeline.layer_app_anomali),
        ("Tiang_TR", getattr(hasil_pipeline, "layer_tiang_hasil", None)),
        ("Gardu_Distribusi", getattr(hasil_pipeline, "layer_gardu_hasil", None)),
    ]

    fmt_key = format_nama.upper()
    _, ext = FORMAT_DRIVERS.get(fmt_key, ("GPKG", ".gpkg"))

    if fmt_key == "GPKG" and folder_atau_file.lower().endswith(".gpkg"):
        gpkg_path = folder_atau_file
        for nama, lyr in daftar_layer:
            if lyr is not None:
                sukses, msg = ekspor_layer(lyr, gpkg_path, "GPKG", crs_target)
                hasil_ekspor[nama] = (sukses, msg)
        return hasil_ekspor

    if fmt_key == "GDB" and folder_atau_file.lower().endswith(".gdb"):
        gdb_path = folder_atau_file
        for nama, lyr in daftar_layer:
            if lyr is not None:
                sukses, msg = ekspor_layer(lyr, gdb_path, "GDB", crs_target)
                hasil_ekspor[nama] = (sukses, msg)
        return hasil_ekspor

    folder_tujuan = folder_atau_file
    os.makedirs(folder_tujuan, exist_ok=True)

    for nama, lyr in daftar_layer:
        if lyr is not None:
            file_path = os.path.join(folder_tujuan, f"{nama}{ext}")
            sukses, msg = ekspor_layer(lyr, file_path, fmt_key, crs_target)
            hasil_ekspor[nama] = (sukses, msg)

    return hasil_ekspor


def simpan_dan_muat_permanen_gpkg(
    daftar_entri: List[Tuple[str, str, str, Any, Optional[Any]]],
    gpkg_path: str,
    crs_target: Optional[Any] = None,
) -> Tuple[Dict[str, Any], Optional[str]]:
    if QgsVectorFileWriter is None or QgsVectorLayer is None:
        return {}, "QgsVectorFileWriter atau QgsVectorLayer tidak tersedia."

    entri_valid = [
        (k, tbl, tampil, lyr, fn)
        for k, tbl, tampil, lyr, fn in daftar_entri
        if lyr is not None and hasattr(lyr, "isValid") and lyr.isValid()
    ]
    if not entri_valid:
        return {}, "Tidak ada layer valid untuk disimpan permanen."

    abs_gpkg = os.path.abspath(gpkg_path)
    parent_dir = os.path.dirname(abs_gpkg)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)

    for ext_samping in ("", "-wal", "-shm"):
        p_hapus = abs_gpkg + ext_samping
        if os.path.exists(p_hapus):
            try:
                os.remove(p_hapus)
            except OSError:
                pass

    transform_context = QgsProject.instance().transformContext() if QgsProject else None
    hasil_layers: Dict[str, Any] = {}
    action_enum = getattr(QgsVectorFileWriter, "ActionOnExistingFile", None)
    act_overwrite_file = getattr(action_enum, "CreateOrOverwriteFile", 0)
    act_overwrite_layer = getattr(action_enum, "CreateOrOverwriteLayer", 1)

    for idx_e, (kunci, nama_tabel, nama_tampil, layer_mem, fungsi_style) in enumerate(entri_valid):
        try:
            options = QgsVectorFileWriter.SaveVectorOptions()
            options.driverName = "GPKG"
            options.fileEncoding = "UTF-8"
            options.layerName = nama_tabel
            if transform_context is not None:
                options.transformContext = transform_context
            if crs_target is not None and hasattr(layer_mem, "crs") and crs_target != layer_mem.crs():
                try:
                    from qgis.core import QgsCoordinateTransform
                    options.ct = QgsCoordinateTransform(layer_mem.crs(), crs_target, QgsProject.instance())
                except Exception:
                    pass
            options.actionOnExistingFile = (
                act_overwrite_file if idx_e == 0 else act_overwrite_layer
            )

            ret = QgsVectorFileWriter.writeAsVectorFormatV3(
                layer_mem,
                abs_gpkg,
                transform_context,
                options,
            )
            err_code = ret[0] if isinstance(ret, (tuple, list)) else ret
            err_msg = ret[1] if isinstance(ret, (tuple, list)) and len(ret) > 1 else ""
            is_no_error = (err_code == 0) or (
                hasattr(QgsVectorFileWriter, "WriterError")
                and err_code == getattr(QgsVectorFileWriter.WriterError, "NoError", 0)
            )
            if not is_no_error:
                return {}, f"Gagal menulis tabel '{nama_tabel}' ke GPKG: {err_msg} (Kode: {err_code})"

            lyr_disk = QgsVectorLayer(f"{abs_gpkg}|layername={nama_tabel}", nama_tampil, "ogr")
            if lyr_disk is None or not lyr_disk.isValid():
                return {}, f"Gagal memuat ulang layer disk '{nama_tabel}' dari {abs_gpkg}"

            if fungsi_style is not None:
                try:
                    fungsi_style(lyr_disk)
                except Exception:
                    pass
            try:
                if hasattr(lyr_disk, "saveStyleToDatabaseV2"):
                    lyr_disk.saveStyleToDatabaseV2(nama_tabel, "GeoConnect-AI", True, "")
                else:
                    lyr_disk.saveStyleToDatabase(nama_tabel, "GeoConnect-AI", True, "")
            except Exception:
                pass
            hasil_layers[kunci] = lyr_disk
        except Exception as exc:
            return {}, f"Kesalahan saat menyimpan '{nama_tabel}' ke GPKG: {exc}"

    return hasil_layers, None
