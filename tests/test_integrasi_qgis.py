"""Test integrasi QGIS untuk GeoConnect-AI.

Membutuhkan runtime PyQGIS (dijalankan via tools/run_qgis.bat).
Menguji komponen spasial: snapping, nearest neighbor, dangling, anomali APP,
keutuhan data asli, styling, layer group, ekspor, pembuatan laporan,
serta orkestrasi pipeline dan UI dialog.
"""

import os
import shutil
import tempfile
import unittest

from qgis.core import (
    QgsApplication,
    QgsCategorizedSymbolRenderer,
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsSpatialIndex,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QVariant

from geoconnect_ai.core.anomali_app import deteksi_anomali_app
from geoconnect_ai.core.config import HasilPipeline, PipelineConfig, ToleransiConfig
from geoconnect_ai.core.dangling import deteksi_dangling, sambung_dangling
from geoconnect_ai.core.exporter import cek_dukungan_tulis_gdb, ekspor_layer, ekspor_semua_hasil
from geoconnect_ai.core.layer_group import kelompokkan_layer, tentukan_nama_master
from geoconnect_ai.core.nearest import cari_terdekat
from geoconnect_ai.core.pipeline import jalankan_pipeline
from geoconnect_ai.core.reporter import buat_laporan_excel, buat_ringkasan_teks
from geoconnect_ai.core.snapping import auto_snap_jtr_ke_gardu
from geoconnect_ai.core.styler import (
    terapkan_style_app_anomali,
    terapkan_style_dangling,
    terapkan_style_gardu,
    terapkan_style_jtr_snapping,
    terapkan_style_sltr_usulan,
    terapkan_style_tiang,
)
from geoconnect_ai.core.usulan import buat_sltr_usulan
from geoconnect_ai.core.validator import validasi_data
from geoconnect_ai.ui.dialog import GeoConnectAIDialog


# Inisialisasi QgsApplication minimal untuk testing non-GUI
app = QgsApplication.instance()
if app is None:
    app = QgsApplication([], False)
    app.initQgis()


def buat_fitur_titik(fid: int, x: float, y: float, nama_id: str) -> QgsFeature:
    """Helper membuat QgsFeature titik dengan atribut ID."""
    fields = QgsFields()
    fields.append(QgsField("ID", QVariant.String, len=50))
    f = QgsFeature(fields, fid)
    f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
    f.setAttributes([nama_id])
    return f


def buat_fitur_garis(fid: int, pts: list, nama_id: str) -> QgsFeature:
    """Helper membuat QgsFeature garis dengan atribut ID."""
    fields = QgsFields()
    fields.append(QgsField("ID", QVariant.String, len=50))
    f = QgsFeature(fields, fid)
    f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in pts]))
    f.setAttributes([nama_id])
    return f


class TestNearestNeighbor(unittest.TestCase):
    """Pengujian fungsi nearest_neighbor (nearest.py)."""

    def test_nearest_tanpa_kandidat(self):
        sp_index = QgsSpatialIndex()
        dict_geom = {}
        pt = QgsPointXY(10.0, 10.0)

        fid, pt_near, jarak = cari_terdekat(pt, sp_index, dict_geom)
        self.assertIsNone(fid)
        self.assertIsNone(pt_near)
        self.assertEqual(jarak, float("inf"))

    def test_nearest_tie_break_id_terkecil(self):
        f1 = buat_fitur_garis(20, [(-10.0, -10.0), (10.0, -10.0)], "G-20")
        f2 = buat_fitur_garis(10, [(-10.0, 10.0), (10.0, 10.0)], "G-10")

        sp_index = QgsSpatialIndex()
        sp_index.addFeature(f1)
        sp_index.addFeature(f2)

        dict_geom = {10: f2.geometry(), 20: f1.geometry()}
        pt = QgsPointXY(0.0, 0.0)

        fid, pt_near, jarak = cari_terdekat(pt, sp_index, dict_geom)
        self.assertAlmostEqual(jarak, 10.0, places=3)
        self.assertEqual(fid, 10)


