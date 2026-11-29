"""Modul validasi data input topologi jaringan listrik.

Memeriksa anomali geometri (null, kosong, tidak valid, panjang nol, tipe tidak sesuai)
dan duplikasi tanpa pernah mengubah data pada layer sumber.
"""

import math
import re
from typing import Any, Dict, List, Optional, Set, Tuple
from .config import HasilValidasi
from .crs_utils import buat_transformasi, pastikan_crs_layer

try:
    from qgis.core import (
        QgsCoordinateReferenceSystem,
        QgsFeature,
        QgsField,
        QgsFields,
        QgsGeometry,
        QgsPointXY,
        QgsVectorLayer,
        QgsWkbTypes,
    )
    from qgis.PyQt.QtCore import QMetaType, QVariant
except ImportError:
    QgsCoordinateReferenceSystem = None
    QgsFeature = None
    QgsField = None
    QgsFields = None
    QgsGeometry = None
    QgsPointXY = None
    QgsVectorLayer = None
    QgsWkbTypes = None
    QMetaType = None
    QVariant = None


_NILAI_ID_KOSONG = {
    "", "NULL", "NONE", "NAN", "N/A", "NA", "-", "--",
    "0", "00", "000", "0000", "000000000000", "TIDAK ADA",
}


def buat_field_qgis(
    nama: str,
    tipe: str = "string",
    len_field: int = 0,
    prec: int = 0,
) -> Any:
    """Membuat QgsField kompatibel Qt5/Qt6 tanpa pemotongan panjang teks (len=0 default)."""
    if QgsField is None:
        return None
    t_low = (tipe or "string").strip().lower()
    if t_low in ("int", "integer", "int64"):
        if QMetaType is not None and hasattr(QMetaType, "Type"):
            return QgsField(nama, QMetaType.Type.Int)
        return QgsField(nama, QVariant.Int if QVariant else 2)
    if t_low in ("double", "real", "float"):
        if QMetaType is not None and hasattr(QMetaType, "Type"):
            return QgsField(nama, QMetaType.Type.Double, prec=prec)
        return QgsField(nama, QVariant.Double if QVariant else 6, prec=prec)
    if QMetaType is not None and hasattr(QMetaType, "Type"):
        return QgsField(nama, QMetaType.Type.QString, len=max(0, int(len_field)))
    return QgsField(nama, QVariant.String if QVariant else 10, len=max(0, int(len_field)))


def _coerse_nilai_ke_field(val: Any, fld: Any) -> Any:
    """Menormalisasi nilai atribut agar sesuai dengan skema QgsField memori target."""
    if val is None:
        return None
    if hasattr(val, "isNull") and callable(val.isNull):
        try:
            if val.isNull():
                return None
        except Exception:
            pass

    tname = (fld.typeName() if hasattr(fld, "typeName") else "") or ""
    tname_low = tname.lower()
    is_num = fld.isNumeric() if hasattr(fld, "isNumeric") else False

    if "int" in tname_low:
        if isinstance(val, bool):
            return int(val)
        if isinstance(val, int):
            return val
        if isinstance(val, float):
            return int(val) if math.isfinite(val) else None
        try:
            return int(float(str(val).strip().replace(",", ".")))
        except Exception:
            return None

    if is_num or tname_low in ("double", "real", "float"):
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            f = float(val)
            return f if math.isfinite(f) else None
        try:
            f = float(str(val).strip().replace(",", "."))
            return f if math.isfinite(f) else None
        except Exception:
            return None

    if "date" in tname_low or "time" in tname_low:
        return val

    # Kolom teks / lainnya
    s_val = str(val) if not isinstance(val, str) else val
    max_len = fld.length() if hasattr(fld, "length") else 0
    if max_len and max_len > 0 and len(s_val) > max_len:
        s_val = s_val[:max_len]
    return s_val


