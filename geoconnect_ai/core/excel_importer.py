"""Modul impor koordinat Excel (.xlsx/.xls) & CSV menjadi layer GIS bersimbol PLN.

Mendukung dua pola utama data PLN di lapangan:
1. Format ekspor SINCAL multi-sheet (`Node`, `Line`, `TwoWindingTransformer`, `Load`),
   seperti `SBJ0055.xlsx` -> otomatis membentuk 5 layer bersimbol (Gardu, APP, Tiang, JTR, SLTR).
2. Format tabel koordinat tim lapangan / ekspor MASTER (satu sheet atau banyak sheet)
   dengan deteksi kolom koordinat (LAT/LONG/X/Y/WKT), pemisahan jenis aset
   (Gardu, Tiang, APP, JTR, SLTR), dan penerapan simbol PLN otomatis.
"""

import csv
import math
import os
import re
from typing import Any, Dict, List, Optional, Tuple

try:
    from qgis.core import (
        QgsCoordinateReferenceSystem,
        QgsFeature,
        QgsField,
        QgsFields,
        QgsGeometry,
        QgsPointXY,
        QgsProject,
        QgsVectorLayer,
    )
    from qgis.PyQt.QtCore import QVariant
except ImportError:
    QgsCoordinateReferenceSystem = None
    QgsFeature = None
    QgsField = None
    QgsFields = None
    QgsGeometry = None
    QgsPointXY = None
    QgsProject = None
    QgsVectorLayer = None
    QVariant = None

from .styler import terapkan_simbol_aset_pln
from .validator import buat_field_qgis, tambah_fitur_memori_aman