class TestSnapping(unittest.TestCase):
    """Pengujian modul auto_snap_jtr_ke_gardu (snapping.py)."""

    def setUp(self):
        self.crs = QgsCoordinateReferenceSystem("EPSG:32750")

    def test_snapping_dalam_luar_dan_batas_toleransi(self):
        gardu = [buat_fitur_titik(1, 100.0, 100.0, "G-01")]

        jtr_dekat = buat_fitur_garis(1, [(105.0, 100.0), (150.0, 100.0)], "JTR-01")
        jtr_jauh = buat_fitur_garis(2, [(150.0, 100.0), (200.0, 100.0)], "JTR-02")
        jtr_batas = buat_fitur_garis(3, [(110.0, 100.0), (180.0, 100.0)], "JTR-03")

        wkt_asli_1 = jtr_dekat.geometry().asWkt()
        wkt_asli_2 = jtr_jauh.geometry().asWkt()
        wkt_asli_3 = jtr_batas.geometry().asWkt()

        daftar_jtr = [jtr_dekat, jtr_jauh, jtr_batas]
        hasil = auto_snap_jtr_ke_gardu(
            daftar_jtr,
            gardu,
            toleransi_m=10.0,
            field_id_jtr="ID",
            field_id_gardu="ID",
            crs=self.crs,
        )

        self.assertEqual(hasil.jumlah_snapped, 2)
        self.assertEqual(hasil.jumlah_utuh, 1)

        detail = {d["id_jtr"]: d for d in hasil.detail_log}
        self.assertEqual(detail["JTR-01"]["status"], "SNAPPED")
        self.assertEqual(detail["JTR-02"]["status"], "UTUH")
        self.assertEqual(detail["JTR-03"]["status"], "SNAPPED")

        self.assertEqual(jtr_dekat.geometry().asWkt(), wkt_asli_1)
        self.assertEqual(jtr_jauh.geometry().asWkt(), wkt_asli_2)
        self.assertEqual(jtr_batas.geometry().asWkt(), wkt_asli_3)

    def test_gardu_sebelah_lintasan_membuat_garis_baru(self):
        """Gardu di samping tengah segmen JTR yang kosong wajib membuat jalur baru presisi."""
        gardu = [buat_fitur_titik(1, 50.0, 2.0, "GD SBJ0165")]
        jtr_lewat = buat_fitur_garis(1, [(0.0, 0.0), (100.0, 0.0)], "SUTR GD SBJ0165")

        hasil = auto_snap_jtr_ke_gardu(
            [jtr_lewat],
            gardu,
            toleransi_m=25.0,
            field_id_jtr="ID",
            field_id_gardu="ID",
            crs=self.crs,
        )

        self.assertEqual(hasil.jumlah_snapped, 1)
        fitur = hasil.fitur_hasil
        metode = {f["METODE"] for f in fitur}
        self.assertIn("GARIS_BARU_GARDU", metode)

        f_baru = next(f for f in fitur if f["METODE"] == "GARIS_BARU_GARDU")
        pts_baru = f_baru.geometry().asPolyline()
        self.assertAlmostEqual(pts_baru[0].x(), 50.0, places=3)
        self.assertAlmostEqual(pts_baru[0].y(), 2.0, places=3)
        self.assertAlmostEqual(pts_baru[-1].x(), 50.0, places=3)
        self.assertAlmostEqual(pts_baru[-1].y(), 0.0, places=3)

        # JTR utama harus mendapat vertex T-junction di (50, 0) agar graf terhubung
        f_utama = next(f for f in fitur if f["ID_JTR"] == "SUTR GD SBJ0165")
        pts_utama = f_utama.geometry().asPolyline()
        self.assertTrue(
            any(abs(p.x() - 50.0) < 1e-3 and abs(p.y() - 0.0) < 1e-3 for p in pts_utama)
        )

    def test_banyak_jtr_titik_tumpu_langsung_ke_gardu(self):
        """Beberapa JTR yang berkumpul di satu titik tumpu ditarik langsung ke Gardu."""
        gardu = [buat_fitur_titik(1, 0.0, 0.0, "GD BRG0157")]
        jtr_a = buat_fitur_garis(1, [(-5.0, -3.0), (-80.0, 40.0)], "JTR_A")
        jtr_b = buat_fitur_garis(2, [(-5.0, -3.0), (60.0, 50.0)], "JTR_B")
        titik_jangkar = [QgsPointXY(-5.0, -3.0)]

        hasil = auto_snap_jtr_ke_gardu(
            [jtr_a, jtr_b],
            gardu,
            toleransi_m=25.0,
            field_id_jtr="ID",
            field_id_gardu="ID",
            crs=self.crs,
            titik_jangkar=titik_jangkar,
        )

        self.assertEqual(hasil.jumlah_snapped, 2)
        f_a = next(f for f in hasil.fitur_hasil if f["ID_JTR"] == "JTR_A" and f["METODE"] == "GESER")
        f_b = next(f for f in hasil.fitur_hasil if f["ID_JTR"] == "JTR_B" and f["METODE"] == "GESER")
        for f_trunk in (f_a, f_b):
            pts = f_trunk.geometry().asPolyline()
            self.assertAlmostEqual(pts[0].x(), 0.0, places=3)
            self.assertAlmostEqual(pts[0].y(), 0.0, places=3)
            # Tidak boleh mampir dulu ke (-5, -3)
            self.assertEqual(len(pts), 2)

        # Hanya 1 penghubung SAMBUNG_TIANG untuk mempertahankan jangkar (-5, -3)
        tap_tiang = [f for f in hasil.fitur_hasil if f["METODE"] == "SAMBUNG_TIANG"]
        self.assertEqual(len(tap_tiang), 1)

    def test_snapping_jarak_15m_dengan_default_25m(self):
        """JTR sejauh 15.6 m (pola SBJ0056) langsung tersambung ke Gardu dengan default 25 m."""
        gardu = [buat_fitur_titik(1, 0.0, 0.0, "GD SBJ0056")]
        jtr = buat_fitur_garis(1, [(3.3, -15.2), (80.0, -60.0)], "SUTR_SBJ0056_B")

        hasil = auto_snap_jtr_ke_gardu(
            [jtr],
            gardu,
            field_id_jtr="ID",
            field_id_gardu="ID",
            crs=self.crs,
        )

        self.assertEqual(hasil.jumlah_snapped, 1)
        pts = hasil.fitur_hasil[0].geometry().asPolyline()
        self.assertAlmostEqual(pts[0].x(), 0.0, places=3)
        self.assertAlmostEqual(pts[0].y(), 0.0, places=3)

    def test_jtr_pendek_tidak_kolaps_panjang_nol(self):
        """Segmen JTR pendek dalam toleransi tidak boleh menarik kedua ujung ke Gardu yang sama."""
        gardu = [buat_fitur_titik(1, 0.0, 0.0, "GD SBJ0050")]
        jtr_pendek = buat_fitur_garis(1, [(5.0, 0.0), (22.0, 0.0)], "SUTR_GD SBJ0050_SHORT")

        hasil = auto_snap_jtr_ke_gardu(
            [jtr_pendek],
            gardu,
            toleransi_m=50.0,
            field_id_jtr="ID",
            field_id_gardu="ID",
            crs=self.crs,
        )
        self.assertEqual(hasil.jumlah_snapped, 1)
        geom_out = hasil.fitur_hasil[0].geometry()
        self.assertGreater(geom_out.length(), 20.0)
        pts = geom_out.asPolyline()
        self.assertAlmostEqual(pts[0].x(), 0.0, places=3)
        self.assertAlmostEqual(pts[-1].x(), 22.0, places=3)

    def test_sambung_tiang_tidak_terdeteksi_dangling(self):
        """Jalur SAMBUNG_TIANG hasil snapping tidak boleh memicu penyambungan dangling ganda."""
        gardu = [buat_fitur_titik(1, 0.0, 0.0, "GD TEST01")]
        jtr_a = buat_fitur_garis(1, [(4.0, 1.0), (50.0, 40.0)], "JTR_A")
        jtr_b = buat_fitur_garis(2, [(4.0, 1.0), (60.0, -30.0)], "JTR_B")
        titik_jangkar = [QgsPointXY(4.0, 1.0)]

        snap_res = auto_snap_jtr_ke_gardu(
            [jtr_a, jtr_b],
            gardu,
            toleransi_m=50.0,
            field_id_jtr="ID",
            field_id_gardu="ID",
            crs=self.crs,
            titik_jangkar=titik_jangkar,
        )
        dangling_list = deteksi_dangling(
            snap_res.fitur_hasil,
            gardu,
            epsilon_m=0.05,
            field_id_jtr="ID",
            field_id_gardu="ID",
        )
        self.assertFalse(
            any(abs(d["pt"].x() - 4.0) < 0.01 and abs(d["pt"].y() - 1.0) < 0.01 for d in dangling_list)
        )

    def test_anti_dua_garis_vshape_dan_lanjut_setelah_gardu(self):
        """Ujung JTR pada lintasan jalan tidak boleh ditarik membentuk V-shape atau terpotong di Gardu."""
        gardu = [buat_fitur_titik(1, 50.0, 5.0, "GD MULAWARMAN")]
        # Lintasan utama menerus sepanjang jalan: y=0 dari x=0..100
        jtr_lintasan = buat_fitur_garis(1, [(0.0, 0.0), (50.0, 0.0), (100.0, 0.0)], "JTR_JALAN")
        # Segmen cabang yang berakhir tepat di tiang (50, 0) di samping Gardu
        jtr_berhenti = buat_fitur_garis(2, [(0.0, 0.0), (50.0, 0.0)], "JTR_CABANG")

        hasil = auto_snap_jtr_ke_gardu(
            [jtr_lintasan, jtr_berhenti],
            gardu,
            toleransi_m=50.0,
            field_id_jtr="ID",
            field_id_gardu="ID",
            crs=self.crs,
        )
        # Hanya 1 jalur tap pendek tegak lurus (50, 5) -> (50, 0), tidak menarik (0,0)->(50,5) membentuk V!
        f_baru = [f for f in hasil.fitur_hasil if f["METODE"] == "GARIS_BARU_GARDU"]
        self.assertEqual(len(f_baru), 1)
        self.assertAlmostEqual(f_baru[0].geometry().length(), 5.0, places=2)
        for f_out in hasil.fitur_hasil:
            if f_out["ID_JTR"] == "JTR_CABANG":
                pts = f_out.geometry().asPolyline()
                self.assertAlmostEqual(pts[-1].x(), 50.0, places=2)
                self.assertAlmostEqual(pts[-1].y(), 0.0, places=2)

    def test_sambung_komponen_jauh_jtr_ke_gardu(self):
        """Komponen JTR/Gardu berjarak > 50m (mis. 95m) harus tersambung otomatis di pipeline."""
        lyr_g = QgsVectorLayer("Point?crs=EPSG:32750", "G_JAUH", "memory")
        pr_g = lyr_g.dataProvider()
        pr_g.addAttributes([QgsField("ID", QVariant.String, len=40)])
        lyr_g.updateFields()
        pr_g.addFeatures([buat_fitur_titik(1, 520000.0, 9880000.0, "GD SBK128")])

        # JTR berada 95m dari Gardu (> default 50m)
        lyr_j = QgsVectorLayer("LineString?crs=EPSG:32750", "J_JAUH", "memory")
        pr_j = lyr_j.dataProvider()
        pr_j.addAttributes([QgsField("ID", QVariant.String, len=40)])
        lyr_j.updateFields()
        pr_j.addFeatures([
            buat_fitur_garis(1, [(520095.0, 9880000.0), (520140.0, 9880000.0)], "SUTR SBK128_A")
        ])

        lyr_a = QgsVectorLayer("Point?crs=EPSG:32750", "A_JAUH", "memory")
        pr_a = lyr_a.dataProvider()
        pr_a.addAttributes([QgsField("ID", QVariant.String, len=40)])
        lyr_a.updateFields()
        pr_a.addFeatures([buat_fitur_titik(1, 520110.0, 9880010.0, "APP-JAUH-1")])

        hasil = jalankan_pipeline(PipelineConfig(
            layer_gardu=lyr_g,
            layer_jtr=lyr_j,
            layer_app=lyr_a,
            field_id_gardu="ID",
            field_id_jtr="ID",
            field_id_app="ID",
            sltr_berantai=True,
            proses_layer_group=False,
        ))
        self.assertTrue(hasil.sukses, hasil.pesan_error)
        self.assertGreaterEqual(hasil.ringkasan["jtr_snapped"], 1)
        geom_union = QgsGeometry.unaryUnion([f.geometry() for f in hasil.layer_jtr_snapped.getFeatures()])
        pt_g = QgsGeometry.fromPointXY(QgsPointXY(520000.0, 9880000.0))
        self.assertLess(geom_union.distance(pt_g), 0.1)
        self.assertEqual(hasil.ringkasan["app_tersambung_final"], 1)
        statuses = [f["STATUS"] for f in hasil.layer_app_anomali.getFeatures()]
        self.assertEqual(statuses, ["ADA"])

    def test_crosscheck_jtr_ke_jtr_dan_gardu_beda_skema_data(self):
        """Cross-check kode Gardu lintas skema (description_GARDU <-> ssotnumber) menyambung JTR-JTR & Gardu-JTR melewati Tiang."""
        lyr_g = QgsVectorLayer("Point?crs=EPSG:32750", "GARDU_BEDA", "memory")
        pr_g = lyr_g.dataProvider()
        pr_g.addAttributes([QgsField("description_GARDU", QVariant.String, len=40)])
        lyr_g.updateFields()
        fg = QgsFeature(lyr_g.fields())
        fg.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(520000.0, 9880000.0)))
        fg.setAttributes(["GD BPP0205"])
        pr_g.addFeatures([fg])

        lyr_t = QgsVectorLayer("Point?crs=EPSG:32750", "TIANG_BEDA", "memory")
        pr_t = lyr_t.dataProvider()
        pr_t.addAttributes([QgsField("NO_TIANG", QVariant.String, len=40)])
        lyr_t.updateFields()
        ft = QgsFeature(lyr_t.fields())
        ft.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(520090.0, 9880002.0)))
        ft.setAttributes(["T-BPP0205-01"])
        pr_t.addFeatures([ft])

        # Dua segmen JTR terputus 70m & berjarak 180m dari Gardu, memakai skema kolom ssotnumber
        lyr_j = QgsVectorLayer("LineString?crs=EPSG:32750", "JTR_BEDA", "memory")
        pr_j = lyr_j.dataProvider()
        pr_j.addAttributes([
            QgsField("ID", QVariant.String, len=40),
            QgsField("ssotnumber", QVariant.String, len=40),
        ])
        lyr_j.updateFields()
        fj1 = QgsFeature(lyr_j.fields())
        fj1.setGeometry(QgsGeometry.fromPolylineXY([
            QgsPointXY(520180.0, 9880000.0),
            QgsPointXY(520220.0, 9880000.0),
        ]))
        fj1.setAttributes(["SEG-1", "GD BPP0205"])
        fj2 = QgsFeature(lyr_j.fields())
        fj2.setGeometry(QgsGeometry.fromPolylineXY([
            QgsPointXY(520290.0, 9880000.0),
            QgsPointXY(520340.0, 9880000.0),
        ]))
        fj2.setAttributes(["SEG-2", "GD BPP0205"])
        pr_j.addFeatures([fj1, fj2])

        lyr_a = QgsVectorLayer("Point?crs=EPSG:32750", "APP_BEDA", "memory")
        pr_a = lyr_a.dataProvider()
        pr_a.addAttributes([QgsField("IDPELANGGAN", QVariant.String, len=40)])
        lyr_a.updateFields()
        fa = QgsFeature(lyr_a.fields())
        fa.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(520310.0, 9880012.0)))
        fa.setAttributes(["232100009999"])
        pr_a.addFeatures([fa])

        hasil = jalankan_pipeline(PipelineConfig(
            layer_gardu=lyr_g,
            layer_jtr=lyr_j,
            layer_tiang=lyr_t,
            layer_app=lyr_a,
            field_id_app="IDPELANGGAN",
            sltr_berantai=True,
            proses_layer_group=False,
        ))
        self.assertTrue(hasil.sukses, hasil.pesan_error)
        metodes = [f["METODE"] for f in hasil.layer_jtr_snapped.getFeatures()]
        self.assertIn("SAMBUNG_JTR_KODE", metodes)
        self.assertIn("GARIS_JAUH_GARDU", metodes)
        geom_union = QgsGeometry.unaryUnion([f.geometry() for f in hasil.layer_jtr_snapped.getFeatures()])
        self.assertLess(geom_union.distance(QgsGeometry.fromPointXY(QgsPointXY(520000.0, 9880000.0))), 0.1)
        self.assertLess(geom_union.distance(QgsGeometry.fromPointXY(QgsPointXY(520090.0, 9880002.0))), 0.1)
        self.assertEqual(hasil.ringkasan["app_tersambung_final"], 1)