def tambah_fitur_memori_aman(
    layer_mem: Any,
    daftar_fitur: List[Any],
    batch_size: int = 10000,
) -> int:
    """Menambahkan fitur ke memory layer secara batch dengan fallback normalisasi jika gagal."""
    if layer_mem is None or not daftar_fitur:
        return 0

    pr = layer_mem.dataProvider()
    fields = layer_mem.fields()
    n_fields = fields.count()
    fld_list = [fields.at(i) for i in range(n_fields)]

    def _buat_fitur_normal(f_asal: Any) -> Any:
        nf = QgsFeature(fields)
        g = f_asal.geometry() if hasattr(f_asal, "geometry") else None
        if g is not None and not g.isNull():
            nf.setGeometry(g)
        attrs = list(f_asal.attributes()) if hasattr(f_asal, "attributes") else []
        if len(attrs) < n_fields:
            attrs.extend([None] * (n_fields - len(attrs)))
        elif len(attrs) > n_fields:
            attrs = attrs[:n_fields]
        nf.setAttributes([_coerse_nilai_ke_field(attrs[i], fld_list[i]) for i in range(n_fields)])
        return nf

    total_ditambah = 0
    step = max(1, int(batch_size))
    for i in range(0, len(daftar_fitur), step):
        chunk = daftar_fitur[i:i + step]
        ok, added = pr.addFeatures(chunk)
        if ok and len(added) == len(chunk):
            total_ditambah += len(added)
            continue

        # Fallback per sub-batch kecil / per-fitur agar 1 baris anomali tidak membatalkan sisa batch
        for j in range(0, len(chunk), 250):
            sub = chunk[j:j + 250]
            sub_norm = [_buat_fitur_normal(f) for f in sub]
            ok_sub, added_sub = pr.addFeatures(sub_norm)
            if ok_sub and len(added_sub) == len(sub_norm):
                total_ditambah += len(added_sub)
                continue
            for nf in sub_norm:
                ok_1, added_1 = pr.addFeatures([nf])
                if ok_1 and added_1:
                    total_ditambah += len(added_1)

    layer_mem.updateExtents()
    return total_ditambah


def _daftar_kandidat_kolom_id(f_names_lower: List[str], jenis: Optional[str] = None) -> List[str]:
    """Mengembalikan urutan prioritas nama kolom identifier berdasarkan jenis layer."""
    jenis_upper = (jenis or "").upper()
    if jenis_upper == "APP":
        return [
            "idpelanggan", "id_pelanggan", "idpel", "kwh_serialnum", "no_meter",
            "nomor_meter", "app_id", "id_app", "gid", "assetnum", "tujdnumber",
            "ssotnumber", "nia", "externalrefid", "location", "description",
            "globalid", "objectid", "id",
        ]
    if jenis_upper == "JTR":
        return [
            "id_jtr", "kode_jtr", "segment_id", "description", "assetnum",
            "kode_hantaran", "tujdnumber", "ssotnumber", "name", "order_no",
            "globalid", "objectid", "id",
        ]
    if jenis_upper == "SLTR":
        return [
            "id_sltr", "id_stltr", "kode_sltr", "description", "assetnum",
            "idpelanggan", "kode_hantaran", "name", "order_no", "globalid",
            "objectid", "id",
        ]
    if jenis_upper == "GARDU":
        return [
            "kode_gardu", "nama_gardu", "gardu_id", "id_gardu", "no_gardu",
            "location_gardu", "description_gardu", "tujdnumber_gardu",
            "ssotnumber_gardu", "tujdnumber_trafo", "assetnum", "location",
            "description", "tujdnumber", "ssotnumber", "objectid", "id",
        ]
    if jenis_upper == "TIANG":
        return [
            "id_tiang", "kode_tiang", "kode_tiang_tr", "no_tiang", "description",
            "assetnum", "tujdnumber", "ssotnumber", "location", "objectid", "id",
        ]
    if "idpelanggan" in f_names_lower and "kwh_serialnum" in f_names_lower:
        return [
            "idpelanggan", "id_pelanggan", "idpel", "kwh_serialnum",
            "app_id", "id_app", "gid", "assetnum", "tujdnumber", "objectid", "id",
        ]
    if "id_stltr" in f_names_lower or "deret_sr" in f_names_lower:
        return [
            "id_sltr", "id_stltr", "description", "assetnum",
            "idpelanggan", "objectid", "id",
        ]
    if "type_jtr" in f_names_lower or "ukuran_penghantar_tr" in f_names_lower:
        return [
            "id_jtr", "kode_jtr", "description", "assetnum",
            "tujdnumber", "ssotnumber", "objectid", "id",
        ]
    return [
        "id_gardu", "id_jtr", "id_sltr", "id_app", "idpelanggan", "id_pelanggan",
        "idpel", "no_meter", "nomor_meter", "app_id", "kode_jtr", "segment_id",
        "id_stltr", "kode_sltr", "description", "assetnum", "tujdnumber",
        "ssotnumber", "nia", "kode_gardu", "nama_gardu", "location_gardu",
        "gardu_id", "location_g", "location", "no_gardu", "globalid", "objectid", "id",
    ]