def parse_angka_koordinat(val: Any) -> Optional[float]:
    """Mengonversi nilai koordinat Excel/CSV (termasuk koma desimal lokal) menjadi float valid."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    s = str(val).strip()
    if not s or s.lower() in ("null", "none", "nan", "-"):
        return None
    s = re.sub(r"[°\s]+$", "", s).strip()
    if "," in s and "." not in s:
        if s.count(",") == 1:
            s = s.replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    try:
        f = float(s)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


def _normalisasi_headers(raw_headers: Tuple[Any, ...]) -> List[str]:
    """Menormalisasi header tabel menjadi daftar nama kolom unik yang rapi."""
    hasil: List[str] = []
    terpakai = set()
    for idx, h in enumerate(raw_headers, start=1):
        nama = str(h).strip() if h is not None and str(h).strip() else f"KOLOM_{idx}"
        kandidat = nama
        n = 2
        while kandidat.lower() in terpakai:
            kandidat = f"{nama}_{n}"
            n += 1
        terpakai.add(kandidat.lower())
        hasil.append(kandidat)
    return hasil


def baca_sheets_excel_csv(file_path: str) -> Dict[str, Tuple[List[str], List[Tuple[Any, ...]]]]:
    """Membaca semua sheet dari berkas Excel (.xlsx/.xlsm), CSV, atau sub-layer OGR (.gdb/.gpkg)."""
    ext = os.path.splitext(file_path)[1].lower()
    hasil: Dict[str, Tuple[List[str], List[Tuple[Any, ...]]]] = {}

    if os.path.isdir(file_path) and ext == ".gdb":
        try:
            from osgeo import ogr
            nested_gdb = os.path.join(file_path, os.path.basename(file_path))
            buka_path = nested_gdb if os.path.isdir(nested_gdb) and ogr.Open(file_path) is None else file_path
            ds = ogr.Open(buka_path)
            if ds is not None:
                for li in range(ds.GetLayerCount()):
                    lyr = ds.GetLayer(li)
                    if lyr is None or lyr.GetFeatureCount() <= 0:
                        continue
                    defn = lyr.GetLayerDefn()
                    raw_names = [defn.GetFieldDefn(ci).GetName() for ci in range(defn.GetFieldCount())]
                    low_set = {re.sub(r"[^a-z0-9]", "", n.lower()) for n in raw_names}
                    butuh_wkt = "_GEOM_WKT" if not (low_set & {"lat", "latitude", "latitudey", "y"} and low_set & {"long", "lon", "lng", "longitude", "longitudex", "longitudey", "x"}) else None
                    headers = _normalisasi_headers(tuple(raw_names + (["_GEOM_WKT"] if butuh_wkt else [])))
                    data: List[Tuple[Any, ...]] = []
                    lyr.ResetReading()
                    feat = lyr.GetNextFeature()
                    while feat is not None:
                        row_vals = [feat.GetField(ci) for ci in range(defn.GetFieldCount())]
                        if butuh_wkt:
                            g_ref = feat.GetGeometryRef()
                            row_vals.append(g_ref.ExportToWkt() if g_ref is not None and not g_ref.IsEmpty() else None)
                        data.append(tuple(row_vals))
                        feat = lyr.GetNextFeature()
                    if data:
                        hasil[lyr.GetName()] = (headers, data)
                ds = None
                if hasil:
                    return hasil
        except Exception:
            pass

    if ext == ".csv":
        with open(file_path, "r", encoding="utf-8-sig", errors="replace", newline="") as f:
            sampel = f.read(4096)
            f.seek(0)
            delimiter = ","
            try:
                dialect = csv.Sniffer().sniff(sampel, delimiters=",;\t|")
                delimiter = dialect.delimiter
            except Exception:
                if sampel.count(";") > sampel.count(","):
                    delimiter = ";"
            reader = csv.reader(f, delimiter=delimiter)
            rows = list(reader)
            if rows:
                headers = _normalisasi_headers(tuple(rows[0]))
                data = [tuple(r) for r in rows[1:] if any(c is not None and str(c).strip() != "" for c in r)]
                hasil[os.path.splitext(os.path.basename(file_path))[0]] = (headers, data)
        return hasil

    if ext in (".xlsx", ".xlsm"):
        try:
            import openpyxl
            wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
            try:
                for name in wb.sheetnames:
                    ws = wb[name]
                    it = ws.iter_rows(values_only=True)
                    first_row = None
                    for row in it:
                        if row and any(c is not None and str(c).strip() != "" for c in row):
                            first_row = row
                            break
                    if not first_row:
                        continue
                    headers = _normalisasi_headers(first_row)
                    n_col = len(headers)
                    data: List[Tuple[Any, ...]] = []
                    for row in it:
                        if not row or not any(c is not None and str(c).strip() != "" for c in row):
                            continue
                        padded = list(row[:n_col]) + [None] * max(0, n_col - len(row))
                        data.append(tuple(padded))
                    hasil[name] = (headers, data)
                return hasil
            finally:
                wb.close()
        except ImportError:
            pass

    if QgsVectorLayer is not None:
        lyr = QgsVectorLayer(file_path, os.path.splitext(os.path.basename(file_path))[0], "ogr")
        if lyr.isValid():
            headers = [fld.name() for fld in lyr.fields()]
            data = [tuple(feat.attributes()) for feat in lyr.getFeatures()]
            hasil[lyr.name()] = (headers, data)
    return hasil


def deteksi_kolom_koordinat(headers: List[str]) -> Dict[str, Optional[str]]:
    """Mendeteksi kolom X/Bujur, Y/Lintang, awal-akhir garis, jenis aset, dan WKT."""
    norm_map: Dict[str, str] = {}
    for h in headers:
        norm = re.sub(r"[^a-z0-9]", "", h.lower())
        if norm and norm not in norm_map:
            norm_map[norm] = h

    def _cari(kandidat: List[str]) -> Optional[str]:
        for k in kandidat:
            if k in norm_map:
                return norm_map[k]
        return None

    return {
        "x": _cari(["long", "lon", "lng", "longitude", "longitudex", "longitudey", "x", "bujur", "koordinatx", "east", "easting"]),
        "y": _cari(["lat", "latitude", "latitudey", "y", "lintang", "koordinaty", "north", "northing"]),
        "x1": _cari(["x1", "xawal", "lonawal", "longawal", "lngawal", "lon1", "long1"]),
        "y1": _cari(["y1", "yawal", "latawal", "lat1"]),
        "x2": _cari(["x2", "xakhir", "lonakhir", "longakhir", "lngakhir", "lon2", "long2"]),
        "y2": _cari(["y2", "yakhir", "latakhir", "lat2"]),
        "wkt": _cari(["wkt", "geometry", "geom", "geomwkt"]),
        "jenis": _cari(["jenis", "tipe", "jenisaset", "feature", "kategori", "layer", "peran", "object", "assetclass", "assetgroup", "assettype", "type"]),
    }


def tebak_crs_dari_koordinat(pasangan_xy: List[Tuple[float, float]]) -> str:
    """Menebak kode EPSG dari nilai median koordinat agar tahan terhadap outlier baris."""
    valid_xy = [(abs(x), abs(y)) for x, y in pasangan_xy if abs(x) > 1e-6 or abs(y) > 1e-6]
    if not valid_xy:
        return "EPSG:4326"
    xs = sorted(x for x, _ in valid_xy)
    ys = sorted(y for _, y in valid_xy)
    med_x = xs[len(xs) // 2]
    med_y = ys[len(ys) // 2]
    if med_x <= 180.0 and med_y <= 90.0:
        return "EPSG:4326"
    if med_x >= 1_000_000.0 or med_y >= 10_000_000.0:
        return "EPSG:3857"
    return "EPSG:32750"


def deteksi_peran_dari_teks(teks: str) -> Optional[str]:
    """Mengklasifikasikan teks nama sheet/kolom menjadi GARDU, TIANG, APP, JTR, atau SLTR."""
    t = (teks or "").strip().lower()
    if not t:
        return None
    if any(k in t for k in ("sltr", "stltr", "stl-tr", "stl_tr", "sambungan rumah", "sambungan_rumah", "sambungan luar")) or t.startswith("sr_") or "_sr" in t or t == "sr":
        return "SLTR"
    if any(k in t for k in ("jtr", "sutr", "lvcable", "lv_cable", "sktr", "tegangan rendah", "tegangan_rendah", "low voltage")):
        return "JTR"
    if any(k in t for k in ("gardu", "trafo", "transformer", "ecostation", "scn")):
        return "GARDU"
    if any(k in t for k in ("tiang", "pole", "tumpu")):
        return "TIANG"
    if any(k in t for k in ("app", "kwh", "pelanggan", "idpel", "meter", "plg", "load")):
        return "APP"
    return None


def deteksi_peran_dari_kolom_master(headers: List[str]) -> Optional[str]:
    """Mendeteksi peran aset PLN dari ciri khas kolom ekspor MASTER FileGDB."""
    cols = {re.sub(r"[^a-z0-9]", "", h.lower()) for h in headers}
    if "idpelanggan" in cols and ("kwhserialnum" in cols or "deretpelanggan" in cols):
        return "APP"
    if "idstltr" in cols or "deretsr" in cols or "totaltarikansr" in cols:
        return "SLTR"
    if "typejtr" in cols or "ukuranpenghantartr" in cols:
        return "JTR"
    if "kapasitasbaru" in cols or "typegardu" in cols or "descriptiontrafo" in cols:
        return "GARDU"
    if "kodetiang" in cols or "kodetiangtr" in cols or "ukurantiang" in cols or "jenistiang" in cols:
        return "TIANG"
    return None


def is_format_sincal(sheets: Dict[str, Tuple[List[str], List[Tuple[Any, ...]]]]) -> bool:
    """Memeriksa apakah workbook Excel merupakan format multi-sheet SINCAL (seperti SBJ0055.xlsx)."""
    low_map = {k.lower(): v for k, v in sheets.items()}
    if "node" not in low_map or "line" not in low_map:
        return False
    node_headers = [h.lower() for h in low_map["node"][0]]
    line_headers = [h.lower() for h in low_map["line"][0]]
    ada_node_xy = ("name" in node_headers) and (
        ("lat" in node_headers and "lng" in node_headers)
        or ("lat" in node_headers and "long" in node_headers)
        or ("y" in node_headers and "x" in node_headers)
    )
    ada_line_ref = "node1" in line_headers and "node2" in line_headers
    return ada_node_xy and ada_line_ref


def _buat_qgs_fields_dari_kolom(headers: List[str], tipe_kolom: Optional[Dict[str, Any]] = None) -> Any:
    """Membuat QgsFields dari daftar header tabel dengan kolom teks tanpa batas panjang."""
    fields = QgsFields()
    str_t = QVariant.String if QVariant else 10
    dbl_t = QVariant.Double if QVariant else 6
    int_t = QVariant.Int if QVariant else 2
    for h in headers:
        t = (tipe_kolom or {}).get(h, str_t)
        if t == int_t:
            fields.append(buat_field_qgis(h, "int"))
        elif t == dbl_t:
            fields.append(buat_field_qgis(h, "double", prec=6))
        else:
            fields.append(buat_field_qgis(h, "string"))
    return fields


def _konversi_nilai_field(val: Any, tipe_qvar: Any) -> Any:
    if val is None:
        return None
    str_t = QVariant.String if QVariant else 10
    dbl_t = QVariant.Double if QVariant else 6
    int_t = QVariant.Int if QVariant else 2
    if tipe_qvar == int_t:
        try:
            return int(float(str(val).replace(",", ".")))
        except Exception:
            return None
    if tipe_qvar == dbl_t:
        return parse_angka_koordinat(val)
    return str(val)


def _infer_tipe_kolom(headers: List[str], rows: List[Tuple[Any, ...]]) -> Dict[str, Any]:
    str_t = QVariant.String if QVariant else 10
    dbl_t = QVariant.Double if QVariant else 6
    int_t = QVariant.Int if QVariant else 2
    hasil: Dict[str, Any] = {}
    sampel = rows[:200]
    for col_i, h in enumerate(headers):
        vals = [r[col_i] for r in sampel if col_i < len(r) and r[col_i] is not None and str(r[col_i]).strip() != ""]
        if not vals:
            hasil[h] = str_t
            continue
        # Kolom identifier PLN harus tetap String agar angka panjang (IDPELANGGAN 12 digit) tidak hilang
        h_low = re.sub(r"[^a-z0-9]", "", h.lower())
        if any(k in h_low for k in ("idpel", "kode", "assetnum", "serial", "tujd", "globalid", "gid", "name", "node")):
            hasil[h] = str_t
            continue
        if all(isinstance(v, bool) for v in vals):
            hasil[h] = str_t
        elif all(isinstance(v, int) and not isinstance(v, bool) for v in vals):
            hasil[h] = int_t
        elif all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals):
            hasil[h] = dbl_t
        else:
            hasil[h] = str_t
    return hasil


def _buat_memory_layer_tabel(
    nama_layer: str,
    geom_type: str,
    crs_auth: str,
    headers: List[str],
    rows_dengan_geom: List[Tuple[Tuple[Any, ...], Any]],
    peran: str,
) -> Any:
    """Membuat QgsVectorLayer memory lengkap dengan skema atribut & simbol PLN."""
    if QgsVectorLayer is None or not rows_dengan_geom:
        return None
    lyr = QgsVectorLayer(f"{geom_type}?crs={crs_auth}", nama_layer, "memory")
    pr = lyr.dataProvider()
    rows_saja = [r for r, _ in rows_dengan_geom]
    tipe_kol = _infer_tipe_kolom(headers, rows_saja)
    fields = _buat_qgs_fields_dari_kolom(headers, tipe_kol)
    pr.addAttributes(fields.toList() if hasattr(fields, "toList") else fields)
    lyr.updateFields()

    fitur_list = []
    for row_vals, geom in rows_dengan_geom:
        f = QgsFeature(lyr.fields())
        f.setGeometry(geom)
        attrs = [
            _konversi_nilai_field(row_vals[i] if i < len(row_vals) else None, tipe_kol.get(h))
            for i, h in enumerate(headers)
        ]
        f.setAttributes(attrs)
        fitur_list.append(f)

    tambah_fitur_memori_aman(lyr, fitur_list)
    terapkan_simbol_aset_pln(lyr, peran)
    return lyr


def impor_sincal_dari_sheets(
    sheets: Dict[str, Tuple[List[str], List[Tuple[Any, ...]]]],
    nama_dasar: str,
    crs_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Mengimpor workbook format SINCAL (seperti SBJ0055.xlsx) ke layer GARDU, APP, TIANG, JTR, SLTR."""
    low_map = {k.lower(): v for k, v in sheets.items()}
    node_headers, node_rows = low_map["node"]
    line_headers, line_rows = low_map["line"]

    nh_low = [h.lower() for h in node_headers]
    lh_low = [h.lower() for h in line_headers]

    idx_n_v = nh_low.index("voltagelevel") if "voltagelevel" in nh_low else -1
    idx_n_name = nh_low.index("name")
    idx_n_type = nh_low.index("flag_type") if "flag_type" in nh_low else -1
    idx_n_lat = nh_low.index("lat") if "lat" in nh_low else nh_low.index("y")
    idx_n_lng = nh_low.index("lng") if "lng" in nh_low else (nh_low.index("long") if "long" in nh_low else nh_low.index("x"))

    # Data tambahan dari TwoWindingTransformer & Load jika tersedia
    trafo_by_node: Dict[str, Dict[str, Any]] = {}
    if "twowindingtransformer" in low_map:
        th, trows = low_map["twowindingtransformer"]
        th_low = [h.lower() for h in th]
        i_n1 = th_low.index("node1") if "node1" in th_low else -1
        i_n2 = th_low.index("node2") if "node2" in th_low else -1
        i_nm = th_low.index("name") if "name" in th_low else -1
        i_sn = th_low.index("sn") if "sn" in th_low else -1
        for r in trows:
            info_t = {
                "TRAFO_NAME": r[i_nm] if i_nm >= 0 else None,
                "SN_MVA": r[i_sn] if i_sn >= 0 else None,
            }
            if i_n2 >= 0 and r[i_n2]:
                trafo_by_node[str(r[i_n2]).strip()] = info_t
            elif i_n1 >= 0 and r[i_n1]:
                trafo_by_node[str(r[i_n1]).strip()] = info_t

    load_by_node: Dict[str, Dict[str, Any]] = {}
    if "load" in low_map:
        ldh, ldrows = low_map["load"]
        ldh_low = [h.lower() for h in ldh]
        i_ln = ldh_low.index("node1") if "node1" in ldh_low else -1
        i_le = ldh_low.index("element") if "element" in ldh_low else -1
        i_lp = ldh_low.index("p") if "p" in ldh_low else -1
        for r in ldrows:
            if i_ln >= 0 and r[i_ln]:
                load_by_node[str(r[i_ln]).strip()] = {
                    "IDPELANGGAN": str(r[i_le]).strip() if i_le >= 0 and r[i_le] else str(r[i_ln]).strip(),
                    "DAYA_KW": r[i_lp] if i_lp >= 0 else None,
                }

    node_xy: Dict[str, Tuple[float, float]] = {}
    sampel_xy: List[Tuple[float, float]] = []
    gardu_rows: List[Tuple[Tuple[Any, ...], Tuple[float, float]]] = []
    tiang_rows: List[Tuple[Tuple[Any, ...], Tuple[float, float]]] = []
    app_rows: List[Tuple[Tuple[Any, ...], Tuple[float, float]]] = []
    scn_nodes_ada = False

    parsed_nodes = []
    for r in node_rows:
        n_name = str(r[idx_n_name]).strip() if r[idx_n_name] is not None else ""
        xv = parse_angka_koordinat(r[idx_n_lng])
        yv = parse_angka_koordinat(r[idx_n_lat])
        if not n_name or xv is None or yv is None:
            continue
        v_lvl = str(r[idx_n_v]).strip() if idx_n_v >= 0 and r[idx_n_v] is not None else ""
        f_type = str(r[idx_n_type]).strip() if idx_n_type >= 0 and r[idx_n_type] is not None else ""
        node_xy[n_name] = (xv, yv)
        sampel_xy.append((xv, yv))
        if n_name in trafo_by_node or n_name.upper().startswith("SCN"):
            scn_nodes_ada = True
        parsed_nodes.append((n_name, v_lvl, f_type, xv, yv, r))

    crs_auth = crs_override or tebak_crs_dari_koordinat(sampel_xy)

    for n_name, v_lvl, f_type, xv, yv, r in parsed_nodes:
        vl_low = v_lvl.lower()
        name_up = n_name.upper()
        if name_up.startswith("SCN") or n_name in trafo_by_node or (not scn_nodes_ada and "busbar" in f_type.lower()):
            t_info = trafo_by_node.get(n_name, {})
            gardu_rows.append((
                (nama_dasar, n_name, v_lvl, f_type, t_info.get("TRAFO_NAME"), t_info.get("SN_MVA"), yv, xv),
                (xv, yv),
            ))
        elif "menengah" in vl_low or name_up.startswith("PRM"):
            # Busbar TM tidak dijadikan tiang TR jika sudah ada simpul gardu sekunder SCN
            if not scn_nodes_ada:
                gardu_rows.append(((nama_dasar, n_name, v_lvl, f_type, None, None, yv, xv), (xv, yv)))
        elif "sambungan" in vl_low or name_up.startswith("P"):
            l_info = load_by_node.get(n_name, {})
            idpel = l_info.get("IDPELANGGAN") or n_name
            app_rows.append((
                (nama_dasar, idpel, n_name, v_lvl, l_info.get("DAYA_KW"), yv, xv),
                (xv, yv),
            ))
        else:
            tiang_rows.append((
                (nama_dasar, n_name, v_lvl, f_type, yv, xv),
                (xv, yv),
            ))

    # Bangun layer JTR dan SLTR dari sheet Line
    idx_l_n1 = lh_low.index("node1")
    idx_l_n2 = lh_low.index("node2")
    idx_l_vl = lh_low.index("voltagelevel") if "voltagelevel" in lh_low else -1
    idx_l_nm = lh_low.index("name") if "name" in lh_low else -1
    idx_l_len = lh_low.index("l") if "l" in lh_low else -1

    jtr_rows: List[Tuple[Tuple[Any, ...], Any]] = []
    sltr_rows: List[Tuple[Tuple[Any, ...], Any]] = []
    for r in line_rows:
        n1 = str(r[idx_l_n1]).strip() if r[idx_l_n1] is not None else ""
        n2 = str(r[idx_l_n2]).strip() if r[idx_l_n2] is not None else ""
        if n1 not in node_xy or n2 not in node_xy:
            continue
        p1, p2 = node_xy[n1], node_xy[n2]
        geom_ln = QgsGeometry.fromPolylineXY([QgsPointXY(p1[0], p1[1]), QgsPointXY(p2[0], p2[1])])
        vl = str(r[idx_l_vl]).strip() if idx_l_vl >= 0 and r[idx_l_vl] is not None else ""
        ln_name = str(r[idx_l_nm]).strip() if idx_l_nm >= 0 and r[idx_l_nm] is not None else f"{n1}_{n2}"
        len_km = parse_angka_koordinat(r[idx_l_len]) if idx_l_len >= 0 else None
        len_m = round(len_km * 1000.0, 3) if len_km is not None else None
        row_out = (nama_dasar, ln_name, n1, n2, vl, len_m)
        vl_low = vl.lower()
        n2_up = n2.upper()
        is_sltr = (
            "sambungan" in vl_low
            or "sltr" in vl_low
            or bool(re.search(r"\bsr\b", vl_low))
            or (n2_up.startswith("P") and not n2_up.startswith("PRM"))
        )
        if is_sltr:
            sltr_rows.append((row_out, geom_ln))
        else:
            jtr_rows.append((row_out, geom_ln))

    hasil: Dict[str, Any] = {}
    if gardu_rows:
        hasil["GARDU"] = _buat_memory_layer_tabel(
            f"{nama_dasar}_GARDU",
            "Point",
            crs_auth,
            ["KODE_GARDU", "NAMA_NODE", "VOLTAGE_LEVEL", "FLAG_TYPE", "TRAFO", "SN_MVA", "LAT", "LONG"],
            [(r, QgsGeometry.fromPointXY(QgsPointXY(xy[0], xy[1]))) for r, xy in gardu_rows],
            "GARDU",
        )
    if app_rows:
        hasil["APP"] = _buat_memory_layer_tabel(
            f"{nama_dasar}_APP",
            "Point",
            crs_auth,
            ["KODE_GARDU", "IDPELANGGAN", "NAMA_NODE", "VOLTAGE_LEVEL", "DAYA_KW", "LAT", "LONG"],
            [(r, QgsGeometry.fromPointXY(QgsPointXY(xy[0], xy[1]))) for r, xy in app_rows],
            "APP",
        )
    if tiang_rows:
        hasil["TIANG"] = _buat_memory_layer_tabel(
            f"{nama_dasar}_TIANG",
            "Point",
            crs_auth,
            ["KODE_GARDU", "KODE_TIANG_TR", "VOLTAGE_LEVEL", "FLAG_TYPE", "LAT", "LONG"],
            [(r, QgsGeometry.fromPointXY(QgsPointXY(xy[0], xy[1]))) for r, xy in tiang_rows],
            "TIANG",
        )
    if jtr_rows:
        hasil["JTR"] = _buat_memory_layer_tabel(
            f"{nama_dasar}_JTR",
            "LineString",
            crs_auth,
            ["location_gardu", "description", "NODE1", "NODE2", "VOLTAGE_LEVEL", "PANJANG_M"],
            jtr_rows,
            "JTR",
        )
    if sltr_rows:
        hasil["SLTR"] = _buat_memory_layer_tabel(
            f"{nama_dasar}_SLTR",
            "LineString",
            crs_auth,
            ["KODE_GARDU", "description", "KODE_TIANG_TR", "IDPELANGGAN", "VOLTAGE_LEVEL", "PANJANG_M"],
            sltr_rows,
            "SLTR",
        )
    return hasil