class TestDangling(unittest.TestCase):
    """Pengujian deteksi dan penyambungan garis dangling (dangling.py)."""

    def setUp(self):
        self.crs = QgsCoordinateReferenceSystem("EPSG:32750")

    def test_deteksi_dan_penyambungan_dangling(self):
        gardu = [buat_fitur_titik(1, 0.0, 0.0, "G-01")]

        jtr1 = buat_fitur_garis(1, [(0.0, 0.0), (50.0, 0.0)], "JTR-01")
        jtr2 = buat_fitur_garis(2, [(54.0, 0.0), (100.0, 0.0)], "JTR-02")
        jtr3 = buat_fitur_garis(3, [(200.0, 200.0), (250.0, 200.0)], "JTR-03")

        daftar_jtr = [jtr1, jtr2, jtr3]

        dangling_list = deteksi_dangling(
            daftar_jtr,
            gardu,
            epsilon_m=0.05,
            field_id_jtr="ID",
            field_id_gardu="ID",
        )

        self.assertEqual(len(dangling_list), 5)

        hasil_sambung = sambung_dangling(
            dangling_list,
            daftar_jtr,
            toleransi_m=8.0,
            field_id_jtr="ID",
            crs=self.crs,
        )

        self.assertGreaterEqual(hasil_sambung.jumlah_tersambung, 2)
        self.assertGreater(hasil_sambung.jumlah_tidak_tersambung, 0)
        self.assertIsNotNone(hasil_sambung.layer_hasil)

    def test_dangling_batas_tepat_dan_luar_toleransi(self):
        """Uji coba batas toleransi dangling: tepat 8.0 m tersambung, 8.5 m tidak tersambung."""
        gardu = [buat_fitur_titik(1, 0.0, 0.0, "G-01")]
        jtr1 = buat_fitur_garis(1, [(0.0, 0.0), (50.0, 0.0)], "JTR-01")
        jtr_tepat = buat_fitur_garis(2, [(58.0, 0.0), (100.0, 0.0)], "JTR-TEPAT")
        jtr_luar = buat_fitur_garis(3, [(108.5, 0.0), (150.0, 0.0)], "JTR-LUAR")

        dangling_list = deteksi_dangling(
            [jtr1, jtr_tepat, jtr_luar], gardu, epsilon_m=0.05, field_id_jtr="ID", field_id_gardu="ID"
        )
        hasil = sambung_dangling(
            dangling_list, [jtr1, jtr_tepat, jtr_luar], toleransi_m=8.0, field_id_jtr="ID", crs=self.crs
        )
        tersambung_ids = {d["id_jtr"] for d in hasil.detail_dangling if d["status"] == "TERSAMBUNG"}
        gagal_ids = {d["id_jtr"] for d in hasil.detail_dangling if d["status"] == "TIDAK"}
        self.assertIn("JTR-TEPAT", tersambung_ids)
        self.assertIn("JTR-LUAR", gagal_ids)

    def test_dangling_input_kosong_tidak_error(self):
        """Uji coba input kosong pada deteksi & penyambungan dangling."""
        self.assertEqual(deteksi_dangling([], [], epsilon_m=0.05), [])
        hasil = sambung_dangling([], [], toleransi_m=8.0, crs=self.crs)
        self.assertEqual(hasil.jumlah_terdeteksi, 0)
        self.assertEqual(hasil.jumlah_tersambung, 0)


class TestValidatorQGIS(unittest.TestCase):
    """Pengujian beberapa skenario validasi layer (validator.py)."""

    def test_validasi_data_valid_dan_bermasalah(self):
        lyr = QgsVectorLayer("LineString?crs=EPSG:32750", "JTR_Uji_Val", "memory")
        pr = lyr.dataProvider()
        pr.addAttributes([QgsField("ID", QVariant.String, len=20)])
        lyr.updateFields()

        f_valid = buat_fitur_garis(1, [(0.0, 0.0), (20.0, 0.0)], "J-01")
        f_dup = buat_fitur_garis(2, [(0.0, 0.0), (20.0, 0.0)], "J-01")
        f_zero = buat_fitur_garis(3, [(5.0, 5.0), (5.0, 5.0)], "J-ZERO")
        f_null = QgsFeature(lyr.fields())
        f_null.setAttributes(["J-NULL"])
        pr.addFeatures([f_valid, f_dup, f_zero, f_null])

        hv = validasi_data(lyr, "JTR", "ID")
        self.assertEqual(len(hv.valid), 1)
        self.assertEqual(len(hv.bermasalah), 3)

    def test_validasi_layer_kosong_dan_none(self):
        hv_none = validasi_data(None, "APP")
        self.assertEqual(len(hv_none.valid), 0)
        lyr_empty = QgsVectorLayer("Point?crs=EPSG:32750", "APP_Empty", "memory")
        hv_emp = validasi_data(lyr_empty, "APP")
        self.assertEqual(len(hv_emp.valid), 0)
        self.assertEqual(len(hv_emp.bermasalah), 0)


class TestAnomaliAppDanUsulanSLTR(unittest.TestCase):
    """Pengujian deteksi anomali APP dan usulan SLTR ke jaringan aktif (anomali_app.py & usulan.py)."""

    def setUp(self):
        self.crs = QgsCoordinateReferenceSystem("EPSG:32750")

    def test_anomali_app_dan_usulan_hanya_ke_jaringan_aktif(self):
        jtr_aktif = buat_fitur_garis(1, [(0.0, 0.0), (50.0, 0.0)], "JTR-AKTIF")
        jtr_isolir = buat_fitur_garis(2, [(10.0, 10.0), (50.0, 10.0)], "JTR-ISOLIR")

        app_ada = buat_fitur_titik(1, 20.0, 0.2, "APP-01")
        app_dekat_isolir = buat_fitur_titik(2, 20.0, 12.0, "APP-02")
        app_jauh = buat_fitur_titik(3, 20.0, 80.0, "APP-03")

        daftar_app = [app_ada, app_dekat_isolir, app_jauh]
        gabungan_jaringan = [jtr_aktif, jtr_isolir]

        hasil_anomali = deteksi_anomali_app(
            daftar_app,
            gabungan_jaringan,
            app_cover_m=0.5,
            field_id_app="ID",
            field_id_jaringan="ID",
            crs=self.crs,
        )

        self.assertEqual(hasil_anomali.jumlah_ada, 1)
        self.assertEqual(hasil_anomali.jumlah_tidak_ada, 2)

        daftar_jaringan_aktif = [jtr_aktif]

        hasil_usulan = buat_sltr_usulan(
            hasil_anomali.detail_app,
            daftar_jaringan_aktif,
            app_usulan_maks_m=50.0,
            field_id_jaringan="ID",
            crs=self.crs,
        )

        self.assertEqual(hasil_usulan.jumlah_usulan, 1)
        self.assertEqual(hasil_usulan.jumlah_tanpa_usulan, 1)

        detail_usul = {u["id_app"]: u for u in hasil_usulan.detail_usulan}
        self.assertEqual(detail_usul["APP-02"]["id_target"], "JTR-AKTIF")
        self.assertAlmostEqual(detail_usul["APP-02"]["jarak_m"], 12.0, places=2)

    def test_anomali_batas_tepat_cover_dan_usulan(self):
        """Uji coba batas tepat: 0.5m ADA, 50.0m dapat usulan, 50.1m tanpa usulan."""
        jtr = [buat_fitur_garis(1, [(0.0, 0.0), (100.0, 0.0)], "JTR-01")]
        apps = [
            buat_fitur_titik(1, 10.0, 0.5, "APP-BATAS-ADA"),
            buat_fitur_titik(2, 20.0, 50.0, "APP-BATAS-USUL"),
            buat_fitur_titik(3, 30.0, 50.1, "APP-LUAR-USUL"),
        ]
        anom = deteksi_anomali_app(apps, jtr, app_cover_m=0.5, field_id_app="ID", field_id_jaringan="ID", crs=self.crs)
        self.assertEqual(anom.jumlah_ada, 1)
        self.assertEqual(anom.jumlah_tidak_ada, 2)

        usul = buat_sltr_usulan(anom.detail_app, jtr, app_usulan_maks_m=50.0, field_id_jaringan="ID", crs=self.crs)
        self.assertEqual(usul.jumlah_usulan, 1)
        self.assertEqual(usul.jumlah_tanpa_usulan, 1)

    def test_anomali_dan_usulan_input_kosong(self):
        """Uji coba input kosong pada deteksi anomali APP dan pembuatan SLTR usulan."""
        anom = deteksi_anomali_app([], [], app_cover_m=0.5, crs=self.crs)
        self.assertEqual(anom.jumlah_total, 0)
        usul = buat_sltr_usulan([], [], app_usulan_maks_m=50.0, crs=self.crs)
        self.assertEqual(usul.jumlah_usulan, 0)