def tentukan_daftar_indeks_id(
    fields: Any,
    field_id: Optional[str] = None,
    jenis: Optional[str] = None,
) -> List[int]:
    """Menentukan daftar indeks kolom kandidat ID sekali per layer agar pembacaan massal cepat."""
    if fields is None:
        return []
    f_names = [f.name() for f in fields]
    f_names_lower = [n.lower() for n in f_names]
    hasil: List[int] = []
    if field_id:
        idx_exp = fields.indexOf(field_id)
        if idx_exp != -1:
            hasil.append(idx_exp)
    for k in _daftar_kandidat_kolom_id(f_names_lower, jenis=jenis):
        if k in f_names_lower:
            idx = f_names_lower.index(k)
            if idx not in hasil:
                hasil.append(idx)
    return hasil


def bangun_skema_gabungan(
    fields_dasar: Any,
    daftar_fitur_asal: Optional[List[Any]] = None,
) -> Tuple[Any, List[Tuple[int, int]], Dict[str, int]]:
    """Menggabungkan kolom output plugin dengan seluruh kolom asli dari fitur sumber secara non-destruktif."""
    if QgsFields is None:
        return fields_dasar, [], {}

    fields_out = QgsFields()
    dipakai_lower: Set[str] = set()
    for fld in fields_dasar:
        fields_out.append(QgsField(fld))
        dipakai_lower.add(fld.name().lower())

    peta_salin: List[Tuple[int, int]] = []
    peta_nama_lower: Dict[str, int] = {
        fields_out.at(i).name().lower(): i for i in range(fields_out.count())
    }

    fitur_contoh = None
    for f in (daftar_fitur_asal or ()):
        if f is not None and hasattr(f, "fields") and f.fields().count() > 0:
            fitur_contoh = f
            break

    if fitur_contoh is not None:
        src_fields = fitur_contoh.fields()
        for s_idx in range(src_fields.count()):
            sf = src_fields.at(s_idx)
            s_low = sf.name().lower()
            tname_low = (sf.typeName() if hasattr(sf, "typeName") else "").lower()
            # Hindari bentrok primary-key 'fid' pada GeoPackage serta kolom biner/blob
            if s_low == "fid" or any(b in tname_low for b in ("binary", "blob", "bytearray")):
                continue
            nama_tujuan = sf.name()
            if s_low in dipakai_lower:
                nama_tujuan = f"{sf.name()}_ASLI"
                if nama_tujuan.lower() in dipakai_lower:
                    continue
            nf = QgsField(sf)
            nf.setName(nama_tujuan)
            # Hilangkan batasan panjang pada kolom teks agar QgsMemoryProvider tidak membatalkan batch fitur
            is_num = nf.isNumeric() if hasattr(nf, "isNumeric") else False
            if not is_num and ("str" in tname_low or "text" in tname_low or "char" in tname_low or nf.length() > 0):
                if "date" not in tname_low and "time" not in tname_low:
                    nf.setLength(0)
            fields_out.append(nf)
            dst_idx = fields_out.count() - 1
            dipakai_lower.add(nama_tujuan.lower())
            peta_salin.append((s_idx, dst_idx))
            peta_nama_lower[nama_tujuan.lower()] = dst_idx
            peta_nama_lower.setdefault(s_low, dst_idx)

    return fields_out, peta_salin, peta_nama_lower