def _deteksi_peran_baris_excel(
    row_vals: Tuple[Any, ...],
    idx_jenis: int,
    headers: List[str],
    peran_sheet_default: str,
) -> str:
    """Menentukan peran aset PLN (GARDU/TIANG/APP/JTR/SLTR) untuk satu baris tabel Excel."""
    if idx_jenis >= 0 and idx_jenis < len(row_vals) and row_vals[idx_jenis] is not None:
        raw_j = str(row_vals[idx_jenis]).strip()
        p_teks = deteksi_peran_dari_teks(raw_j)
        if p_teks is not None:
            return p_teks
        # Kode numerik ASSETTYPE / ASSETGROUP pada data MASTER PLN
        if raw_j in ("23215", "23230"):
            return "APP"
        if raw_j == "23222":
            return "TIANG"
        if raw_j == "23220":
            return "SLTR"

    # Periksa kolom description / feature bila tersedia
    for i, h in enumerate(headers):
        hl = h.lower()
        if i < len(row_vals) and row_vals[i] is not None and any(k in hl for k in ("feature", "descript", "keterangan")):
            p_desc = deteksi_peran_dari_teks(str(row_vals[i]))
            if p_desc is not None:
                return p_desc

    return peran_sheet_default


def impor_tabel_koordinat_otomatis(
    file_path: str,
    sheet_terpilih: Optional[str] = None,
    col_x_override: Optional[str] = None,
    col_y_override: Optional[str] = None,
    crs_override: Optional[str] = None,
    peran_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Mengimpor berkas Excel (.xlsx/.csv) menjadi layer GIS bersimbol PLN sesuai formatnya."""
    sheets = baca_sheets_excel_csv(file_path)
    if not sheets:
        return {}

    nama_dasar = os.path.splitext(os.path.basename(file_path))[0]

    # 1. Jika tidak dipaksa manual ke 1 sheet & format SINCAL terdeteksi -> impor penuh 5 layer
    if sheet_terpilih is None and is_format_sincal(sheets):
        return impor_sincal_dari_sheets(sheets, nama_dasar=nama_dasar, crs_override=crs_override)

    daftar_sheet = (
        [(sheet_terpilih, sheets[sheet_terpilih])]
        if sheet_terpilih and sheet_terpilih in sheets
        else list(sheets.items())
    )

    kumpulan_fitur: Dict[Tuple[str, str], Tuple[List[str], List[Tuple[Tuple[Any, ...], Any]]]] = {}
    semua_xy_sampel: List[Tuple[float, float]] = []

    sheet_entries = []
    for nama_sh, (headers, rows) in daftar_sheet:
        if not headers or not rows:
            continue
        info_kol = deteksi_kolom_koordinat(headers)
        cx = col_x_override or info_kol["x"]
        cy = col_y_override or info_kol["y"]
        x1, y1, x2, y2 = info_kol["x1"], info_kol["y1"], info_kol["x2"], info_kol["y2"]
        cwkt = info_kol["wkt"]
        cjenis = info_kol["jenis"]

        ada_xy = bool(cx and cy and cx in headers and cy in headers)
        ada_garis_ujung = bool(x1 and y1 and x2 and y2)
        ada_wkt = bool(cwkt and cwkt in headers)
        if not (ada_xy or ada_garis_ujung or ada_wkt):
            continue

        for r in rows[:200]:
            if ada_xy:
                xv = parse_angka_koordinat(r[headers.index(cx)])
                yv = parse_angka_koordinat(r[headers.index(cy)])
                if xv is not None and yv is not None and (abs(xv) > 1e-6 or abs(yv) > 1e-6):
                    if 94.0 <= abs(yv) <= 142.0 and abs(xv) <= 15.0:
                        xv, yv = yv, xv
                    semua_xy_sampel.append((xv, yv))
            elif ada_garis_ujung:
                xv = parse_angka_koordinat(r[headers.index(x1)])
                yv = parse_angka_koordinat(r[headers.index(y1)])
                if xv is not None and yv is not None and (abs(xv) > 1e-6 or abs(yv) > 1e-6):
                    semua_xy_sampel.append((xv, yv))

        sheet_entries.append((nama_sh, headers, rows, cx, cy, x1, y1, x2, y2, cwkt, cjenis, ada_xy, ada_garis_ujung, ada_wkt))

    if not sheet_entries:
        return {}

    crs_auth = crs_override or tebak_crs_dari_koordinat(semua_xy_sampel)

    for (nama_sh, headers, rows, cx, cy, x1, y1, x2, y2, cwkt, cjenis, ada_xy, ada_garis_ujung, ada_wkt) in sheet_entries:
        peran_default = (
            peran_override.upper()
            if peran_override and peran_override.upper() != "OTOMATIS"
            else (
                deteksi_peran_dari_teks(nama_sh)
                or deteksi_peran_dari_kolom_master(headers)
                or deteksi_peran_dari_teks(nama_dasar)
                or "APP"
            )
        )
        idx_j = headers.index(cjenis) if cjenis and cjenis in headers else -1
        ix = headers.index(cx) if ada_xy else -1
        iy = headers.index(cy) if ada_xy else -1
        ix1 = headers.index(x1) if ada_garis_ujung else -1
        iy1 = headers.index(y1) if ada_garis_ujung else -1
        ix2 = headers.index(x2) if ada_garis_ujung else -1
        iy2 = headers.index(y2) if ada_garis_ujung else -1
        iwkt = headers.index(cwkt) if ada_wkt else -1

        for r in rows:
            geom = None
            tipe_g = "Point"
            if iwkt >= 0 and iwkt < len(r) and r[iwkt]:
                try:
                    g_wkt = QgsGeometry.fromWkt(str(r[iwkt]).strip())
                    if g_wkt and not g_wkt.isNull() and not g_wkt.isEmpty():
                        geom = g_wkt
                        tipe_g = "LineString" if int(getattr(g_wkt.type(), "value", g_wkt.type())) == 1 else "Point"
                except Exception:
                    geom = None
            if geom is None and ada_garis_ujung:
                px1 = parse_angka_koordinat(r[ix1]) if ix1 < len(r) else None
                py1 = parse_angka_koordinat(r[iy1]) if iy1 < len(r) else None
                px2 = parse_angka_koordinat(r[ix2]) if ix2 < len(r) else None
                py2 = parse_angka_koordinat(r[iy2]) if iy2 < len(r) else None
                if None not in (px1, py1, px2, py2):
                    geom = QgsGeometry.fromPolylineXY([QgsPointXY(px1, py1), QgsPointXY(px2, py2)])
                    tipe_g = "LineString"
            if geom is None and ada_xy:
                px = parse_angka_koordinat(r[ix]) if ix < len(r) else None
                py = parse_angka_koordinat(r[iy]) if iy < len(r) else None
                if px is not None and py is not None and (abs(px) > 1e-6 or abs(py) > 1e-6):
                    # Auto-swap bila Lintang dan Bujur Indonesia tertukar
                    if 94.0 <= abs(py) <= 142.0 and abs(px) <= 15.0:
                        px, py = py, px
                    geom = QgsGeometry.fromPointXY(QgsPointXY(px, py))
                    tipe_g = "Point"

            if geom is None:
                continue

            if peran_override and peran_override.upper() != "OTOMATIS":
                peran_baris = peran_override.upper()
            else:
                peran_baris = _deteksi_peran_baris_excel(r, idx_j, headers, peran_default)

            # Konsistensi tipe geometri terhadap peran (Point untuk Gardu/Tiang/APP, LineString untuk JTR/SLTR)
            if tipe_g == "LineString" and peran_baris not in ("JTR", "SLTR"):
                peran_baris = "JTR"
            elif tipe_g == "Point" and peran_baris in ("JTR", "SLTR"):
                peran_baris = "TIANG"

            kunci = (peran_baris, tipe_g, tuple(headers))
            if kunci not in kumpulan_fitur:
                kumpulan_fitur[kunci] = (headers, [])
            kumpulan_fitur[kunci][1].append((r, geom))

    layer_hasil: Dict[str, Any] = {}
    penghitung_peran: Dict[str, int] = {}
    for (peran_k, tipe_g, _), (hdrs, items) in kumpulan_fitur.items():
        penghitung_peran[peran_k] = penghitung_peran.get(peran_k, 0) + 1
        suffix = "" if penghitung_peran[peran_k] == 1 else f"_{penghitung_peran[peran_k]}"
        nama_lyr = f"{nama_dasar}_{peran_k}{suffix}"
        lyr = _buat_memory_layer_tabel(nama_lyr, tipe_g, crs_auth, hdrs, items, peran_k)
        if lyr is not None:
            kunci_out = peran_k if peran_k not in layer_hasil else f"{peran_k}{suffix}"
            layer_hasil[kunci_out] = lyr
    return layer_hasil