class TestStylerDanLayerGroup(unittest.TestCase):
    """Pengujian penerapan style dan pengelompokan layer tree (styler.py & layer_group.py)."""

    def setUp(self):
        self.crs = QgsCoordinateReferenceSystem("EPSG:32750")

    def test_styling_dan_layer_group(self):
        lyr_jtr = QgsVectorLayer("LineString?crs=EPSG:32750", "JTR Final", "memory")
        lyr_app = QgsVectorLayer("Point?crs=EPSG:32750", "APP Anomali", "memory")
        lyr_sltr = QgsVectorLayer("LineString?crs=EPSG:32750", "SLTR Final", "memory")

        self.assertTrue(terapkan_style_app_anomali(lyr_app))
        self.assertTrue(terapkan_style_sltr_usulan(lyr_sltr))
        self.assertTrue(terapkan_style_jtr_snapping(lyr_jtr))

        renderer = lyr_app.renderer()
        self.assertIsInstance(renderer, QgsCategorizedSymbolRenderer)
        self.assertEqual(renderer.classAttribute(), "STATUS")
        cats = {c.value(): c for c in renderer.categories()}
        self.assertIn("ADA", cats)
        self.assertIn("TIDAK ADA", cats)
        warna_tidak_ada = cats["TIDAK ADA"].symbol().color().name()
        self.assertEqual(warna_tidak_ada.lower(), "#ef4444")

        project = QgsProject.instance()
        group = kelompokkan_layer(
            lyr_jtr, None, lyr_app, lyr_sltr, project=project, nama_master="SBJ0045"
        )

        self.assertIsNotNone(group)
        self.assertEqual(group.name(), "SBJ0045_done")
        self.assertEqual(len(group.children()), 3)

        child_layers = [child.layer() for child in group.children()]
        self.assertEqual(child_layers[0].name(), "APP Anomali")
        self.assertEqual(child_layers[1].name(), "SLTR Final")
        self.assertEqual(child_layers[2].name(), "JTR Final")

    def test_semua_styler_dan_layer_none(self):
        """Uji coba styler dangling/gardu/tiang serta keamanan saat menerima None."""
        lyr_dang = QgsVectorLayer("LineString?crs=EPSG:32750", "Dangling", "memory")
        self.assertTrue(terapkan_style_dangling(lyr_dang))
        self.assertFalse(terapkan_style_dangling(None))
        self.assertFalse(terapkan_style_app_anomali(None))
        self.assertFalse(terapkan_style_gardu(None))
        self.assertFalse(terapkan_style_tiang(None))

    def test_tentukan_nama_master_dan_replace_group(self):
        """Uji coba deteksi prefix nama master dan penggantian grup tanpa duplikat."""
        l1 = QgsVectorLayer("Point?crs=EPSG:32750", "KRO0044_APP", "memory")
        l2 = QgsVectorLayer("LineString?crs=EPSG:32750", "KRO0044_JTR", "memory")
        self.assertEqual(tentukan_nama_master([l1, l2]), "KRO0044")
        self.assertEqual(tentukan_nama_master([]), "GeoConnect-AI")

        prj = QgsProject.instance()
        kelompokkan_layer(l2, None, l1, None, project=prj, nama_master="KRO0044")
        l1_b = QgsVectorLayer("Point?crs=EPSG:32750", "KRO0044_APP", "memory")
        l2_b = QgsVectorLayer("LineString?crs=EPSG:32750", "KRO0044_JTR", "memory")
        g2 = kelompokkan_layer(l2_b, None, l1_b, None, project=prj, nama_master="KRO0044")
        self.assertEqual(g2.name(), "KRO0044_done")
        jumlah_grup_sama = sum(1 for c in prj.layerTreeRoot().children() if c.name() == "KRO0044_done")
        self.assertEqual(jumlah_grup_sama, 1)