def susun_atribut_dengan_asal(
    total_fields: int,
    nilai_dasar: List[Any],
    fitur_asal: Any = None,
    peta_salin: Optional[List[Tuple[int, int]]] = None,
    peta_nama_lower: Optional[Dict[str, int]] = None,
    override_asal: Optional[Dict[str, Any]] = None,
) -> List[Any]:
    """Menyusun daftar nilai atribut lengkap berisi nilai plugin diikuti nilai atribut fitur asli."""
    attrs: List[Any] = [None] * max(total_fields, len(nilai_dasar))
    for i, v in enumerate(nilai_dasar):
        attrs[i] = v

    if fitur_asal is not None and peta_salin and hasattr(fitur_asal, "attribute"):
        for s_idx, dst_idx in peta_salin:
            if dst_idx < len(attrs):
                try:
                    attrs[dst_idx] = fitur_asal.attribute(s_idx)
                except Exception:
                    pass

    if override_asal and peta_nama_lower:
        for k_low, val in override_asal.items():
            dst_idx = peta_nama_lower.get(k_low)
            if dst_idx is not None and dst_idx >= len(nilai_dasar) and dst_idx < len(attrs):
                if attrs[dst_idx] is None:
                    attrs[dst_idx] = val

    return attrs


def _nilai_id_valid(val: Any) -> Any:
    """Mengembalikan nilai ID terbersihkan atau None jika merupakan placeholder kosong."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, str):
        s = val.strip()
        if s.upper() in _NILAI_ID_KOSONG:
            return None
        return s
    s = str(val).strip()
    if s.upper() in _NILAI_ID_KOSONG:
        return None
    return val


def resolve_id_fitur(feature: Any, indeks_kandidat: List[int]) -> Any:
    """Mengambil nilai ID pertama yang valid menggunakan indeks kolom pre-computed."""
    if indeks_kandidat and hasattr(feature, "attribute"):
        for idx_k in indeks_kandidat:
            bersih = _nilai_id_valid(feature.attribute(idx_k))
            if bersih is not None:
                return bersih
    return feature.id() if hasattr(feature, "id") else None


def ambil_nilai_id(feature: Any, field_id: Optional[str] = None, jenis: Optional[str] = None) -> Any:
    """Mengambil nilai identifier fitur dengan fallback ke kandidat nama kolom PLN atau fid jika kosong."""
    if field_id and hasattr(feature, "fields") and feature.fields().indexOf(field_id) != -1:
        bersih = _nilai_id_valid(feature[field_id])
        if bersih is not None:
            return bersih

    if hasattr(feature, "fields"):
        f_names = [f.name() for f in feature.fields()]
        f_names_lower = [n.lower() for n in f_names]
        for k in _daftar_kandidat_kolom_id(f_names_lower, jenis=jenis):
            if k in f_names_lower:
                idx = f_names_lower.index(k)
                bersih = _nilai_id_valid(feature[f_names[idx]])
                if bersih is not None:
                    return bersih

    return feature.id() if hasattr(feature, "id") else None


def _parse_koordinat_aman(val: Any) -> Optional[float]:
    """Mengonversi angka atau string koordinat (termasuk koma desimal lokal) menjadi float."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    s = re.sub(r"[°\s]+$", "", str(val).strip())
    if not s or s.upper() in ("NULL", "NONE", "NAN", "-"):
        return None
    if "," in s and "." not in s:
        s = s.replace(",", ".") if s.count(",") == 1 else s.replace(",", "")
    elif "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    try:
        f = float(s)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


def _tentukan_indeks_kolom_koordinat(fields: Any) -> Tuple[List[int], List[int]]:
    """Menentukan indeks kandidat kolom Y/Lintang dan X/Bujur pada sebuah layer."""
    if fields is None:
        return [], []
    norm_to_idx: Dict[str, int] = {}
    for i in range(fields.count()):
        norm = re.sub(r"[^a-z0-9]", "", fields.at(i).name().lower())
        if norm and norm not in norm_to_idx:
            norm_to_idx[norm] = i
    lat_kands = ["lat", "latitude", "latitudey", "y", "lintang", "koordinaty"]
    lon_kands = ["long", "lon", "lng", "longitude", "longitudex", "longitudey", "x", "bujur", "koordinatx"]
    return (
        [norm_to_idx[k] for k in lat_kands if k in norm_to_idx],
        [norm_to_idx[k] for k in lon_kands if k in norm_to_idx],
    )