class TestExporterDanReporter(unittest.TestCase):
    """Pengujian modul ekspor layer dan pembuatan laporan (exporter.py & reporter.py)."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_ekspor_layer_dan_baca_ulang(self):
        lyr = QgsVectorLayer("Point?crs=EPSG:32750", "Uji_Ekspor", "memory")
        pr = lyr.dataProvider()
        pr.addAttributes([QgsField("ID", QVariant.String, len=10)])
        lyr.updateFields()

        f1 = buat_fitur_titik(1, 10.0, 10.0, "P-01")
        f2 = buat_fitur_titik(2, 20.0, 20.0, "P-02")
        f3 = buat_fitur_titik(3, 30.0, 30.0, "P-03")
        pr.addFeatures([f1, f2, f3])

        gpkg_file = os.path.join(self.temp_dir, "hasil_uji.gpkg")
        sukses_gpkg, msg_gpkg = ekspor_layer(lyr, gpkg_file, "GPKG")
        self.assertTrue(sukses_gpkg)
        self.assertTrue(os.path.exists(gpkg_file))

        lyr_gpkg = QgsVectorLayer(gpkg_file, "Baca_Ulang_GPKG", "ogr")
        self.assertTrue(lyr_gpkg.isValid())
        self.assertEqual(lyr_gpkg.featureCount(), 3)

        geojson_file = os.path.join(self.temp_dir, "hasil_uji.geojson")
        sukses_json, msg_json = ekspor_layer(lyr, geojson_file, "GEOJSON")
        self.assertTrue(sukses_json)
        self.assertTrue(os.path.exists(geojson_file))

        lyr_json = QgsVectorLayer(geojson_file, "Baca_Ulang_GeoJSON", "ogr")
        self.assertTrue(lyr_json.isValid())
        self.assertEqual(lyr_json.featureCount(), 3)

    def test_pembuatan_laporan(self):
        hp = HasilPipeline()
        hp.sukses = True
        hp.waktu_eksekusi_detik = 2.45
        hp.ringkasan = {
            "total_data_diproses": 100,
            "total_data_valid": 95,
            "total_data_bermasalah": 5,
            "jtr_snapped": 12,
            "jtr_utuh": 30,
            "dangling_terdeteksi": 8,
            "dangling_tersambung": 6,
            "dangling_tak_tersambung": 2,
            "app_total": 50,
            "app_ada": 42,
            "app_tidak_ada": 8,
            "sltr_usulan_dibuat": 7,
            "app_tanpa_usulan": 1,
        }

        teks = buat_ringkasan_teks(hp)
        self.assertIn("RINGKASAN HASIL OTOMATISASI TOPOLOGI", teks)
        self.assertIn("SUKSES", teks)
        self.assertIn("2.45 detik", teks)

        laporan_file = os.path.join(self.temp_dir, "laporan_hasil.xlsx")
        sukses_lap, msg_lap = buat_laporan_excel(hp, laporan_file)
        self.assertTrue(sukses_lap)
        self.assertTrue(
            os.path.exists(laporan_file) or os.path.exists(os.path.join(self.temp_dir, "laporan_hasil.csv"))
        )

    def test_ekspor_shapefile_dan_semua_hasil(self):
        """Uji coba ekspor ESRI Shapefile serta ekspor multi-layer via ekspor_semua_hasil."""
        lyr = QgsVectorLayer("Point?crs=EPSG:32750", "Uji_SHP", "memory")
        lyr.dataProvider().addAttributes([QgsField("ID", QVariant.String, len=10)])
        lyr.updateFields()
        lyr.dataProvider().addFeatures([buat_fitur_titik(1, 10.0, 10.0, "A-01")])

        shp_path = os.path.join(self.temp_dir, "uji_ekspor.shp")
        ok_shp, _ = ekspor_layer(lyr, shp_path, "SHP")
        self.assertTrue(ok_shp)
        self.assertTrue(os.path.exists(shp_path))

        hp = HasilPipeline(layer_app_anomali=lyr)
        res_all = ekspor_semua_hasil(hp, os.path.join(self.temp_dir, "semua.gpkg"), "GPKG")
        self.assertIn("APP_Anomali", res_all)
        self.assertTrue(res_all["APP_Anomali"][0])

    def test_ekspor_layer_invalid_dan_laporan_kosong(self):
        """Uji coba ketahanan saat layer ekspor None dan ringkasan hasil kosong."""
        ok, msg = ekspor_layer(None, os.path.join(self.temp_dir, "x.gpkg"), "GPKG")
        self.assertFalse(ok)
        self.assertIn("tidak valid", msg.lower())

        teks_kosong = buat_ringkasan_teks(HasilPipeline())
        self.assertIn("RINGKASAN HASIL OTOMATISASI TOPOLOGI", teks_kosong)


class TestPipelineDanUI(unittest.TestCase):
    """Pengujian orkestrasi pipeline menyeluruh dan integrasi antarmuka UI."""

    def test_pipeline_end_to_end_dan_keutuhan_data_sumber(self):
        lyr_gardu = QgsVectorLayer("Point?crs=EPSG:32750", "Gardu_Test", "memory")
        pr_g = lyr_gardu.dataProvider()
        pr_g.addAttributes([QgsField("ID", QVariant.String, len=50)])
        lyr_gardu.updateFields()
        pr_g.addFeatures([buat_fitur_titik(1, 0.0, 0.0, "G-01")])

        lyr_jtr = QgsVectorLayer("LineString?crs=EPSG:32750", "JTR_Test", "memory")
        pr_j = lyr_jtr.dataProvider()
        pr_j.addAttributes([QgsField("ID", QVariant.String, len=50)])
        lyr_jtr.updateFields()
        pr_j.addFeatures([
            buat_fitur_garis(1, [(4.0, 0.0), (50.0, 0.0)], "JTR-01"),
            buat_fitur_garis(2, [(53.0, 0.0), (100.0, 0.0)], "JTR-02"),
        ])

        lyr_app = QgsVectorLayer("Point?crs=EPSG:32750", "APP_Test", "memory")
        pr_a = lyr_app.dataProvider()
        pr_a.addAttributes([QgsField("ID", QVariant.String, len=50)])
        lyr_app.updateFields()
        pr_a.addFeatures([
            buat_fitur_titik(1, 20.0, 0.1, "APP-01"),
            buat_fitur_titik(2, 20.0, 8.0, "APP-02"),
        ])

        wkt_gardu_asli = [f.geometry().asWkt() for f in lyr_gardu.getFeatures()]
        wkt_jtr_asli = [f.geometry().asWkt() for f in lyr_jtr.getFeatures()]
        wkt_app_asli = [f.geometry().asWkt() for f in lyr_app.getFeatures()]

        cfg = PipelineConfig(
            layer_gardu=lyr_gardu,
            layer_jtr=lyr_jtr,
            layer_app=lyr_app,
            field_id_gardu="ID",
            field_id_jtr="ID",
            field_id_app="ID",
            toleransi=ToleransiConfig(
                jtr_gardu_m=10.0,
                dangling_m=8.0,
                app_cover_m=0.5,
                app_usulan_maks_m=50.0,
            ),
            proses_snapping=True,
            proses_dangling=True,
            proses_anomali_app=True,
            proses_styling=True,
            proses_layer_group=True,
        )

        progress_calls = []
        def on_prog(p, t):
            progress_calls.append((p, t))

        hasil = jalankan_pipeline(cfg, progress_cb=on_prog)

        self.assertTrue(hasil.sukses)
        self.assertGreaterEqual(len(progress_calls), 8)
        self.assertEqual(progress_calls[-1][0], 100)

        self.assertEqual(hasil.ringkasan["jtr_snapped"], 1)
        self.assertEqual(hasil.ringkasan["app_ada"], 1)
        self.assertEqual(hasil.ringkasan["app_tidak_ada"], 1)
        self.assertEqual(hasil.ringkasan["sltr_usulan_dibuat"], 1)

        wkt_gardu_sesudah = [f.geometry().asWkt() for f in lyr_gardu.getFeatures()]
        wkt_jtr_sesudah = [f.geometry().asWkt() for f in lyr_jtr.getFeatures()]
        wkt_app_sesudah = [f.geometry().asWkt() for f in lyr_app.getFeatures()]

        self.assertEqual(wkt_gardu_asli, wkt_gardu_sesudah)
        self.assertEqual(wkt_jtr_asli, wkt_jtr_sesudah)
        self.assertEqual(wkt_app_asli, wkt_app_sesudah)

    def test_ui_dialog_instansiasi_dan_validasi(self):
        # Bersihkan layer project sementara agar dialog mulai dari kondisi kosong
        QgsProject.instance().removeAllMapLayers()
        dlg = GeoConnectAIDialog()
        self.assertIsNotNone(dlg)
        self.assertIn("GeoConnect-AI", dlg.windowTitle())

        # Tombol jalankan default disable jika layer belum dipilih
        self.assertFalse(dlg.btn_jalankan.isEnabled())
        dlg.close()

    def test_ui_kuota_lisensi_dan_tombol_bayar(self):
        """UI wajib menampilkan badge kuota 5x, tombol Upgrade Pro, dan mengaktifkan lisensi."""
        QgsProject.instance().removeAllMapLayers()
        dlg = GeoConnectAIDialog()
        try:
            dlg.manajer_lisensi.reset_kuota_untuk_uji()
            dlg._perbarui_tampilan_lisensi()
            self.assertIn("5/5", dlg.lbl_lisensi.text())
            self.assertEqual(dlg.btn_bayar.text(), "Upgrade Pro / Beli Lisensi")
            self.assertTrue(dlg._overlay_kunci.isHidden())
            self.assertTrue(dlg._content_container.isEnabled())
            self.assertIsNone(dlg._content_container.graphicsEffect())

            for _ in range(5):
                dlg.manajer_lisensi.catat_pemakaian()
            dlg._perbarui_tampilan_lisensi()
            self.assertIn("0/5", dlg.lbl_lisensi.text())
            self.assertFalse(dlg.manajer_lisensi.boleh_jalankan())
            self.assertFalse(dlg._overlay_kunci.isHidden())
            self.assertFalse(dlg._content_container.isEnabled())
            self.assertIsNotNone(dlg._content_container.graphicsEffect())
            self.assertTrue(
                "jam" in dlg._lbl_overlay_ket.text() or "menit" in dlg._lbl_overlay_ket.text()
            )

            ok, _ = dlg.manajer_lisensi.aktivasi_lisensi("GC-PRO-2026-PLN1")
            self.assertTrue(ok)
            dlg._perbarui_tampilan_lisensi()
            self.assertIn("PRO", dlg.lbl_lisensi.text())
            self.assertTrue(dlg.manajer_lisensi.boleh_jalankan())
            self.assertTrue(dlg._overlay_kunci.isHidden())
            self.assertTrue(dlg._content_container.isEnabled())
            self.assertIsNone(dlg._content_container.graphicsEffect())
        finally:
            dlg.manajer_lisensi.reset_kuota_untuk_uji()
            dlg.close()


class TestDatasetAsliSBJ0045(unittest.TestCase):
    """Pengujian langsung terhadap dataset nyata PT PLN UID Kaltimtara: Gardu SBJ0045."""

    def setUp(self):
        self.sbj_dir = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "SBJ0045")
        )
        if not os.path.exists(os.path.join(self.sbj_dir, "SBJ0045_GARDU.gpkg")):
            self.skipTest("Berkas dataset lokal SBJ0045/*.gpkg tidak tersedia.")

        self.lyr_gardu = QgsVectorLayer(
            os.path.join(self.sbj_dir, "SBJ0045_GARDU.gpkg"), "SBJ0045_GARDU", "ogr"
        )
        self.lyr_jtr = QgsVectorLayer(
            os.path.join(self.sbj_dir, "SBJ0045_JTR.gpkg"), "SBJ0045_JTR", "ogr"
        )
        self.lyr_sltr = QgsVectorLayer(
            os.path.join(self.sbj_dir, "SBJ0045_SLTR.gpkg"), "SBJ0045_SLTR", "ogr"
        )
        self.lyr_app = QgsVectorLayer(
            os.path.join(self.sbj_dir, "SBJ0045_APP1.gpkg"), "SBJ0045_APP1", "ogr"
        )
        self.lyr_tiang = QgsVectorLayer(
            os.path.join(self.sbj_dir, "SBJ0045_TIANG.gpkg"), "SBJ0045_TIANG", "ogr"
        )

    def test_sbj0045_dengan_sltr_dan_tanpa_sltr(self):
        self.assertTrue(self.lyr_gardu.isValid())
        self.assertTrue(self.lyr_jtr.isValid())
        self.assertTrue(self.lyr_sltr.isValid())
        self.assertTrue(self.lyr_app.isValid())
        self.assertTrue(self.lyr_tiang.isValid())

        # 1. Uji dengan layer SLTR asli & Tiang (semua 189 APP terdeteksi ADA, 189 SLTR asli & 10 Tiang ikut ter-copy ke hasil)
        cfg_full = PipelineConfig(
            layer_gardu=self.lyr_gardu,
            layer_jtr=self.lyr_jtr,
            layer_sltr=self.lyr_sltr,
            layer_app=self.lyr_app,
            layer_tiang=self.lyr_tiang,
            toleransi=ToleransiConfig(
                jtr_gardu_m=10.0,
                dangling_m=8.0,
                app_cover_m=0.5,
                app_usulan_maks_m=50.0,
            ),
        )
        hasil_full = jalankan_pipeline(cfg_full)
        self.assertTrue(hasil_full.sukses)
        self.assertEqual(hasil_full.nama_grup_hasil, "SBJ0045_done")
        self.assertEqual(hasil_full.ringkasan["total_data_valid"], 394)
        self.assertEqual(hasil_full.ringkasan["jtr_snapped"], 2)
        self.assertEqual(hasil_full.ringkasan["app_total"], 189)
        self.assertEqual(hasil_full.ringkasan["app_ada"], 189)
        self.assertEqual(hasil_full.ringkasan["app_tidak_ada"], 0)
        self.assertEqual(hasil_full.ringkasan["sltr_asli_disalin"], 189)
        self.assertEqual(hasil_full.ringkasan["tiang_disalin"], 10)
        self.assertIsNotNone(hasil_full.layer_tiang_hasil)
        self.assertEqual(hasil_full.layer_tiang_hasil.featureCount(), 10)
        self.assertEqual(hasil_full.layer_sltr_usulan.featureCount(), 189)

        # Snapping tidak boleh memutus SLTR & Tiang: setiap ujung SLTR asli dan setiap
        # Tiang yang semula menempel pada JTR harus tetap menempel pada JTR hasil snapping.
        geom_jtr_hasil = QgsGeometry.unaryUnion(
            [f.geometry() for f in hasil_full.layer_jtr_snapped.getFeatures()]
        )
        metode = {f["METODE"] for f in hasil_full.layer_jtr_snapped.getFeatures()}
        self.assertIn("SAMBUNG_TIANG", metode)
        for f_t in hasil_full.layer_tiang_hasil.getFeatures():
            self.assertLess(geom_jtr_hasil.distance(f_t.geometry()), 0.01)

        # Ujung SLTR yang semula menempel di vertex JTR asli tetap menempel setelah snapping
        from qgis.core import QgsCoordinateTransform
        tr = QgsCoordinateTransform(
            self.lyr_jtr.crs(), hasil_full.layer_jtr_snapped.crs(), QgsProject.instance()
        )
        geom_jtr_asli = QgsGeometry.unaryUnion([
            QgsGeometry(f.geometry()) for f in self.lyr_jtr.getFeatures()
        ])
        geom_jtr_asli.transform(tr)
        for f_s in hasil_full.layer_sltr_usulan.getFeatures():
            pts = f_s.geometry().asPolyline()
            for p in (pts[0], pts[-1]):
                g_p = QgsGeometry.fromPointXY(p)
                if geom_jtr_asli.distance(g_p) < 0.01:
                    self.assertLess(geom_jtr_hasil.distance(g_p), 0.01)

        # Pastikan ID_APP unik (IDPELANGGAN, bukan KODE_GARDU)
        id_apps = [
            f["ID_APP"] for f in hasil_full.layer_app_anomali.getFeatures()
        ]
        self.assertEqual(len(set(id_apps)), 189)
        self.assertNotIn("GD SBJ0045", id_apps)

        # Pastikan ID_JTR unik (description segmen SUTR, bukan location_gardu)
        id_jtrs = [
            f["ID_JTR"] for f in hasil_full.layer_jtr_snapped.getFeatures()
        ]
        self.assertEqual(len(set(id_jtrs)), 5)

        # 2. Uji skenario tanpa SLTR (untuk menguji generator SLTR Usulan ke 5 segmen JTR aktif SBJ0045)
        cfg_no_sltr = PipelineConfig(
            layer_gardu=self.lyr_gardu,
            layer_jtr=self.lyr_jtr,
            layer_sltr=None,
            layer_app=self.lyr_app,
            toleransi=ToleransiConfig(
                jtr_gardu_m=10.0,
                dangling_m=8.0,
                app_cover_m=0.5,
                app_usulan_maks_m=50.0,
            ),
        )
        hasil_no_sltr = jalankan_pipeline(cfg_no_sltr)
        self.assertTrue(hasil_no_sltr.sukses)
        self.assertEqual(hasil_no_sltr.ringkasan["app_tidak_ada"], 189)
        # Karena semua 5 segmen JTR terhubung (termasuk T-junction JTR 2, JTR 4, JTR 5),
        # maka 130 APP yang berjarak <= 50m ke 5 segmen JTR aktif harus mendapat SLTR Usulan!
        self.assertEqual(hasil_no_sltr.ringkasan["sltr_usulan_dibuat"], 130)
        self.assertEqual(hasil_no_sltr.ringkasan["app_tanpa_usulan"], 59)

    def test_dialog_auto_deteksi_layer_sbj0045(self):
        """Dropdown harus memilih layer sesuai perannya (bukan layer pertama default)."""
        prj = QgsProject.instance()
        prj.removeAllMapLayers()
        for lyr in (self.lyr_app, self.lyr_gardu, self.lyr_jtr, self.lyr_sltr, self.lyr_tiang):
            prj.addMapLayer(QgsVectorLayer(lyr.source(), lyr.name(), "ogr"))
        dlg = GeoConnectAIDialog()
        self.assertEqual(dlg.cbo_app.currentLayer().name(), "SBJ0045_APP1")
        self.assertEqual(dlg.cbo_gardu.currentLayer().name(), "SBJ0045_GARDU")
        self.assertEqual(dlg.cbo_jtr.currentLayer().name(), "SBJ0045_JTR")
        self.assertEqual(dlg.cbo_sltr.currentLayer().name(), "SBJ0045_SLTR")
        self.assertEqual(dlg.cbo_tiang.currentLayer().name(), "SBJ0045_TIANG")
        dlg.close()
        prj.removeAllMapLayers()


class TestTuningDanSimbologiBaru(unittest.TestCase):
    """Pengujian regresi ketahanan atribut panjang, rekonstruksi koordinat, poligon gardu, dan simbol baru."""

    def test_atribut_panjang_tidak_membuang_fitur_di_memory_layer(self):
        lyr_g = QgsVectorLayer("Point?crs=EPSG:3857", "G", "memory")
        fg = QgsFeature(lyr_g.fields())
        fg.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(12934000.0, -209000.0)))
        lyr_g.dataProvider().addFeatures([fg])

        # String > 50 char pada JTR (seperti SUTR_GD SBJ0040_A_A001L002L001R002_A001L002L001R002L014)
        # dan string > 150 char pada APP tidak boleh menggugurkan fitur di QgsMemoryProvider
        id_jtr_panjang = "SUTR_GD SBJ0040_A_A001L002L001R002_A001L002L001R002L014_EXTRA"
        url_panjang = "https://example.pln.co.id/foto/" + ("x" * 220)

        lyr_j = QgsVectorLayer("LineString?crs=EPSG:3857", "J", "memory")
        pr_j = lyr_j.dataProvider()
        pr_j.addAttributes([QgsField("description", QVariant.String)])
        lyr_j.updateFields()
        fj = QgsFeature(lyr_j.fields())
        fj.setGeometry(QgsGeometry.fromPolylineXY([
            QgsPointXY(12934000.0, -209000.0),
            QgsPointXY(12934050.0, -209000.0),
        ]))
        fj.setAttributes([id_jtr_panjang])
        pr_j.addFeatures([fj])

        lyr_a = QgsVectorLayer("Point?crs=EPSG:3857", "A", "memory")
        pr_a = lyr_a.dataProvider()
        pr_a.addAttributes([
            QgsField("IDPELANGGAN", QVariant.String),
            QgsField("PHOTOS", QVariant.String),
        ])
        lyr_a.updateFields()
        feats_a = []
        for idx_a in range(1, 51):
            fa = QgsFeature(lyr_a.fields())
            fa.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(12934000.0 + idx_a, -209000.0)))
            fa.setAttributes([f"23210000{idx_a:04d}", url_panjang])
            feats_a.append(fa)
        pr_a.addFeatures(feats_a)

        hasil = jalankan_pipeline(PipelineConfig(
            layer_gardu=lyr_g,
            layer_jtr=lyr_j,
            layer_app=lyr_a,
            field_id_app="IDPELANGGAN",
            sltr_berantai=True,
            proses_layer_group=False,
        ))
        self.assertTrue(hasil.sukses, hasil.pesan_error)
        self.assertEqual(hasil.layer_jtr_snapped.featureCount(), 1)
        self.assertEqual(hasil.layer_app_anomali.featureCount(), 50)
        self.assertEqual(hasil.ringkasan["app_ada"], 50)

    def test_rekonstruksi_latlon_dan_gardu_poligon(self):
        # 1. Gardu poligon (seperti GARDU_DISTRIBUSI MultiPolygon pada skema MAS8)
        lyr_g_poly = QgsVectorLayer("MultiPolygon?crs=EPSG:3857", "GARDU_DISTRIBUSI", "memory")
        pr_gp = lyr_g_poly.dataProvider()
        pr_gp.addAttributes([QgsField("assetnum", QVariant.String)])
        lyr_g_poly.updateFields()
        fg = QgsFeature(lyr_g_poly.fields())
        fg.setGeometry(QgsGeometry.fromWkt(
            "MULTIPOLYGON (((12934000 -209000, 12934006 -209000, 12934006 -208994, 12934000 -208994, 12934000 -209000)))"
        ))
        fg.setAttributes(["GD-MAS8-001"])
        pr_gp.addFeatures([fg])

        val_g = validasi_data(lyr_g_poly, "GARDU")
        self.assertEqual(len(val_g.valid), 1)
        self.assertEqual(len(val_g.bermasalah), 0)
        self.assertEqual(val_g.valid[0].geometry().type(), 0)  # PointGeometry

        # 2. APP tanpa geometri atau di (0, 0) tetapi memiliki atribut LAT & LONG valid
        lyr_a = QgsVectorLayer("Point?crs=EPSG:3857", "APP_KOSONG_GEOM", "memory")
        pr_a = lyr_a.dataProvider()
        pr_a.addAttributes([
            QgsField("assetnum", QVariant.String),
            QgsField("LAT", QVariant.Double),
            QgsField("LONG", QVariant.Double),
        ])
        lyr_a.updateFields()
        fa1 = QgsFeature(lyr_a.fields())
        fa1.setAttributes(["APP-NO-GEOM", -1.87185, 116.12165])
        fa2 = QgsFeature(lyr_a.fields())
        fa2.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(0.0, 0.0)))
        fa2.setAttributes(["APP-ZERO-GEOM", -1.87200, 116.12200])
        pr_a.addFeatures([fa1, fa2])

        val_a = validasi_data(lyr_a, "APP")
        self.assertEqual(len(val_a.valid), 2)
        self.assertEqual(len(val_a.bermasalah), 0)
        for ft in val_a.valid:
            pt = ft.geometry().asPoint()
            self.assertGreater(pt.x(), 12000000.0)
            self.assertLess(pt.y(), -100000.0)

    def test_simbologi_tiang_gardu_sltr_dan_jtr_sesuai_evaluasi(self):
        lyr_t = QgsVectorLayer("Point?crs=EPSG:3857", "Tiang TR", "memory")
        lyr_g = QgsVectorLayer("Point?crs=EPSG:3857", "Gardu Distribusi", "memory")
        lyr_s = QgsVectorLayer("LineString?crs=EPSG:3857", "SLTR Berantai Usulan", "memory")
        lyr_s.dataProvider().addAttributes([QgsField("STATUS", QVariant.String)])
        lyr_s.updateFields()
        lyr_j = QgsVectorLayer("LineString?crs=EPSG:3857", "JTR Snapping", "memory")
        lyr_j.dataProvider().addAttributes([QgsField("STATUS", QVariant.String)])
        lyr_j.updateFields()

        self.assertTrue(terapkan_style_tiang(lyr_t))
        self.assertTrue(terapkan_style_gardu(lyr_g))
        self.assertTrue(terapkan_style_sltr_usulan(lyr_s))
        self.assertTrue(terapkan_style_jtr_snapping(lyr_j))

        # Tiang: titik hitam sederhana ringan tanpa halo putih
        sym_t = lyr_t.renderer().symbol()
        self.assertEqual(sym_t.color().name().lower(), "#111827")
        self.assertLessEqual(sym_t.size(), 2.0)

        # Gardu: Segitiga Kerucut biru
        from qgis.core import Qgis
        sym_g = lyr_g.renderer().symbol()
        self.assertEqual(sym_g.color().name().lower(), "#1d4ed8")
        sl_g = sym_g.symbolLayer(0)
        self.assertEqual(sl_g.shape(), Qgis.MarkerShape.Triangle)

        # SLTR Final: 1 simbol tunggal warna gelap (#14532d)
        from qgis.core import QgsSingleSymbolRenderer
        self.assertIsInstance(lyr_s.renderer(), QgsSingleSymbolRenderer)
        self.assertEqual(lyr_s.renderer().symbol().color().name().lower(), "#14532d")

        # JTR Final: 1 simbol tunggal warna terang mencolok (#00b8ff)
        self.assertIsInstance(lyr_j.renderer(), QgsSingleSymbolRenderer)
        self.assertEqual(lyr_j.renderer().symbol().color().name().lower(), "#00b8ff")

    def test_dua_layer_garis_sltr_dan_jtr_final_tersambung(self):
        """SLTR Final dan JTR Final tampil sebagai 2 layer 1-simbol yang tersambung rapat & menutup celah JTR."""
        prj = QgsProject.instance()
        prj.removeAllMapLayers()
        try:
            lyr_g = QgsVectorLayer("Point?crs=EPSG:32750", "UNIFIED_GARDU", "memory")
            fg = QgsFeature(lyr_g.fields())
            fg.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(520000.0, 9880000.0)))
            lyr_g.dataProvider().addFeatures([fg])

            # JTR-1 (tersambung gardu) dan JTR-2 terpisah celah tipis 1.8m (seperti screenshot user)
            lyr_j = QgsVectorLayer("LineString?crs=EPSG:32750", "UNIFIED_JTR", "memory")
            fj1 = QgsFeature(lyr_j.fields())
            fj1.setGeometry(QgsGeometry.fromPolylineXY([
                QgsPointXY(520005.0, 9880000.0),
                QgsPointXY(520060.0, 9880000.0),
            ]))
            fj2 = QgsFeature(lyr_j.fields())
            fj2.setGeometry(QgsGeometry.fromPolylineXY([
                QgsPointXY(520058.0, 9880001.8),
                QgsPointXY(520100.0, 9880001.8),
            ]))
            lyr_j.dataProvider().addFeatures([fj1, fj2])

            # SLTR asli berada 0.4 m di atas tengah JTR dan berakhir di APP-1
            lyr_s = QgsVectorLayer("LineString?crs=EPSG:32750", "UNIFIED_SLTR", "memory")
            fs = QgsFeature(lyr_s.fields())
            fs.setGeometry(QgsGeometry.fromPolylineXY([
                QgsPointXY(520030.0, 9880000.4),
                QgsPointXY(520030.0, 9880015.0),
            ]))
            lyr_s.dataProvider().addFeatures([fs])

            lyr_a = QgsVectorLayer("Point?crs=EPSG:32750", "UNIFIED_APP", "memory")
            fa1 = QgsFeature(lyr_a.fields())
            fa1.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(520030.0, 9880015.0)))
            fa2 = QgsFeature(lyr_a.fields())
            fa2.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(520040.0, 9880025.0)))
            lyr_a.dataProvider().addFeatures([fa1, fa2])

            hasil = jalankan_pipeline(PipelineConfig(
                layer_gardu=lyr_g,
                layer_jtr=lyr_j,
                layer_sltr=lyr_s,
                layer_app=lyr_a,
                sltr_berantai=True,
                proses_styling=True,
                proses_layer_group=True,
            ))
            self.assertTrue(hasil.sukses, hasil.pesan_error)
            self.assertIsNone(hasil.layer_dangling)
            self.assertIsNotNone(hasil.layer_jtr_snapped)
            self.assertIsNotNone(hasil.layer_sltr_usulan)
            self.assertEqual(hasil.layer_jtr_snapped.name(), "JTR Final")
            self.assertEqual(hasil.layer_sltr_usulan.name(), "SLTR Final")

            # Pastikan celah 1.8m antar JTR-1 & JTR-2 otomatis menutup (jarak 0.000m!)
            feats_jtr = list(hasil.layer_jtr_snapped.getFeatures())
            self.assertEqual(feats_jtr[0].geometry().distance(feats_jtr[1].geometry()), 0.0)

            # Pastikan ujung pangkal SLTR asli ter-snap presisi 0.000 m ke JTR + vertex disisipkan
            pts_jtr = feats_jtr[0].geometry().asPolyline()
            self.assertTrue(any(abs(p.x() - 520030.0) < 1e-3 and abs(p.y() - 9880000.0) < 1e-3 for p in pts_jtr))
            feat_sltr_asli = next(f for f in hasil.layer_sltr_usulan.getFeatures() if f["STATUS"] == "ASLI")
            pts_sltr = feat_sltr_asli.geometry().asPolyline()
            self.assertAlmostEqual(pts_sltr[0].y(), 9880000.0, places=3)

            # Pastikan masing-masing memakai SingleSymbolRenderer (bukan 2 sub-layer!)
            from qgis.core import QgsSingleSymbolRenderer
            self.assertIsInstance(hasil.layer_jtr_snapped.renderer(), QgsSingleSymbolRenderer)
            self.assertIsInstance(hasil.layer_sltr_usulan.renderer(), QgsSingleSymbolRenderer)

            # Pastikan layer group menampilkan SLTR Final & JTR Final + layer titik tanpa Dangling
            grup = prj.layerTreeRoot().findGroup(hasil.nama_grup_hasil)
            self.assertIsNotNone(grup)
            nama_layers_grup = [node.layer().name() for node in grup.findLayers() if node.layer() is not None]
            self.assertIn("SLTR Final", nama_layers_grup)
            self.assertIn("JTR Final", nama_layers_grup)
            self.assertIn("APP Anomali", nama_layers_grup)
            self.assertIn("Gardu Distribusi", nama_layers_grup)
            self.assertNotIn("Penyambungan Dangling", nama_layers_grup)
        finally:
            prj.removeAllMapLayers()


class TestKawasanSpasial(unittest.TestCase):
    """Pengujian kecerdasan kawasan fisik (Gardu + SLTR + APP) untuk kasus SBJ0140 & SBJ0141."""

    GDB_PATH = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "MyProject1.gdb", "MyProject1.gdb")
    )

    @staticmethod
    def _buat_layer_sub(src_layer, nama_mem: str, predicate, filter_bb_utm=None):
        from qgis.core import QgsCoordinateTransform, QgsFeatureRequest

        wkb_str = QgsWkbTypes.displayString(src_layer.wkbType())
        crs_auth = src_layer.crs().authid() or "EPSG:3857"
        mem = QgsVectorLayer(f"{wkb_str}?crs={crs_auth}", nama_mem, "memory")
        pr = mem.dataProvider()
        new_fields = []
        idx_map = []
        for si, sf in enumerate(src_layer.fields()):
            s_low = sf.name().lower()
            t_low = (sf.typeName() or "").lower()
            if s_low == "fid" or any(b in t_low for b in ("binary", "blob", "bytearray")):
                continue
            nf = QgsField(sf)
            if not (nf.isNumeric() if hasattr(nf, "isNumeric") else False) and "date" not in t_low and "time" not in t_low:
                nf.setLength(0)
            new_fields.append(nf)
            idx_map.append(si)
        pr.addAttributes(new_fields)
        mem.updateFields()

        iter_feats = None
        if filter_bb_utm is not None:
            crs_w = QgsCoordinateReferenceSystem("EPSG:32750")
            tr_inv = QgsCoordinateTransform(crs_w, src_layer.crs(), QgsProject.instance())
            bb_src = tr_inv.transformBoundingBox(filter_bb_utm)
            feats_rect = list(src_layer.getFeatures(QgsFeatureRequest().setFilterRect(bb_src)))
            if feats_rect:
                iter_feats = feats_rect
        if iter_feats is None:
            iter_feats = src_layer.getFeatures()

        feats = []
        for f in iter_feats:
            if not f.geometry() or f.geometry().isNull():
                continue
            if predicate(f):
                nf = QgsFeature(mem.fields())
                nf.setGeometry(QgsGeometry(f.geometry()))
                nf.setAttributes([f.attribute(si) for si in idx_map])
                feats.append(nf)
        if feats:
            pr.addFeatures(feats)
        return mem

    @staticmethod
    def _pt_utm_ke_layer(x_utm: float, y_utm: float, target_crs):
        from qgis.core import QgsCoordinateTransform

        geom = QgsGeometry.fromPointXY(QgsPointXY(x_utm, y_utm))
        crs_w = QgsCoordinateReferenceSystem("EPSG:32750")
        if target_crs is not None and target_crs.isValid() and target_crs.authid() != "EPSG:32750":
            tr = QgsCoordinateTransform(crs_w, target_crs, QgsProject.instance())
            geom.transform(tr)
        return geom

    def _muat_gdb_layers(self):
        if not os.path.exists(self.GDB_PATH):
            self.skipTest("File MyProject1.gdb tidak ditemukan.")
        return {
            "g": QgsVectorLayer(f"{self.GDB_PATH}|layername=GARDU_TRAFO_ExportFeatures", "g", "ogr"),
            "a": QgsVectorLayer(f"{self.GDB_PATH}|layername=APP_ExportFeatures", "a", "ogr"),
            "s": QgsVectorLayer(f"{self.GDB_PATH}|layername=SLTR_ExportFeatures", "s", "ogr"),
            "j": QgsVectorLayer(f"{self.GDB_PATH}|layername=JTR_ExportFeatures", "j", "ogr"),
            "t": QgsVectorLayer(f"{self.GDB_PATH}|layername=TIANG_ExportFeatures", "t", "ogr"),
        }

    def test_sbj0140_rekonstruksi_jtr_tanpa_master(self):
        """Saat JTR berlabel SBJ0140 berada 770m di luar kawasan dan tidak ada MASTER, JTR wajib direkonstruksi di kawasan fisik SBJ0140."""
        from geoconnect_ai.core.snapping import _ekstrak_kumpulan_kode_gardu

        lyrs = self._muat_gdb_layers()
        prj = QgsProject.instance()
        prj.removeAllMapLayers()
        try:
            bb_sub = QgsRectangle(490000.0, 9879500.0, 494500.0, 9883500.0)
            pred_140 = lambda f: "SBJ140" in _ekstrak_kumpulan_kode_gardu(f)
            l_g = self._buat_layer_sub(lyrs["g"], "SBJ0140_GARDU", pred_140, bb_sub)
            l_a = self._buat_layer_sub(lyrs["a"], "SBJ0140_APP1", pred_140, bb_sub)
            l_s = self._buat_layer_sub(lyrs["s"], "SBJ0140_SLTR", pred_140, bb_sub)
            l_j = self._buat_layer_sub(lyrs["j"], "SBJ0140_JTR", pred_140, bb_sub)
            l_t = self._buat_layer_sub(lyrs["t"], "SBJ0140_TIANG", pred_140, bb_sub)

            hasil = jalankan_pipeline(PipelineConfig(
                layer_gardu=l_g,
                layer_jtr=l_j,
                layer_sltr=l_s,
                layer_app=l_a,
                layer_tiang=l_t,
                crs_kerja_auth_id="EPSG:32750",
                sltr_berantai=True,
                proses_layer_group=False,
            ))
            self.assertTrue(hasil.sukses, hasil.pesan_error)
            self.assertEqual(hasil.ringkasan["jtr_luar_kawasan_dibuang"], 2)
            self.assertGreaterEqual(hasil.ringkasan["jtr_rekonstruksi_kawasan"], 1)
            self.assertGreaterEqual(hasil.layer_jtr_snapped.featureCount(), 1)

            geom_jtr = QgsGeometry.unaryUnion([f.geometry() for f in hasil.layer_jtr_snapped.getFeatures()])
            crs_out = hasil.layer_jtr_snapped.crs()
            pt_gardu = self._pt_utm_ke_layer(492635.43, 9881234.45, crs_out)
            pt_jtr_nyasar = self._pt_utm_ke_layer(493075.0, 9882089.0, crs_out)
            self.assertLess(geom_jtr.distance(pt_gardu), 0.1)
            self.assertGreater(geom_jtr.distance(pt_jtr_nyasar), 250.0)
            self.assertEqual(hasil.ringkasan["app_tersambung_final"], 137)
        finally:
            prj.removeAllMapLayers()

    def test_sbj0140_master_suplai_dan_sbj0141_saring_keluar_kawasan(self):
        """SBJ0140 otomatis mengambil JTR kawasan dari MASTER, sementara SBJ0141 menyaring JTR berlabel SBJ0141 yang berada di kawasan SBJ0140."""
        from geoconnect_ai.core.snapping import _ekstrak_kumpulan_kode_gardu

        lyrs = self._muat_gdb_layers()
        prj = QgsProject.instance()
        prj.removeAllMapLayers()
        try:
            bb_area_utm = QgsRectangle(491000.0, 9880000.0, 494000.0, 9883000.0)
            l_master_j = self._buat_layer_sub(lyrs["j"], "JTR_ExportFeatures", lambda f: True, bb_area_utm)
            l_master_t = self._buat_layer_sub(lyrs["t"], "TIANG_ExportFeatures", lambda f: True, bb_area_utm)
            grp_m = prj.layerTreeRoot().addGroup("MASTER")
            prj.addMapLayer(l_master_j, False)
            prj.addMapLayer(l_master_t, False)
            grp_m.addLayer(l_master_j)
            grp_m.addLayer(l_master_t)

            # 1. Uji SBJ0140 mengambil JTR fisik kawasan dari MASTER
            pred_140 = lambda f: "SBJ140" in _ekstrak_kumpulan_kode_gardu(f)
            hasil_140 = jalankan_pipeline(PipelineConfig(
                layer_gardu=self._buat_layer_sub(lyrs["g"], "SBJ0140_GARDU", pred_140, bb_area_utm),
                layer_jtr=self._buat_layer_sub(lyrs["j"], "SBJ0140_JTR", pred_140, bb_area_utm),
                layer_sltr=self._buat_layer_sub(lyrs["s"], "SBJ0140_SLTR", pred_140, bb_area_utm),
                layer_app=self._buat_layer_sub(lyrs["a"], "SBJ0140_APP1", pred_140, bb_area_utm),
                layer_tiang=self._buat_layer_sub(lyrs["t"], "SBJ0140_TIANG", pred_140, bb_area_utm),
                crs_kerja_auth_id="EPSG:32750",
                sltr_berantai=True,
                proses_layer_group=False,
            ))
            self.assertTrue(hasil_140.sukses, hasil_140.pesan_error)
            self.assertEqual(hasil_140.ringkasan["jtr_luar_kawasan_dibuang"], 2)
            self.assertGreaterEqual(hasil_140.ringkasan["jtr_master_diambil"], 2)
            geom_140 = QgsGeometry.unaryUnion([f.geometry() for f in hasil_140.layer_jtr_snapped.getFeatures()])
            pt_140 = self._pt_utm_ke_layer(492635.43, 9881234.45, hasil_140.layer_jtr_snapped.crs())
            self.assertLess(geom_140.distance(pt_140), 0.1)
            self.assertEqual(hasil_140.ringkasan["app_tersambung_final"], 137)

            # 2. Uji SBJ0141 menyaring keluar JTR berlabel SBJ0141 yang menyasar ke kawasan SBJ0140
            pred_141 = lambda f: "SBJ141" in _ekstrak_kumpulan_kode_gardu(f)
            hasil_141 = jalankan_pipeline(PipelineConfig(
                layer_gardu=self._buat_layer_sub(lyrs["g"], "SBJ0141_GARDU", pred_141, bb_area_utm),
                layer_jtr=self._buat_layer_sub(lyrs["j"], "SBJ0141_JTR", pred_141, bb_area_utm),
                layer_sltr=self._buat_layer_sub(lyrs["s"], "SBJ0141_SLTR", pred_141, bb_area_utm),
                layer_app=self._buat_layer_sub(lyrs["a"], "SBJ0141_APP1", pred_141, bb_area_utm),
                layer_tiang=self._buat_layer_sub(lyrs["t"], "SBJ0141_TIANG", pred_141, bb_area_utm),
                crs_kerja_auth_id="EPSG:32750",
                sltr_berantai=True,
                proses_layer_group=False,
            ))
            self.assertTrue(hasil_141.sukses, hasil_141.pesan_error)
            self.assertGreaterEqual(hasil_141.ringkasan["jtr_luar_kawasan_dibuang"], 2)
            geom_141 = QgsGeometry.unaryUnion([f.geometry() for f in hasil_141.layer_jtr_snapped.getFeatures()])
            crs_141 = hasil_141.layer_jtr_snapped.crs()
            self.assertLess(geom_141.distance(self._pt_utm_ke_layer(492299.66, 9881020.05, crs_141)), 0.1)
            self.assertGreater(geom_141.distance(self._pt_utm_ke_layer(492850.0, 9881200.0, crs_141)), 50.0)
        finally:
            prj.removeAllMapLayers()


class TestLintasDataDanSimpanPermanen(unittest.TestCase):
    """Pengujian dataset daerah berbeda (EPSG:4326, tanpa SLTR awal, spasi renggang) dan penyimpanan GPKG permanen."""

    def test_lintas_data_berbeda_dan_simpan_permanen_gpkg(self):
        import shutil
        import tempfile
        from geoconnect_ai.core.sltr_berantai import _segmen_berpotongan

        tmp_dir = tempfile.mkdtemp(prefix="geoconnect_perm_")
        prj = QgsProject.instance()
        prj.removeAllMapLayers()
        try:
            # Koordinat WGS84 (EPSG:4326) di wilayah lain dengan spasi renggang ~75m antar pelanggan/tiang
            # (~1 deg lat ~ 110.57 km -> 0.00068 deg ~ 75m; ~1 deg lon eq ~ 111.32 km -> 0.00067 deg ~ 75m)
            lyr_g = QgsVectorLayer("Point?crs=EPSG:4326", "GD900_TRAFO", "memory")
            lyr_g.dataProvider().addAttributes([QgsField("kode_trafo", QVariant.String)])
            lyr_g.updateFields()
            fg = QgsFeature(lyr_g.fields())
            fg.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(117.15000, -0.50000)))
            fg.setAttributes(["GD900"])
            lyr_g.dataProvider().addFeatures([fg])

            lyr_t = QgsVectorLayer("Point?crs=EPSG:4326", "GD900_POLE", "memory")
            lyr_t.dataProvider().addAttributes([QgsField("no_tiang", QVariant.String), QgsField("kode_trafo", QVariant.String)])
            lyr_t.updateFields()
            pts_tiang = [(117.15068, -0.50000), (117.15136, -0.50000)]
            feats_t = []
            for idx_t, (tx, ty) in enumerate(pts_tiang, start=1):
                ft = QgsFeature(lyr_t.fields())
                ft.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(tx, ty)))
                ft.setAttributes([f"T-{idx_t}", "GD900"])
                feats_t.append(ft)
            lyr_t.dataProvider().addFeatures(feats_t)

            lyr_j = QgsVectorLayer("LineString?crs=EPSG:4326", "GD900_JARINGAN_TR", "memory")
            lyr_j.dataProvider().addAttributes([QgsField("id_jtr", QVariant.String), QgsField("kode_trafo", QVariant.String)])
            lyr_j.updateFields()
            fj = QgsFeature(lyr_j.fields())
            fj.setGeometry(QgsGeometry.fromPolylineXY([
                QgsPointXY(117.15004, -0.50000),
                QgsPointXY(117.15068, -0.50000),
                QgsPointXY(117.15136, -0.50000),
            ]))
            fj.setAttributes(["JTR-900", "GD900"])
            lyr_j.dataProvider().addFeatures([fj])

            lyr_a = QgsVectorLayer("Point?crs=EPSG:4326", "GD900_PELANGGAN", "memory")
            lyr_a.dataProvider().addAttributes([QgsField("id_pelanggan", QVariant.String), QgsField("kode_trafo", QVariant.String)])
            lyr_a.updateFields()
            pts_app = [
                (117.15068, -0.49935),
                (117.15075, -0.49870),
                (117.15136, -0.49935),
                (117.15145, -0.49870),
                (117.15136, -0.50068),
                (117.15142, -0.50135),
            ]
            feats_a = []
            for idx_a, (ax, ay) in enumerate(pts_app, start=1):
                fa = QgsFeature(lyr_a.fields())
                fa.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(ax, ay)))
                fa.setAttributes([f"PEL-{idx_a:03d}", "GD900"])
                feats_a.append(fa)
            lyr_a.dataProvider().addFeatures(feats_a)

            hasil = jalankan_pipeline(PipelineConfig(
                layer_gardu=lyr_g,
                layer_jtr=lyr_j,
                layer_sltr=None,
                layer_app=lyr_a,
                layer_tiang=lyr_t,
                sltr_berantai=True,
                sltr_bercabang=True,
                proses_styling=True,
                proses_layer_group=True,
                simpan_permanen=True,
                folder_output_permanen=tmp_dir,
            ))
            self.assertTrue(hasil.sukses, hasil.pesan_error)
            self.assertIsNotNone(hasil.path_gpkg_tersimpan)
            self.assertTrue(os.path.exists(hasil.path_gpkg_tersimpan))
            self.assertEqual(hasil.ringkasan["app_tersambung_final"], 6)
            self.assertIn(
                hasil.ringkasan["ml_tuning_mode"],
                ("AUTO_KALIBRASI_KEPADATAN_SPASIAL", "ONLINE_FINE_TUNE_SLTR_EKSISTING"),
            )

            # Seluruh layer hasil wajib berprovider 'ogr' (permanen di disk, bukan memory RAM)
            for lyr_res in (
                hasil.layer_app_anomali,
                hasil.layer_tiang_hasil,
                hasil.layer_gardu_hasil,
                hasil.layer_sltr_usulan,
                hasil.layer_jtr_snapped,
            ):
                self.assertIsNotNone(lyr_res)
                self.assertEqual(lyr_res.providerType(), "ogr")

            # Verifikasi 0 garis SLTR saling bersilangan
            segs = []
            for fs in hasil.layer_sltr_usulan.getFeatures():
                pls = fs.geometry().asMultiPolyline() if fs.geometry().isMultipart() else [fs.geometry().asPolyline()]
                for pl in pls:
                    for k in range(len(pl) - 1):
                        segs.append(((pl[k].x(), pl[k].y()), (pl[k + 1].x(), pl[k + 1].y())))
            crosses = 0
            for i in range(len(segs)):
                for j in range(i + 1, len(segs)):
                    if _segmen_berpotongan(segs[i][0], segs[i][1], segs[j][0], segs[j][1]):
                        crosses += 1
            self.assertEqual(crosses, 0)

            # Simpan proyek .qgz -> tutup/bersihkan -> buka ulang, pastikan layer & data utuh!
            qgz_path = os.path.join(tmp_dir, "uji_simpan.qgz")
            self.assertTrue(prj.write(qgz_path))
            prj.clear()
            self.assertEqual(len(prj.mapLayers()), 0)
            self.assertTrue(prj.read(qgz_path))

            grup_ulang = prj.layerTreeRoot().findGroup(hasil.nama_grup_hasil)
            self.assertIsNotNone(grup_ulang)
            layers_ulang = {n.layer().name(): n.layer() for n in grup_ulang.findLayers() if n.layer() is not None}
            self.assertIn("APP Anomali", layers_ulang)
            self.assertIn("SLTR Final", layers_ulang)
            self.assertIn("JTR Final", layers_ulang)
            self.assertEqual(layers_ulang["APP Anomali"].featureCount(), 6)
            self.assertGreaterEqual(layers_ulang["SLTR Final"].featureCount(), 6)
        finally:
            prj.clear()
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