def _coba_rekonstruksi_titik(
    feature: Any,
    indeks_lat: List[int],
    indeks_lon: List[int],
    transform_wgs_ke_layer: Any = None,
) -> Optional[Any]:
    """Membangun QgsGeometry titik dari atribut LAT/LONG bila geometri sumber kosong atau (0, 0)."""
    if QgsGeometry is None or QgsPointXY is None or not indeks_lat or not indeks_lon:
        return None
    lat_v = None
    lon_v = None
    for iy in indeks_lat:
        v = _parse_koordinat_aman(feature.attribute(iy))
        if v is not None:
            lat_v = v
            break
    for ix in indeks_lon:
        v = _parse_koordinat_aman(feature.attribute(ix))
        if v is not None:
            lon_v = v
            break
    if lat_v is None or lon_v is None or (abs(lat_v) < 1e-6 and abs(lon_v) < 1e-6):
        return None

    # Auto-swap bila pengguna menukar kolom Lintang dan Bujur untuk wilayah Indonesia
    if 90.0 < abs(lat_v) <= 180.0 and abs(lon_v) <= 90.0:
        lat_v, lon_v = lon_v, lat_v

    geom_baru = QgsGeometry.fromPointXY(QgsPointXY(lon_v, lat_v))
    if abs(lon_v) <= 180.0 and abs(lat_v) <= 90.0 and transform_wgs_ke_layer is not None:
        try:
            geom_baru.transform(transform_wgs_ke_layer)
        except Exception:
            pass
    return geom_baru


def validasi_data(
    layer: Any,
    jenis: str,
    field_id: Optional[str] = None,
) -> HasilValidasi:
    """Memvalidasi layer vektor input dan menyaring data bermasalah tanpa menyentuh sumber."""
    hasil = HasilValidasi()
    if layer is None:
        hasil.bermasalah.append({
            "fid": None,
            "id_asal": None,
            "jenis": jenis,
            "alasan": "Layer tidak diberikan (None)",
        })
        return hasil

    if hasattr(layer, "isValid") and not layer.isValid():
        hasil.bermasalah.append({
            "fid": None,
            "id_asal": None,
            "jenis": jenis,
            "alasan": "Layer tidak valid atau tidak dapat diakses",
        })
        return hasil

    jenis_upper = jenis.upper()
    tipe_diharapkan_point = jenis_upper in ("GARDU", "APP", "TIANG")
    tipe_diharapkan_line = jenis_upper in ("JTR", "SLTR")

    fields_lyr = layer.fields() if hasattr(layer, "fields") else None
    indeks_id_kandidat = tentukan_daftar_indeks_id(fields_lyr, field_id=field_id, jenis=jenis_upper)
    indeks_lat, indeks_lon = (
        _tentukan_indeks_kolom_koordinat(fields_lyr) if tipe_diharapkan_point else ([], [])
    )
    tr_wgs_ke_layer = None
    if tipe_diharapkan_point and indeks_lat and indeks_lon and QgsCoordinateReferenceSystem is not None:
        crs_eff = pastikan_crs_layer(layer)
        if crs_eff is not None and not crs_eff.isGeographic():
            tr_wgs_ke_layer = buat_transformasi(QgsCoordinateReferenceSystem("EPSG:4326"), crs_eff)

    kumpulan_kunci_unik: Set[Tuple[Any, Any]] = set()
    fitur_iter = layer.getFeatures() if hasattr(layer, "getFeatures") else []

    for f in fitur_iter:
        fid = f.id()
        val_id = resolve_id_fitur(f, indeks_id_kandidat)
        if val_id is None:
            val_id = fid

        geom = f.geometry()

        # Cek titik nol (0, 0) atau geometri kosong -> rekonstruksi non-destruktif dari kolom koordinat
        geometri_nol = False
        if (
            tipe_diharapkan_point
            and QgsWkbTypes is not None
            and geom is not None
            and not geom.isNull()
            and not geom.isEmpty()
            and geom.type() == QgsWkbTypes.PointGeometry
            and not geom.isMultipart()
        ):
            pt_0 = geom.asPoint()
            if abs(pt_0.x()) < 1e-6 and abs(pt_0.y()) < 1e-6:
                geometri_nol = True

        if geom is None or geom.isNull() or geom.isEmpty():
            geom_rebuilt = (
                _coba_rekonstruksi_titik(f, indeks_lat, indeks_lon, tr_wgs_ke_layer)
                if tipe_diharapkan_point
                else None
            )
            if geom_rebuilt is not None and not geom_rebuilt.isNull() and not geom_rebuilt.isEmpty():
                f = QgsFeature(f)
                f.setGeometry(geom_rebuilt)
                geom = geom_rebuilt
            else:
                hasil.bermasalah.append({
                    "fid": fid,
                    "id_asal": val_id,
                    "jenis": jenis,
                    "alasan": "Geometri null atau kosong",
                })
                continue
        elif geometri_nol and tipe_diharapkan_point:
            geom_rebuilt = _coba_rekonstruksi_titik(f, indeks_lat, indeks_lon, tr_wgs_ke_layer)
            if geom_rebuilt is not None and not geom_rebuilt.isNull() and not geom_rebuilt.isEmpty():
                f = QgsFeature(f)
                f.setGeometry(geom_rebuilt)
                geom = geom_rebuilt

        if QgsWkbTypes is not None:
            tipe_geom = geom.type()
            # Dukung layer GARDU bertipe poligon (mis. GARDU_DISTRIBUSI MultiPolygon) non-destruktif
            if jenis_upper == "GARDU" and tipe_geom == QgsWkbTypes.PolygonGeometry:
                geom_pt = geom.pointOnSurface()
                if geom_pt is None or geom_pt.isNull() or geom_pt.isEmpty():
                    geom_pt = geom.centroid()
                if geom_pt is not None and not geom_pt.isNull() and not geom_pt.isEmpty():
                    f = QgsFeature(f)
                    f.setGeometry(geom_pt)
                    geom = geom_pt
                    tipe_geom = geom.type()

            if tipe_diharapkan_point and tipe_geom != QgsWkbTypes.PointGeometry:
                hasil.bermasalah.append({
                    "fid": fid,
                    "id_asal": val_id,
                    "jenis": jenis,
                    "alasan": f"Tipe geometri bukan titik (tipe WKB: {geom.wkbType()})",
                })
                continue

            if tipe_diharapkan_line and tipe_geom != QgsWkbTypes.LineGeometry:
                hasil.bermasalah.append({
                    "fid": fid,
                    "id_asal": val_id,
                    "jenis": jenis,
                    "alasan": f"Tipe geometri bukan garis (tipe WKB: {geom.wkbType()})",
                })
                continue

            # Jalur cepat untuk titik tunggal valid tanpa overhead GEOS/WKT
            if tipe_geom == QgsWkbTypes.PointGeometry and not geom.isMultipart():
                pt_c = geom.asPoint()
                if not (math.isfinite(pt_c.x()) and math.isfinite(pt_c.y())):
                    hasil.bermasalah.append({
                        "fid": fid,
                        "id_asal": val_id,
                        "jenis": jenis,
                        "alasan": "Geometri tidak valid menurut aturan GEOS",
                    })
                    continue
                kunci = (val_id, (round(pt_c.x(), 4), round(pt_c.y(), 4)))
                if kunci in kumpulan_kunci_unik:
                    hasil.bermasalah.append({
                        "fid": fid,
                        "id_asal": val_id,
                        "jenis": jenis,
                        "alasan": "Duplikat (ID dan geometri identik dengan fitur sebelumnya)",
                    })
                    continue
                kumpulan_kunci_unik.add(kunci)
                hasil.valid.append(f)
                continue

        if hasattr(geom, "isGeosValid") and not geom.isGeosValid():
            hasil.bermasalah.append({
                "fid": fid,
                "id_asal": val_id,
                "jenis": jenis,
                "alasan": "Geometri tidak valid menurut aturan GEOS",
            })
            continue

        if tipe_diharapkan_line and hasattr(geom, "length"):
            panjang = geom.length()
            if panjang <= 1e-7:
                hasil.bermasalah.append({
                    "fid": fid,
                    "id_asal": val_id,
                    "jenis": jenis,
                    "alasan": f"Garis berpanjang nol atau mendekati nol ({panjang:.6f} m)",
                })
                continue

        wkt_singkat = geom.asWkt(4) if hasattr(geom, "asWkt") else ""
        kunci = (val_id, wkt_singkat)
        if kunci in kumpulan_kunci_unik:
            hasil.bermasalah.append({
                "fid": fid,
                "id_asal": val_id,
                "jenis": jenis,
                "alasan": "Duplikat (ID dan geometri identik dengan fitur sebelumnya)",
            })
            continue

        kumpulan_kunci_unik.add(kunci)
        hasil.valid.append(f)

    return hasil
