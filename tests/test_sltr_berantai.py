"""Pengujian integrasi & validasi topologi SLTR Berantai (degree <= 2 per APP).

Dijalankan melalui:
  tools\\run_qgis.bat -m unittest tests/test_sltr_berantai.py
"""

import os
import shutil
import tempfile
import unittest
from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QVariant

from geoconnect_ai.core.config import PipelineConfig, ToleransiConfig
from geoconnect_ai.core.crs_utils import tentukan_crs_kerja
from geoconnect_ai.core.excel_importer import impor_tabel_koordinat_otomatis
from geoconnect_ai.core.graph_builder import bangun_graf, tandai_komponen_aktif
from geoconnect_ai.core.pipeline import _ambil_dan_saring_sltr, jalankan_pipeline
from geoconnect_ai.core.sltr_berantai import (
    _segmen_berpotongan,
    buat_sltr_berantai,
    deteksi_kolom_pln,
    muat_parameter_terkalibrasi,
    prediksi_probabilitas_ml,
)
from geoconnect_ai.ui.dialog import GeoConnectAIDialog
from geoconnect_ai.core.snapping import auto_snap_jtr_ke_gardu
from geoconnect_ai.core.validator import validasi_data

app = QgsApplication.instance()
if app is None:
    app = QgsApplication([], False)
    app.initQgis()


class TestSLTRBerantai(unittest.TestCase):
    """Pengujian topologi SLTR berantai pada dataset nyata SBJ0045."""

    @classmethod
    def setUpClass(cls):
        cls.sbj_dir = os.path.join(os.path.dirname(__file__), "..", "SBJ0045")
        cls.lyr_gardu = QgsVectorLayer(os.path.join(cls.sbj_dir, "SBJ0045_GARDU.gpkg"), "GARDU", "ogr")
        cls.lyr_jtr = QgsVectorLayer(os.path.join(cls.sbj_dir, "SBJ0045_JTR.gpkg"), "JTR", "ogr")
        cls.lyr_app = QgsVectorLayer(os.path.join(cls.sbj_dir, "SBJ0045_APP1.gpkg"), "APP", "ogr")
        cls.lyr_tiang = QgsVectorLayer(os.path.join(cls.sbj_dir, "SBJ0045_TIANG.gpkg"), "TIANG", "ogr")
        cls._sbj_tersedia = bool(cls.lyr_gardu.isValid() and cls.lyr_jtr.isValid() and cls.lyr_app.isValid())

        # Siapkan CRS kerja (meter) dan transformasi fitur seperti di pipeline asli
        cls.crs_kerja = tentukan_crs_kerja(cls.lyr_jtr, cls.lyr_gardu, cls.lyr_app) if cls._sbj_tersedia else QgsCoordinateReferenceSystem("EPSG:32750")

        def _salin_ke_crs(lyr, jenis):
            val = validasi_data(lyr, jenis)
            tr = QgsCoordinateTransform(lyr.crs(), cls.crs_kerja, QgsProject.instance())
            hasil = []
            for f in val.valid:
                nf = QgsFeature(f)
                g = QgsGeometry(f.geometry())
                if lyr.crs() != cls.crs_kerja:
                    g.transform(tr)
                nf.setGeometry(g)
                hasil.append(nf)
            return hasil

        cls.gardu_list = _salin_ke_crs(cls.lyr_gardu, "GARDU")
        cls.jtr_list = _salin_ke_crs(cls.lyr_jtr, "JTR")
        cls.app_list = _salin_ke_crs(cls.lyr_app, "APP")
        cls.tiang_list = _salin_ke_crs(cls.lyr_tiang, "GARDU")  # titik

        snap_res = auto_snap_jtr_ke_gardu(cls.jtr_list, cls.gardu_list, toleransi_m=10.0)
        jtr_snapped = snap_res.fitur_hasil if snap_res.fitur_hasil else cls.jtr_list
        graf = bangun_graf(jtr_snapped, cls.gardu_list, epsilon=0.05)
        _, aktif_segmen_ids = tandai_komponen_aktif(graf)
        cls.jtr_aktif = [
            f for f in jtr_snapped if f.id() in aktif_segmen_ids
        ]
        if not cls.jtr_aktif:
            cls.jtr_aktif = jtr_snapped

    def _require_sbj0045(self):
        if not self._sbj_tersedia:
            self.skipTest("Berkas dataset lokal SBJ0045/*.gpkg tidak tersedia.")

    def _verifikasi_aturan_dosen(self, hasil):
        """Memastikan setiap APP maksimal 2 garis (1 input, maks 1 output)."""
        for aid, deg in hasil.degree_app.items():
            self.assertLessEqual(deg["in"], 1, f"APP {aid} punya >1 input: {deg}")
            self.assertLessEqual(deg["out"], 1, f"APP {aid} punya >1 output: {deg}")
            self.assertLessEqual(deg["total"], 2, f"APP {aid} punya >2 garis: {deg}")

    def test_mode_spasial_murni_sbj0045(self):
        """Tanpa atribut deret sekalipun, SLTR berantai harus rapi dan degree <= 2."""
        self._require_sbj0045()
        hasil = buat_sltr_berantai(
            daftar_app=self.app_list,
            daftar_jaringan_aktif=self.jtr_aktif,
            daftar_tiang=self.tiang_list,
            maks_jarak_sumber_m=60.0,
            maks_jarak_antar_app_m=50.0,
            maks_deret_per_rantai=10,
            gunakan_atribut_deret=False,
            field_id_app="IDPELANGGAN",
            crs=self.crs_kerja,
        )
        self.assertIsNotNone(hasil.layer_hasil)
        self.assertGreater(hasil.jumlah_segmen, 0)
        self._verifikasi_aturan_dosen(hasil)
        # Jauh lebih banyak APP tersambung dibanding metode lama (yang hanya 130/189)
        self.assertGreater(hasil.jumlah_app_tersambung, 150)
        print(
            f"\n[Spasial Murni SBJ0045] Tersambung: {hasil.jumlah_app_tersambung}/189, "
            f"Tanpa Usulan: {hasil.jumlah_app_tanpa_usulan}, Rantai: {hasil.jumlah_rantai}, "
            f"Segmen: {hasil.jumlah_segmen}"
        )

    def test_mode_hybrid_atribut_dan_spasial_sbj0045(self):
        """Mode hybrid memakai atribut TIANG_TR & DERET_PELANGGAN lalu spasial untuk sisa."""
        self._require_sbj0045()
        hasil = buat_sltr_berantai(
            daftar_app=self.app_list,
            daftar_jaringan_aktif=self.jtr_aktif,
            daftar_tiang=self.tiang_list,
            maks_jarak_sumber_m=60.0,
            maks_jarak_antar_app_m=50.0,
            maks_deret_per_rantai=15,
            gunakan_atribut_deret=True,
            field_id_app="IDPELANGGAN",
            crs=self.crs_kerja,
        )
        self.assertIsNotNone(hasil.layer_hasil)
        self._verifikasi_aturan_dosen(hasil)
        self.assertGreater(hasil.jumlah_app_tersambung, 150)
        print(
            f"\n[Hybrid Atribut+Spasial SBJ0045] Tersambung: {hasil.jumlah_app_tersambung}/189, "
            f"Tanpa Usulan: {hasil.jumlah_app_tanpa_usulan}, Rantai: {hasil.jumlah_rantai}, "
            f"Segmen: {hasil.jumlah_segmen}"
        )

    def test_kasus_kosong_tidak_error(self):
        """Input kosong harus mengembalikan hasil kosong tanpa crash."""
        hasil = buat_sltr_berantai([], [], crs=self.crs_kerja)
        self.assertEqual(hasil.jumlah_segmen, 0)
        self.assertEqual(hasil.jumlah_app_tersambung, 0)

    def test_parameter_kalibrasi_valid(self):
        """Parameter kalibrasi harus bisa dimuat dan bernilai positif."""
        params = muat_parameter_terkalibrasi()
        self.assertGreater(params["maks_jarak_sumber_m"], 0)
        self.assertGreater(params["maks_jarak_antar_app_m"], 0)
        self.assertEqual(params["maks_degree_app"], 2)

    def test_default_kalibrasi_gdb_sbj0045(self):
        """Uji coba memakai parameter hasil kalibrasi MyProject1.gdb tanpa override."""
        self._require_sbj0045()
        hasil = buat_sltr_berantai(
            daftar_app=self.app_list,
            daftar_jaringan_aktif=self.jtr_aktif,
            daftar_tiang=self.tiang_list,
            field_id_app="IDPELANGGAN",
            crs=self.crs_kerja,
        )
        self.assertIsNotNone(hasil.layer_hasil)
        self._verifikasi_aturan_dosen(hasil)
        self.assertGreater(hasil.jumlah_app_tersambung, 150)
        print(
            f"\n[Kalibrasi GDB Default SBJ0045] Tersambung: {hasil.jumlah_app_tersambung}/189, "
            f"Tanpa Usulan: {hasil.jumlah_app_tanpa_usulan}, Rantai: {hasil.jumlah_rantai}, "
            f"Segmen: {hasil.jumlah_segmen}"
        )

    def test_pipeline_end_to_end_sltr_berantai_sbj0045(self):
        """Uji pipeline penuh dengan opsi sltr_berantai=True dan tanpa layer_sltr."""
        self._require_sbj0045()
        cfg = PipelineConfig(
            layer_gardu=self.lyr_gardu,
            layer_jtr=self.lyr_jtr,
            layer_sltr=None,
            layer_app=self.lyr_app,
            layer_tiang=self.lyr_tiang,
            field_id_app="IDPELANGGAN",
            toleransi=ToleransiConfig(
                jtr_gardu_m=10.0,
                dangling_m=8.0,
                app_cover_m=0.5,
                app_usulan_maks_m=50.1,
            ),
            sltr_berantai=True,
        )
        hasil = jalankan_pipeline(cfg)
        self.assertTrue(hasil.sukses, f"Pipeline gagal: {hasil.pesan_error}")
        self.assertIsNotNone(hasil.layer_sltr_usulan)
        self.assertGreater(hasil.layer_sltr_usulan.featureCount(), 150)
        # Verifikasi bahwa setiap fitur di layer hasil berstatus USULAN dan punya panjang > 0
        for f in hasil.layer_sltr_usulan.getFeatures():
            self.assertEqual(f["STATUS"], "USULAN")
            self.assertGreater(f.geometry().length(), 0.0)
        print(
            f"\n[Pipeline End-to-End SLTR Berantai] Fitur SLTR Usulan: "
            f"{hasil.layer_sltr_usulan.featureCount()}, Waktu: {hasil.waktu_eksekusi_detik:.2f}s"
        )

    def test_ui_checkbox_sltr_berantai(self):
        """Pastikan checkbox SLTR Berantai di dialog UI aktif, tersimpan, dan bebas bug."""
        dlg = GeoConnectAIDialog()
        self.assertTrue(hasattr(dlg, "chk_sltr_berantai"))
        dlg.chk_sltr_berantai.setChecked(False)
        dlg._simpan_pengaturan()
        dlg.chk_sltr_berantai.setChecked(True)
        dlg._muat_pengaturan()
        self.assertFalse(dlg.chk_sltr_berantai.isChecked())
        # Kembalikan ke True sesuai default baru agar checkbox tetap aktif di QGIS user
        dlg.chk_sltr_berantai.setChecked(True)
        dlg._simpan_pengaturan()
        dlg.close()

    def test_validasi_ground_truth_dan_cakupan_penuh_sbj0045(self):
        """Tuning multi-pass P95->P99 harus menjangkau >= 185/189 APP di SBJ0045 dengan degree <= 2."""
        self._require_sbj0045()
        hasil = buat_sltr_berantai(
            daftar_app=self.app_list,
            daftar_jaringan_aktif=self.jtr_aktif,
            daftar_tiang=self.tiang_list,
            gunakan_atribut_deret=True,
            field_id_app="IDPELANGGAN",
            crs=self.crs_kerja,
            adaptive_rescue=True,
        )
        self._verifikasi_aturan_dosen(hasil)
        self.assertGreaterEqual(hasil.jumlah_app_tersambung, 185)
        print(
            f"\n[Validasi Ground Truth & Tuning SBJ0045] Tersambung: {hasil.jumlah_app_tersambung}/189, "
            f"Tanpa Usulan: {hasil.jumlah_app_tanpa_usulan}, Rantai: {hasil.jumlah_rantai}"
        )

    def test_skema_kolom_berbeda_otomatis_terdeteksi(self):
        """Plugin harus otomatis mengenali nama kolom berbeda dari data ULP/PLN lain."""
        pemetaan = deteksi_kolom_pln(["NO_PEL", "KODE_TIANG", "URUT_SR", "LINE_JURUSAN", "NAMA_GARDU"])
        self.assertEqual(pemetaan["id_app"], "NO_PEL")
        self.assertEqual(pemetaan["tiang_tr"], "KODE_TIANG")
        self.assertEqual(pemetaan["deret"], "URUT_SR")
        self.assertEqual(pemetaan["jurusan"], "LINE_JURUSAN")
        self.assertEqual(pemetaan["gardu"], "NAMA_GARDU")

        # Bangun fitur JTR, Tiang, dan APP dengan skema kolom kustom
        f_jtr = QgsFeature()
        f_jtr.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(0.0, 0.0), QgsPointXY(100.0, 0.0)]))

        fields_t = QgsFields()
        fields_t.append(QgsField("NO_TIANG", QVariant.String))
        f_tiang = QgsFeature(fields_t, 1)
        f_tiang.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(10.0, 0.0)))
        f_tiang.setAttributes(["T-099"])

        fields_a = QgsFields()
        fields_a.append(QgsField("NO_PEL", QVariant.String))
        fields_a.append(QgsField("KODE_TIANG", QVariant.String))
        fields_a.append(QgsField("URUT_SR", QVariant.Int))
        fields_a.append(QgsField("LINE_JURUSAN", QVariant.String))

        # Sengaja gunakan urutan deret bolong (1, 3, 5)
        app_kustom = []
        for idx_a, (no_pel, y, urut) in enumerate([("P1", 15.0, 1), ("P2", 30.0, 3), ("P3", 45.0, 5)], start=1):
            fa = QgsFeature(fields_a, idx_a)
            fa.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(10.0, y)))
            fa.setAttributes([no_pel, "T-099", urut, "J-A"])
            app_kustom.append(fa)

        hasil = buat_sltr_berantai(
            daftar_app=app_kustom,
            daftar_jaringan_aktif=[f_jtr],
            daftar_tiang=[f_tiang],
            crs=self.crs_kerja,
        )
        self._verifikasi_aturan_dosen(hasil)
        self.assertEqual(hasil.jumlah_app_tersambung, 3)
        self.assertEqual(hasil.jumlah_segmen, 3)
        # Pastikan memakai metode ATRIBUT_DERET (bukan gagal deteksi)
        self.assertTrue(all(d["metode"] == "ATRIBUT_DERET" for d in hasil.detail_segmen))
        self.assertEqual([d["id_target"] for d in hasil.detail_segmen], ["P1", "P2", "P3"])

    def test_model_ml_link_prediction_valid(self):
        """Pastikan bobot ML terkalibrasi, akurat >= 85%, dan skor ML terisi di layer hasil."""
        self._require_sbj0045()
        params = muat_parameter_terkalibrasi()
        model_ml = params.get("model_ml", {})
        ev = model_ml.get("evaluasi", {})
        self.assertGreaterEqual(ev.get("jumlah_sampel_total", 0), 1000)
        self.assertGreaterEqual(ev.get("accuracy", 0.0), 0.85)
        self.assertGreaterEqual(ev.get("f1_score", 0.0), 0.85)

        prob_bagus = prediksi_probabilitas_ml(12.0, 35.0, 1.0, 1.0, model_ml)
        prob_buruk = prediksi_probabilitas_ml(120.0, 15.0, -1.0, 0.0, model_ml)
        self.assertGreater(prob_bagus, 0.7)
        self.assertLess(prob_buruk, 0.3)

        hasil = buat_sltr_berantai(
            daftar_app=self.app_list,
            daftar_jaringan_aktif=self.jtr_aktif,
            daftar_tiang=self.tiang_list,
            field_id_app="IDPELANGGAN",
            crs=self.crs_kerja,
        )
        self.assertGreater(hasil.rata_skor_ml, 0.5)
        self.assertGreaterEqual(hasil.akurasi_model_ml, 0.85)
        for f in hasil.layer_hasil.getFeatures():
            skor = f["SKOR_ML"]
            self.assertIsNotNone(skor)
            self.assertGreater(skor, 0.0)
            self.assertLessEqual(skor, 1.0)
        print(
            f"\n[ML Link-Prediction] Akurasi Model: {hasil.akurasi_model_ml:.2%}, "
            f"F1: {ev.get('f1_score', 0.0):.2%}, Rata Skor Layer: {hasil.rata_skor_ml:.4f}"
        )

    def test_pipeline_sltr_berantai_dengan_layer_sltr_terisi(self):
        """Regresi screenshot user: walau Layer SLTR ikut terpilih, SLTR Berantai tetap ter-generate (189 fitur)."""
        self._require_sbj0045()
        lyr_sltr = QgsVectorLayer(
            os.path.join(self.sbj_dir, "SBJ0045_SLTR.gpkg"), "SBJ0045_SLTR", "ogr"
        )
        cfg = PipelineConfig(
            layer_gardu=self.lyr_gardu,
            layer_jtr=self.lyr_jtr,
            layer_sltr=lyr_sltr,
            layer_app=self.lyr_app,
            layer_tiang=self.lyr_tiang,
            field_id_app="IDPELANGGAN",
            toleransi=ToleransiConfig(
                jtr_gardu_m=10.0,
                dangling_m=8.0,
                app_cover_m=0.5,
                app_usulan_maks_m=50.1,
            ),
            sltr_berantai=True,
        )
        hasil = jalankan_pipeline(cfg)
        self.assertTrue(hasil.sukses, f"Pipeline gagal: {hasil.pesan_error}")
        self.assertIsNotNone(hasil.layer_sltr_usulan)
        self.assertEqual(hasil.layer_sltr_usulan.featureCount(), 189)
        print(
            f"\n[Regresi Layer SLTR Terisi] Fitur SLTR Berantai Usulan: "
            f"{hasil.layer_sltr_usulan.featureCount()}"
        )

    def test_app_merah_menyambung_ke_app_hijau_terdekat_bukan_tiang_jauh(self):
        """APP Merah harus menyambung ke APP Hijau berderajat-1 terdekat, bukan lompat ke Tiang jauh."""
        fields_j = QgsFields()
        fields_j.append(QgsField("ID", QVariant.String))
        f_jtr = QgsFeature(fields_j, 1)
        f_jtr.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(-50.0, 0.0), QgsPointXY(50.0, 0.0)]))
        f_jtr.setAttributes(["JTR-1"])

        fields_t = QgsFields()
        fields_t.append(QgsField("ID", QVariant.String))
        f_tiang = QgsFeature(fields_t, 1)
        f_tiang.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(0.0, 0.0)))
        f_tiang.setAttributes(["TIANG-0"])

        fields_a = QgsFields()
        fields_a.append(QgsField("ID_APP", QVariant.String))

        f_hijau = QgsFeature(fields_a, 1)
        f_hijau.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(0.0, 20.0)))
        f_hijau.setAttributes(["APP-HIJAU"])

        f_merah_dekat = QgsFeature(fields_a, 2)
        f_merah_dekat.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(0.0, 8.0)))
        f_merah_dekat.setAttributes(["APP-MERAH-DEKAT"])

        f_merah_dekat_jtr = QgsFeature(fields_a, 4)
        f_merah_dekat_jtr.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(25.0, 5.0)))
        f_merah_dekat_jtr.setAttributes(["APP-MERAH-JTR"])

        f_merah_jauh = QgsFeature(fields_a, 3)
        f_merah_jauh.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(0.0, 30.0)))
        f_merah_jauh.setAttributes(["APP-MERAH-JAUH"])

        fields_s = QgsFields()
        fields_s.append(QgsField("ID_SLTR", QVariant.String))
        f_sltr_asli = QgsFeature(fields_s, 1)
        f_sltr_asli.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(0.0, 0.0), QgsPointXY(0.0, 20.0)]))
        f_sltr_asli.setAttributes(["SLTR-ASLI-1"])

        hasil = buat_sltr_berantai(
            daftar_app=[f_merah_dekat, f_merah_dekat_jtr, f_merah_jauh],
            daftar_jaringan_aktif=[f_jtr],
            daftar_tiang=[f_tiang],
            field_id_app="ID_APP",
            field_id_tiang="ID",
            crs=self.crs_kerja,
            daftar_app_eksisting=[f_hijau],
            daftar_sltr_asli=[f_sltr_asli],
        )

        self._verifikasi_aturan_dosen(hasil)
        self.assertEqual(hasil.jumlah_app_tersambung, 3)
        seg_by_target = {d["id_target"]: d for d in hasil.detail_segmen}
        self.assertEqual(seg_by_target["APP-MERAH-DEKAT"]["id_sumber"], "TIANG-0")
        self.assertAlmostEqual(seg_by_target["APP-MERAH-DEKAT"]["jarak_m"], 8.0, places=2)
        self.assertEqual(seg_by_target["APP-MERAH-JTR"]["id_sumber"], "JTR-1")
        self.assertAlmostEqual(seg_by_target["APP-MERAH-JTR"]["jarak_m"], 5.0, places=2)
        self.assertEqual(seg_by_target["APP-MERAH-JAUH"]["id_sumber"], "APP-HIJAU")
        self.assertAlmostEqual(seg_by_target["APP-MERAH-JAUH"]["jarak_m"], 10.0, places=2)
        # Layer hasil juga berisi 1 garis ASLI + 3 garis USULAN = 4 fitur
        self.assertEqual(hasil.layer_hasil.featureCount(), 4)

    def test_tidak_melompati_app_dekat(self):
        """Walau atribut deret terbalik, algoritma tidak boleh melompati APP dekat ke APP jauh."""
        fields_j = QgsFields()
        fields_j.append(QgsField("ID", QVariant.String))
        f_jtr = QgsFeature(fields_j, 1)
        f_jtr.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(-20.0, 0.0), QgsPointXY(20.0, 0.0)]))
        f_jtr.setAttributes(["JTR-1"])

        fields_t = QgsFields()
        fields_t.append(QgsField("ID", QVariant.String))
        f_tiang = QgsFeature(fields_t, 1)
        f_tiang.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(0.0, 0.0)))
        f_tiang.setAttributes(["TIANG-0"])

        fields_a = QgsFields()
        fields_a.append(QgsField("ID_APP", QVariant.String))
        fields_a.append(QgsField("TIANG_TR", QVariant.String))
        fields_a.append(QgsField("DERET_PELANGGAN", QVariant.Int))

        # APP-A lebih dekat (12m) tapi deret=2; APP-B jauh (28m) tapi deret=1
        fa = QgsFeature(fields_a, 1)
        fa.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(0.0, 12.0)))
        fa.setAttributes(["APP-A", "T0", 2])

        fb = QgsFeature(fields_a, 2)
        fb.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(0.0, 28.0)))
        fb.setAttributes(["APP-B", "T0", 1])

        hasil = buat_sltr_berantai(
            daftar_app=[fa, fb],
            daftar_jaringan_aktif=[f_jtr],
            daftar_tiang=[f_tiang],
            field_id_app="ID_APP",
            field_id_tiang="ID",
            crs=self.crs_kerja,
        )
        self._verifikasi_aturan_dosen(hasil)
        self.assertEqual(hasil.jumlah_app_tersambung, 2)
        seg_by_target = {d["id_target"]: d for d in hasil.detail_segmen}
        self.assertEqual(seg_by_target["APP-A"]["id_sumber"], "TIANG-0")
        self.assertAlmostEqual(seg_by_target["APP-A"]["jarak_m"], 12.0, places=2)
        self.assertEqual(seg_by_target["APP-B"]["id_sumber"], "APP-A")
        self.assertAlmostEqual(seg_by_target["APP-B"]["jarak_m"], 16.0, places=2)

    def test_klaster_puskesmas_tidak_menyilang_atau_bolak_balik(self):
        """Klaster rapat (Warung M. Al Ba / Puskesmas) harus menyambung pendek tanpa menyilang 60m."""
        fields_j = QgsFields()
        fields_j.append(QgsField("ID", QVariant.String))
        f_jtr = QgsFeature(fields_j, 1)
        f_jtr.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(-40.0, -15.0), QgsPointXY(40.0, -15.0)]))
        f_jtr.setAttributes(["JTR-PUSK"])

        fields_t = QgsFields()
        fields_t.append(QgsField("ID", QVariant.String))
        f_tiang = QgsFeature(fields_t, 1)
        f_tiang.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(1.0, -15.0)))
        f_tiang.setAttributes(["TIANG-PUSK"])

        fields_s = QgsFields()
        fields_s.append(QgsField("ID_SLTR", QVariant.String))
        f_sltr_asli = QgsFeature(fields_s, 1)
        f_sltr_asli.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(1.0, -15.0), QgsPointXY(0.0, 0.0)]))
        f_sltr_asli.setAttributes(["SLTR-PUSK-0"])

        fields_a = QgsFields()
        fields_a.append(QgsField("ID_APP", QVariant.String))
        f_hijau = QgsFeature(fields_a, 1)
        f_hijau.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(0.0, 0.0)))
        f_hijau.setAttributes(["G0"])

        variasi_geometri = [
            ("R_bottom_right_terdekat", [
                ("R_left", -4.0, 9.0),
                ("R_bottom_right", 6.0, 2.0),
                ("R_mid_right", 10.0, 20.0),
                ("R_cluster_right", 10.0, 38.0),
                ("R_cluster_mid", 8.0, 38.0),
                ("R_cluster_left", 6.0, 38.0),
                ("R_top", 8.0, 62.0),
            ]),
            ("R_left_lebih_dekat_perlu_sisip", [
                ("R_left", -3.0, 7.0),
                ("R_bottom_right", 8.0, 3.0),
                ("R_mid_right", 10.0, 20.0),
                ("R_cluster_right", 10.0, 38.0),
                ("R_cluster_mid", 8.0, 38.0),
                ("R_cluster_left", 6.0, 38.0),
                ("R_top", 8.0, 62.0),
            ]),
        ]

        for nama_var, pts in variasi_geometri:
            fitur_merah = []
            for idx_p, (aid, px, py) in enumerate(pts, start=1):
                fa = QgsFeature(fields_a, idx_p)
                fa.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(px, py)))
                fa.setAttributes([aid])
                fitur_merah.append(fa)

            hasil = buat_sltr_berantai(
                daftar_app=fitur_merah,
                daftar_jaringan_aktif=[f_jtr],
                daftar_tiang=[f_tiang],
                field_id_app="ID_APP",
                field_id_tiang="ID",
                crs=self.crs_kerja,
                daftar_app_eksisting=[f_hijau],
                daftar_sltr_asli=[f_sltr_asli],
            )
            self._verifikasi_aturan_dosen(hasil)
            self.assertEqual(hasil.jumlah_app_tersambung, 7, f"{nama_var}: gagal menyambung seluruh 7 APP")
            for seg in hasil.detail_segmen:
                self.assertLessEqual(
                    seg["jarak_m"],
                    26.0,
                    f"{nama_var}: terdeteksi lonjakan jauh {seg}",
                )

            seg_pts = []
            for f_seg in hasil.fitur_hasil:
                pl = f_seg.geometry().asPolyline()
                if len(pl) >= 2:
                    seg_pts.append(((pl[0].x(), pl[0].y()), (pl[-1].x(), pl[-1].y())))
            for i in range(len(seg_pts)):
                for j in range(i + 1, len(seg_pts)):
                    self.assertFalse(
                        _segmen_berpotongan(seg_pts[i][0], seg_pts[i][1], seg_pts[j][0], seg_pts[j][1]),
                        f"{nama_var}: segmen {seg_pts[i]} bersilangan dengan {seg_pts[j]}",
                    )

    def test_ui_urutan_dropdown_dan_filter_kode_otomatis(self):
        """Urutan dropdown harus Gardu, APP, Tiang, JTR, SLTR serta filter kode auto-select bekerja."""
        proj = QgsProject.instance()
        root = proj.layerTreeRoot()
        layer_dibuat = []
        grup_dibuat = []
        try:
            def _buat_layer_mem(nama, tipe, grup=None):
                lyr = QgsVectorLayer(f"{tipe}?crs=EPSG:32750", nama, "memory")
                proj.addMapLayer(lyr, grup is None)
                if grup is not None:
                    grup.addLayer(lyr)
                layer_dibuat.append(lyr)
                return lyr

            grup_45 = root.addGroup("SBJ0045")
            grup_56 = root.addGroup("SBJ0056")
            grup_999 = root.addGroup("SBJ0999")
            grup_dibuat.extend([grup_45, grup_56, grup_999])

            for kode, grp in [("SBJ0045", grup_45), ("SBJ0056", grup_56)]:
                _buat_layer_mem(f"{kode}_GARDU", "Point", grp)
                _buat_layer_mem(f"{kode}_APP", "Point", grp)
                _buat_layer_mem(f"{kode}_TIANG", "Point", grp)
                _buat_layer_mem(f"{kode}_JTR", "LineString", grp)
                _buat_layer_mem(f"{kode}_SLTR", "LineString", grp)

            # Layer nama polos di dalam grup bernama SBJ0999
            g999_gardu = _buat_layer_mem("GARDU_TRAFO", "Point", grup_999)
            g999_app = _buat_layer_mem("APP_PELANGGAN", "Point", grup_999)
            g999_tiang = _buat_layer_mem("TIANG_TR", "Point", grup_999)
            g999_jtr = _buat_layer_mem("JTR", "LineString", grup_999)
            g999_sltr = _buat_layer_mem("SLTR", "LineString", grup_999)

            dlg = GeoConnectAIDialog()
            self.assertTrue(hasattr(dlg, "txt_filter_kode"))

            # Verifikasi urutan vertikal di groupbox: filter -> Gardu -> APP -> Tiang -> JTR -> SLTR
            urutan_widget = [
                dlg.gb_layer_layout.itemAt(i).widget()
                for i in range(dlg.gb_layer_layout.count())
                if dlg.gb_layer_layout.itemAt(i).widget() is not None
            ]
            posisi = {w: idx for idx, w in enumerate(urutan_widget)}
            self.assertLess(posisi[dlg.txt_filter_kode], posisi[dlg.cbo_gardu])
            self.assertLess(posisi[dlg.cbo_gardu], posisi[dlg.cbo_app])
            self.assertLess(posisi[dlg.cbo_app], posisi[dlg.cbo_tiang])
            self.assertLess(posisi[dlg.cbo_tiang], posisi[dlg.cbo_jtr])
            self.assertLess(posisi[dlg.cbo_jtr], posisi[dlg.cbo_sltr])

            # Ketik SBJ0056 -> kelima dropdown memilih layer SBJ0056_*
            dlg.txt_filter_kode.setText("SBJ0056")
            self.assertEqual(dlg.cbo_gardu.currentLayer().name(), "SBJ0056_GARDU")
            self.assertEqual(dlg.cbo_app.currentLayer().name(), "SBJ0056_APP")
            self.assertEqual(dlg.cbo_tiang.currentLayer().name(), "SBJ0056_TIANG")
            self.assertEqual(dlg.cbo_jtr.currentLayer().name(), "SBJ0056_JTR")
            self.assertEqual(dlg.cbo_sltr.currentLayer().name(), "SBJ0056_SLTR")

            # Ketik SBJ0999 -> kelima dropdown memilih layer dari grup SBJ0999
            dlg.txt_filter_kode.setText("SBJ0999")
            self.assertEqual(dlg.cbo_gardu.currentLayer().id(), g999_gardu.id())
            self.assertEqual(dlg.cbo_app.currentLayer().id(), g999_app.id())
            self.assertEqual(dlg.cbo_tiang.currentLayer().id(), g999_tiang.id())
            self.assertEqual(dlg.cbo_jtr.currentLayer().id(), g999_jtr.id())
            self.assertEqual(dlg.cbo_sltr.currentLayer().id(), g999_sltr.id())
            dlg.close()
        finally:
            for lyr in layer_dibuat:
                proj.removeMapLayer(lyr.id())
            for grp in grup_dibuat:
                parent = grp.parent()
                if parent is not None:
                    parent.removeChildNode(grp)

    def test_sltr_multilinestring_disalin_sebagai_linestring_asli(self):
        """Fitur SLTR & JTR MultiLineString (FileGDB/QLR) harus berjalan mulus dan disalin sebagai LineString ASLI."""
        lyr_g = QgsVectorLayer("Point?crs=EPSG:32750", "M_GARDU", "memory")
        fg = QgsFeature(lyr_g.fields())
        fg.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(520000.0, 9880000.0)))
        lyr_g.dataProvider().addFeatures([fg])

        lyr_t = QgsVectorLayer("Point?crs=EPSG:32750", "M_TIANG", "memory")
        ft = QgsFeature(lyr_t.fields())
        ft.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(520020.0, 9880000.0)))
        lyr_t.dataProvider().addFeatures([ft])

        lyr_j = QgsVectorLayer("MultiLineString?crs=EPSG:32750", "M_JTR", "memory")
        fj = QgsFeature(lyr_j.fields())
        fj.setGeometry(QgsGeometry.fromMultiPolylineXY([[
            QgsPointXY(520000.0, 9880000.0),
            QgsPointXY(520030.0, 9880000.0),
        ]]))
        lyr_j.dataProvider().addFeatures([fj])

        lyr_s = QgsVectorLayer("MultiLineString?crs=EPSG:32750", "M_SLTR", "memory")
        fs = QgsFeature(lyr_s.fields())
        fs.setGeometry(QgsGeometry.fromMultiPolylineXY([[
            QgsPointXY(520020.0, 9880000.0),
            QgsPointXY(520020.0, 9880015.0),
        ]]))
        lyr_s.dataProvider().addFeatures([fs])

        lyr_a = QgsVectorLayer("Point?crs=EPSG:32750", "M_APP", "memory")
        fa1 = QgsFeature(lyr_a.fields())
        fa1.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(520020.0, 9880015.0)))
        fa2 = QgsFeature(lyr_a.fields())
        fa2.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(520025.0, 9880028.0)))
        lyr_a.dataProvider().addFeatures([fa1, fa2])

        cfg = PipelineConfig(
            layer_gardu=lyr_g,
            layer_jtr=lyr_j,
            layer_sltr=lyr_s,
            layer_app=lyr_a,
            layer_tiang=lyr_t,
            sltr_berantai=True,
            proses_layer_group=False,
        )
        hasil = jalankan_pipeline(cfg)
        self.assertTrue(hasil.sukses, f"Pipeline MultiLineString gagal: {hasil.pesan_error}")
        self.assertIsNotNone(hasil.layer_sltr_usulan)

        fitur_out = list(hasil.layer_sltr_usulan.getFeatures())
        statuses = [f["STATUS"] for f in fitur_out]
        self.assertEqual(statuses.count("ASLI"), 1)
        self.assertEqual(statuses.count("USULAN"), 1)
        for f in fitur_out:
            self.assertEqual(QgsWkbTypes.flatType(f.geometry().wkbType()), QgsWkbTypes.LineString)

    def test_fallback_sltr_dari_layer_master_project(self):
        """Saat grup SBJ0056 hanya punya 4 layer tanpa SLTR, UI & pipeline otomatis memakai SLTR_P dari MASTER."""
        proj = QgsProject.instance()
        root = proj.layerTreeRoot()
        layer_dibuat = []
        grup_dibuat = []
        try:
            grup_master = root.addGroup("MASTER")
            grup_sbj56 = root.addGroup("SBJ0056")
            grup_dibuat.extend([grup_master, grup_sbj56])

            def _tambah_mem(nama, wkb, coords, grup):
                lyr = QgsVectorLayer(f"{wkb}?crs=EPSG:32750", nama, "memory")
                feats = []
                for c in coords:
                    f = QgsFeature(lyr.fields())
                    if wkb == "Point":
                        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(*c)))
                    else:
                        f.setGeometry(QgsGeometry.fromMultiPolylineXY([c]))
                    feats.append(f)
                lyr.dataProvider().addFeatures(feats)
                proj.addMapLayer(lyr, False)
                grup.addLayer(lyr)
                layer_dibuat.append(lyr)
                return lyr

            # Layer MASTER berisi SLTR gabungan (1 segmen di area SBJ0056, 1 segmen jauh 20 km)
            lyr_sltr_master = _tambah_mem(
                "SLTR_P",
                "MultiLineString",
                [
                    [QgsPointXY(520020.0, 9880000.0), QgsPointXY(520020.0, 9880014.0)],
                    [QgsPointXY(540000.0, 9900000.0), QgsPointXY(540000.0, 9900014.0)],
                ],
                grup_master,
            )
            lyr_g = _tambah_mem("SBJ0056_GARDU", "Point", [(520000.0, 9880000.0)], grup_sbj56)
            lyr_t = _tambah_mem("SBJ0056_TIANG", "Point", [(520020.0, 9880000.0)], grup_sbj56)
            lyr_j = _tambah_mem(
                "SBJ0056_JTR",
                "MultiLineString",
                [[QgsPointXY(520000.0, 9880000.0), QgsPointXY(520030.0, 9880000.0)]],
                grup_sbj56,
            )
            lyr_a = _tambah_mem(
                "SBJ0056_APP",
                "Point",
                [(520020.0, 9880014.0), (520024.0, 9880028.0)],
                grup_sbj56,
            )

            dlg = GeoConnectAIDialog()
            dlg.txt_filter_kode.setText("SBJ0056")
            self.assertIsNotNone(dlg.cbo_sltr.currentLayer())
            self.assertEqual(dlg.cbo_sltr.currentLayer().id(), lyr_sltr_master.id())
            dlg.close()

            # Jalankan pipeline bahkan saat layer_sltr=None (uji fallback project di pipeline)
            cfg = PipelineConfig(
                layer_gardu=lyr_g,
                layer_jtr=lyr_j,
                layer_sltr=None,
                layer_app=lyr_a,
                layer_tiang=lyr_t,
                sltr_berantai=True,
                proses_layer_group=False,
            )
            hasil = jalankan_pipeline(cfg)
            self.assertTrue(hasil.sukses, f"Pipeline fallback gagal: {hasil.pesan_error}")
            statuses = [f["STATUS"] for f in hasil.layer_sltr_usulan.getFeatures()]
            # Hanya 1 segmen area SBJ0056 yang disalin sebagai ASLI (segmen jauh 20km tidak ikut), + 1 USULAN
            self.assertEqual(statuses.count("ASLI"), 1)
            self.assertEqual(statuses.count("USULAN"), 1)
        finally:
            for lyr in layer_dibuat:
                proj.removeMapLayer(lyr.id())
            for grp in grup_dibuat:
                parent = grp.parent()
                if parent is not None:
                    parent.removeChildNode(grp)

    def test_validasi_app_terisolasi_dan_stub_sltr_sbj0056(self):
        """Titik APP dengan stub SLTR (<0.8m) atau app_cover_m besar tidak boleh jadi titik hijau tanpa garis."""
        # Simulasi koordinat sekitar Tiang B002 SBJ0056 (EPSG:32750 sintetis identik jarak)
        # JTR pada y=0, Tiang B002 di (0, 0), APP 232110001120 di (-0.7, -14.3), APP 232110001226 di (-4.6, -19.31)
        # Jarak 232110001120 -> 232110001226 ~ 6.35 m
        lyr_g = QgsVectorLayer("Point?crs=EPSG:32750", "B56_GARDU", "memory")
        fg = QgsFeature(lyr_g.fields())
        fg.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(520000.0, 9880000.0)))
        lyr_g.dataProvider().addFeatures([fg])

        lyr_t = QgsVectorLayer("Point?crs=EPSG:32750", "B56_TIANG", "memory")
        pr_t = lyr_t.dataProvider()
        pr_t.addAttributes([QgsField("KODE_TIANG_TR", QVariant.String)])
        lyr_t.updateFields()
        ft = QgsFeature(lyr_t.fields())
        ft.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(520020.0, 9880000.0)))
        ft.setAttributes(["B002"])
        pr_t.addFeatures([ft])

        lyr_j = QgsVectorLayer("MultiLineString?crs=EPSG:32750", "B56_JTR", "memory")
        fj = QgsFeature(lyr_j.fields())
        fj.setGeometry(QgsGeometry.fromMultiPolylineXY([[
            QgsPointXY(520000.0, 9880000.0),
            QgsPointXY(520040.0, 9880000.0),
        ]]))
        lyr_j.dataProvider().addFeatures([fj])

        pt_1120 = QgsPointXY(520019.3, 9879985.7)
        pt_1226 = QgsPointXY(520015.4, 9879980.69)

        # SLTR memiliki 1 garis valid (B002 -> 232110001120) dan 1 stub degenerat (<0.8m) menempel di 232110001226
        lyr_s = QgsVectorLayer("MultiLineString?crs=EPSG:32750", "B56_SLTR", "memory")
        fs_valid = QgsFeature(lyr_s.fields())
        fs_valid.setGeometry(QgsGeometry.fromMultiPolylineXY([[
            QgsPointXY(520020.0, 9880000.0),
            pt_1120,
        ]]))
        fs_stub = QgsFeature(lyr_s.fields())
        fs_stub.setGeometry(QgsGeometry.fromMultiPolylineXY([[
            pt_1226,
            QgsPointXY(pt_1226.x() + 0.3, pt_1226.y()),
        ]]))
        lyr_s.dataProvider().addFeatures([fs_valid, fs_stub])

        lyr_a = QgsVectorLayer("Point?crs=EPSG:32750", "B56_APP", "memory")
        pr_a = lyr_a.dataProvider()
        pr_a.addAttributes([
            QgsField("IDPELANGGAN", QVariant.String),
            QgsField("TIANG_TR", QVariant.String),
            QgsField("DERET_PELANGGAN", QVariant.Int),
        ])
        lyr_a.updateFields()
        fa1 = QgsFeature(lyr_a.fields())
        fa1.setGeometry(QgsGeometry.fromPointXY(pt_1120))
        fa1.setAttributes(["232110001120", "B002", 1])
        fa2 = QgsFeature(lyr_a.fields())
        fa2.setGeometry(QgsGeometry.fromPointXY(pt_1226))
        fa2.setAttributes(["232110001226", "B002", 2])
        pr_a.addFeatures([fa1, fa2])

        # Uji 1: Pipeline dengan stub SLTR dan app_cover_m=7.0 (> 6.35 m jarak ke 232110001120)
        cfg = PipelineConfig(
            layer_gardu=lyr_g,
            layer_jtr=lyr_j,
            layer_sltr=lyr_s,
            layer_app=lyr_a,
            layer_tiang=lyr_t,
            field_id_app="IDPELANGGAN",
            toleransi=ToleransiConfig(app_cover_m=7.0, app_usulan_maks_m=50.0),
            sltr_berantai=True,
            proses_layer_group=False,
        )
        hasil = jalankan_pipeline(cfg)
        self.assertTrue(hasil.sukses, f"Pipeline gagal: {hasil.pesan_error}")
        status_app = {f["ID_APP"]: f["STATUS"] for f in hasil.layer_app_anomali.getFeatures()}
        self.assertEqual(hasil.ringkasan["app_tidak_ada"], 1)
        self.assertEqual(hasil.ringkasan["app_tersambung_final"], 2)
        self.assertEqual(status_app["232110001120"], "ADA")
        self.assertEqual(status_app["232110001226"], "ADA")

        fitur_sltr = list(hasil.layer_sltr_usulan.getFeatures())
        asli_list = [f for f in fitur_sltr if f["STATUS"] == "ASLI"]
        usulan_list = [f for f in fitur_sltr if f["STATUS"] == "USULAN"]
        self.assertEqual(len(asli_list), 1)
        self.assertEqual(len(usulan_list), 1)
        self.assertEqual(usulan_list[0]["ID_SUMBER"], "232110001120")
        self.assertEqual(usulan_list[0]["ID_TARGET"], "232110001226")
        self.assertAlmostEqual(usulan_list[0]["JARAK_M"], 6.348, delta=0.05)

        # Uji 2: Orphan Rescue langsung di buat_sltr_berantai bila APP yatim masuk daftar_app_eksisting
        fj_copy = next(lyr_j.getFeatures())
        ft_copy = next(lyr_t.getFeatures())
        fs_valid_copy = list(lyr_s.getFeatures())[0]
        apps_copy = list(lyr_a.getFeatures())
        res_orphan = buat_sltr_berantai(
            daftar_app=[],
            daftar_jaringan_aktif=[fj_copy],
            daftar_tiang=[ft_copy],
            field_id_app="IDPELANGGAN",
            crs=lyr_a.crs(),
            daftar_app_eksisting=apps_copy,
            daftar_sltr_asli=[fs_valid_copy],
        )
        self.assertEqual(res_orphan.jumlah_app_tersambung, 1)
        self.assertEqual(res_orphan.jumlah_app_tanpa_usulan, 0)
        self.assertEqual(res_orphan.jumlah_segmen, 1)
        self.assertEqual(res_orphan.detail_segmen[0]["id_sumber"], "232110001120")
        self.assertEqual(res_orphan.detail_segmen[0]["id_target"], "232110001226")

    def test_pertahankan_sltr_asli_dan_atribut_pln_rds0323(self):
        """Saat seluruh APP sudah punya SLTR eksisting, SLTR ASLI & seluruh atribut PLN tidak boleh dihapus/ditimpa."""
        lyr_g = QgsVectorLayer("Point?crs=EPSG:3857", "R_GARDU", "memory")
        pr_g = lyr_g.dataProvider()
        pr_g.addAttributes([QgsField("KODE_GARDU", QVariant.String)])
        lyr_g.updateFields()
        fg = QgsFeature(lyr_g.fields())
        fg.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(12934093.89, -209312.05)))
        fg.setAttributes(["RDS0323"])
        pr_g.addFeatures([fg])

        lyr_j = QgsVectorLayer("MultiLineString?crs=EPSG:3857", "R_JTR", "memory")
        pr_j = lyr_j.dataProvider()
        pr_j.addAttributes([QgsField("description", QVariant.String), QgsField("location_gardu", QVariant.String)])
        lyr_j.updateFields()
        fj = QgsFeature(lyr_j.fields())
        fj.setGeometry(QgsGeometry.fromMultiPolylineXY([[
            QgsPointXY(12934093.15, -209312.35),
            QgsPointXY(12934069.78, -209346.65),
        ]]))
        fj.setAttributes(["GD RDS0323_C_TG_C012", "GD RDS0323"])
        pr_j.addFeatures([fj])

        # Skema SLTR asli lengkap sesuai screenshot 3 user
        lyr_s = QgsVectorLayer("MultiLineString?crs=EPSG:3857", "R_SLTR", "memory")
        pr_s = lyr_s.dataProvider()
        pr_s.addAttributes([
            QgsField("assetgroup", QVariant.Int),
            QgsField("USER_INPUT", QVariant.String),
            QgsField("description", QVariant.String),
            QgsField("status", QVariant.String),
            QgsField("fasa_jaringan", QVariant.String),
            QgsField("ukuran_kawat", QVariant.String),
            QgsField("kodejurusan", QVariant.String),
            QgsField("KODE_GARDU", QVariant.String),
            QgsField("IDPELANGGAN", QVariant.String),
            QgsField("deret_sr", QVariant.Int),
        ])
        lyr_s.updateFields()
        fs = QgsFeature(lyr_s.fields())
        fs.setGeometry(QgsGeometry.fromMultiPolylineXY([[
            QgsPointXY(12934069.78, -209346.65),
            QgsPointXY(12934059.07, -209347.85),
        ]]))
        fs.setAttributes([7211, "robby", "STLTR GD RDS0323_C_C001 232301249083", "OPERATING", "1 FASA", "2x10", "C", "GD RDS0323", "232301249083", 1])
        pr_s.addFeatures([fs])

        lyr_a = QgsVectorLayer("Point?crs=EPSG:3857", "R_APP", "memory")
        pr_a = lyr_a.dataProvider()
        pr_a.addAttributes([
            QgsField("KODE_GARDU", QVariant.String),
            QgsField("IDPELANGGAN", QVariant.String),
            QgsField("TIANG_TR", QVariant.String),
            QgsField("DERET_PELANGGAN", QVariant.Int),
            QgsField("DAYA", QVariant.Int),
        ])
        lyr_a.updateFields()
        fa = QgsFeature(lyr_a.fields())
        fa.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(12934059.07, -209347.85)))
        fa.setAttributes(["GD RDS0323", "232301249083", "C001", 1, 900])
        pr_a.addFeatures([fa])

        wkt_sltr_master_awal = [f.geometry().asWkt() for f in lyr_s.getFeatures()]
        wkt_app_master_awal = [f.geometry().asWkt() for f in lyr_a.getFeatures()]

        cfg = PipelineConfig(
            layer_gardu=lyr_g,
            layer_jtr=lyr_j,
            layer_sltr=lyr_s,
            layer_app=lyr_a,
            field_id_app="IDPELANGGAN",
            sltr_berantai=True,
            proses_layer_group=False,
        )
        hasil = jalankan_pipeline(cfg)
        self.assertTrue(hasil.sukses, f"Pipeline gagal: {hasil.pesan_error}")

        # APP tidak boleh hilang sebagian dan atribut asli tetap tersimpan
        self.assertEqual(hasil.layer_app_anomali.featureCount(), 1)
        feat_app_out = next(hasil.layer_app_anomali.getFeatures())
        self.assertEqual(feat_app_out["STATUS"], "ADA")
        self.assertEqual(feat_app_out["DAYA"], 900)
        self.assertEqual(feat_app_out["KODE_GARDU"], "GD RDS0323")

        # SLTR asli tidak boleh terhapus/diganti USULAN & atribut PLN harus ikut terbawa
        feat_sltr_out = list(hasil.layer_sltr_usulan.getFeatures())
        self.assertEqual(len(feat_sltr_out), 1)
        f0 = feat_sltr_out[0]
        self.assertEqual(f0["STATUS"], "ASLI")
        self.assertEqual(f0["assetgroup"], 7211)
        self.assertEqual(f0["USER_INPUT"], "robby")
        self.assertEqual(f0["ukuran_kawat"], "2x10")
        self.assertEqual(f0["fasa_jaringan"], "1 FASA")
        self.assertEqual(f0["kodejurusan"], "C")
        self.assertEqual(f0["IDPELANGGAN"], "232301249083")
        self.assertEqual(f0["STATUS_ASLI"], "OPERATING")

        # Pastikan layer sumber/master 100% utuh
        self.assertEqual([f.geometry().asWkt() for f in lyr_s.getFeatures()], wkt_sltr_master_awal)
        self.assertEqual([f.geometry().asWkt() for f in lyr_a.getFeatures()], wkt_app_master_awal)

    def test_ambil_sltr_fallback_saat_setfilterrect_kosong(self):
        """Jika setFilterRect provider FileGDB (.spx rusak) mengembalikan [], fallback stream harus mengambil SLTR di bbox."""
        lyr_real = QgsVectorLayer("LineString?crs=EPSG:3857", "MOCK_BIG_SLTR", "memory")
        pr = lyr_real.dataProvider()
        pr.addAttributes([QgsField("ID_STLTR", QVariant.String)])
        lyr_real.updateFields()
        f1 = QgsFeature(lyr_real.fields())
        f1.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(12934069.78, -209346.65), QgsPointXY(12934059.07, -209347.85)]))
        f1.setAttributes(["SLTR-RDS-01"])
        f2 = QgsFeature(lyr_real.fields())
        f2.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(13000000.0, -100000.0), QgsPointXY(13000020.0, -100000.0)]))
        f2.setAttributes(["SLTR-JAUH-02"])
        pr.addFeatures([f1, f2])

        class LayerSpxRusakProxy:
            def __init__(self, inner):
                self._inner = inner
            def isValid(self):
                return self._inner.isValid()
            def crs(self):
                return self._inner.crs()
            def fields(self):
                return self._inner.fields()
            def featureCount(self):
                return 178944  # simulasi layer master > 5000
            def getFeatures(self, req=None):
                if req is not None and hasattr(req, "filterRect") and not req.filterRect().isNull():
                    return iter(())  # simulasi .spx FileGDB rusak mengembalikan 0 fitur
                return self._inner.getFeatures()

        bbox = QgsRectangle(12934000.0, -209400.0, 12934150.0, -209250.0)
        fitur_tr, bermasalah, _ = _ambil_dan_saring_sltr(
            LayerSpxRusakProxy(lyr_real), None, QgsCoordinateReferenceSystem("EPSG:3857"), bbox
        )
        self.assertEqual(len(bermasalah), 0)
        self.assertEqual(len(fitur_tr), 1)
        self.assertEqual(fitur_tr[0]["ID_STLTR"], "SLTR-RDS-01")

    def test_impor_excel_sincal_dan_koordinat_master_bersimbol(self):
        """Uji impor Excel SINCAL (SBJ0055.xlsx) & tabel koordinat campuran format MASTER bersimbol PLN."""
        # 1. Uji tabel koordinat lapangan campuran format MASTER (desimal koma Indonesia)
        import openpyxl
        temp_dir = tempfile.mkdtemp()
        try:
            xlsx_path = os.path.join(temp_dir, "Survey_Lapangan_PLN.xlsx")
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "KOORDINAT_SURVEY"
            ws.append(["JENIS", "KODE_GARDU", "IDPELANGGAN", "TIANG_TR", "LAT", "LONG"])
            ws.append(["GARDU", "SBJ9999", "", "", "-1,01350", "117,03420"])
            ws.append(["TIANG", "SBJ9999", "", "A001", "-1,01350", "117,03450"])
            ws.append(["APP", "SBJ9999", "232110099901", "A001", "-1,01362", "117,03452"])

            ws_jtr = wb.create_sheet("JTR")
            ws_jtr.append(["description", "location_gardu", "LAT_AWAL", "LONG_AWAL", "LAT_AKHIR", "LONG_AKHIR"])
            ws_jtr.append(["SUTR_SBJ9999_A001", "GD SBJ9999", -1.01350, 117.03420, -1.01350, 117.03450])
            wb.save(xlsx_path)

            hasil_imp = impor_tabel_koordinat_otomatis(xlsx_path)
            self.assertIn("GARDU", hasil_imp)
            self.assertIn("TIANG", hasil_imp)
            self.assertIn("APP", hasil_imp)
            self.assertIn("JTR", hasil_imp)
            self.assertEqual(hasil_imp["GARDU"].crs().authid(), "EPSG:4326")
            self.assertEqual(hasil_imp["GARDU"].featureCount(), 1)
            self.assertEqual(hasil_imp["TIANG"].featureCount(), 1)
            self.assertEqual(hasil_imp["APP"].featureCount(), 1)
            self.assertEqual(hasil_imp["JTR"].featureCount(), 1)
            self.assertEqual(next(hasil_imp["APP"].getFeatures())["IDPELANGGAN"], "232110099901")

            # Jalankan pipeline langsung dari layer hasil impor Excel
            res_pipe = jalankan_pipeline(PipelineConfig(
                layer_gardu=hasil_imp["GARDU"],
                layer_app=hasil_imp["APP"],
                layer_tiang=hasil_imp["TIANG"],
                layer_jtr=hasil_imp["JTR"],
                sltr_berantai=True,
                proses_layer_group=False,
            ))
            self.assertTrue(res_pipe.sukses, f"Pipeline dari Excel gagal: {res_pipe.pesan_error}")
            self.assertEqual(res_pipe.ringkasan["sltr_usulan_dibuat"], 1)

            # 2. Uji berkas nyata ekspor SINCAL SBJ0055.xlsx jika tersedia di disk
            sbj55_path = r"d:\MAGANG PLN\PLN DATA QGIS TO SINCAL\SAMBOJA\SBJ0055.xlsx"
            if os.path.exists(sbj55_path):
                hasil_55 = impor_tabel_koordinat_otomatis(sbj55_path)
                self.assertEqual(set(hasil_55.keys()), {"GARDU", "APP", "TIANG", "JTR", "SLTR"})
                self.assertEqual(hasil_55["GARDU"].featureCount(), 1)
                self.assertEqual(hasil_55["APP"].featureCount(), 144)
                self.assertEqual(hasil_55["TIANG"].featureCount(), 43)
                self.assertEqual(hasil_55["JTR"].featureCount(), 43)
                self.assertEqual(hasil_55["SLTR"].featureCount(), 144)
                pipe_55 = jalankan_pipeline(PipelineConfig(
                    layer_gardu=hasil_55["GARDU"],
                    layer_app=hasil_55["APP"],
                    layer_tiang=hasil_55["TIANG"],
                    layer_jtr=hasil_55["JTR"],
                    layer_sltr=hasil_55["SLTR"],
                    field_id_app="IDPELANGGAN",
                    sltr_berantai=True,
                    proses_layer_group=False,
                ))
                self.assertTrue(pipe_55.sukses, f"Pipeline SBJ0055.xlsx gagal: {pipe_55.pesan_error}")
                self.assertEqual(pipe_55.ringkasan["app_ada"], 144)
                self.assertEqual(pipe_55.ringkasan["sltr_asli_disalin"], 144)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_mode_bercabang_pola_master_sbj0045(self):
        """Mode AI bercabang berurutan harus menyamai >= 90% edge SLTR DATA MASTER SBJ0045 dan 100% APP tersambung."""
        self._require_sbj0045()
        import math
        lyr_sltr_master = QgsVectorLayer(
            os.path.join(self.sbj_dir, "SBJ0045_SLTR.gpkg"), "SBJ0045_SLTR", "ogr"
        )
        app_coords = {}
        for f in self.app_list:
            pt = f.geometry().asPoint()
            app_coords[f["IDPELANGGAN"]] = (pt.x(), pt.y())

        def _snap_id(x, y):
            best_id, best_d = "SRC", 2.0
            for pid, (ax, ay) in app_coords.items():
                d = math.hypot(x - ax, y - ay)
                if d < best_d:
                    best_d = d
                    best_id = f"APP:{pid}"
            return best_id

        master_edges = set()
        for f in lyr_sltr_master.getFeatures():
            g = f.geometry()
            pts = g.asMultiPolyline()[0] if g.isMultipart() else g.asPolyline()
            u = _snap_id(pts[0].x(), pts[0].y())
            v = _snap_id(pts[-1].x(), pts[-1].y())
            master_edges.add(("SRC", v) if u == "SRC" else tuple(sorted((u, v))))

        hasil = buat_sltr_berantai(
            daftar_app=self.app_list,
            daftar_jaringan_aktif=self.jtr_aktif,
            daftar_tiang=self.tiang_list,
            field_id_app="IDPELANGGAN",
            crs=self.crs_kerja,
            izinkan_bercabang=True,
        )
        self.assertEqual(hasil.jumlah_app_tersambung, 189)
        self.assertEqual(hasil.jumlah_app_tanpa_usulan, 0)

        gen_edges = set()
        for f in hasil.fitur_hasil:
            pts = f.geometry().asPolyline()
            u = _snap_id(pts[0].x(), pts[0].y())
            v = _snap_id(pts[-1].x(), pts[-1].y())
            gen_edges.add(("SRC", v) if u == "SRC" else tuple(sorted((u, v))))

        kecocokan = len(master_edges & gen_edges) / max(1, len(master_edges))
        print(f"\n[Pola Master Bercabang SBJ0045] Kecocokan Exact Edge: {len(master_edges & gen_edges)}/{len(master_edges)} ({kecocokan:.1%})")
        self.assertGreaterEqual(kecocokan, 0.90)

    def test_semua_app_menjadi_hijau_dan_tersambung_sltr_final(self):
        """Semua titik APP wajib berstatus ADA (simbol Hijau tunggal) dan tersambung ke SLTR Final."""
        self._require_sbj0045()
        from qgis.core import QgsSingleSymbolRenderer
        cfg = PipelineConfig(
            layer_gardu=self.lyr_gardu,
            layer_jtr=self.lyr_jtr,
            layer_sltr=None,
            layer_app=self.lyr_app,
            layer_tiang=self.lyr_tiang,
            field_id_app="IDPELANGGAN",
            sltr_berantai=True,
            sltr_bercabang=True,
            proses_styling=True,
            proses_layer_group=False,
        )
        hasil = jalankan_pipeline(cfg)
        self.assertTrue(hasil.sukses, hasil.pesan_error)
        self.assertEqual(hasil.ringkasan["app_tanpa_usulan"], 0)
        self.assertEqual(hasil.ringkasan["app_tersambung_final"], 189)

        # Semua fitur APP harus berstatus ADA dan layer memakai simbol hijau tunggal
        status_app = {f["STATUS"] for f in hasil.layer_app_anomali.getFeatures()}
        self.assertEqual(status_app, {"ADA"})
        self.assertIsInstance(hasil.layer_app_anomali.renderer(), QgsSingleSymbolRenderer)
        self.assertEqual(hasil.layer_app_anomali.renderer().symbol().color().name().lower(), "#10b981")

    def test_auto_tuning_ml_dataset_baru_jarak_lebar(self):
        """Auto-tuning ML on-the-fly wajib menyesuaikan bobot & radius otomatis pada dataset baru berjarak lebar (70-75 m)."""
        lyr_g = QgsVectorLayer("Point?crs=EPSG:32750", "PEDESAAN_GARDU", "memory")
        fg = QgsFeature(lyr_g.fields())
        fg.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(540000.0, 9860000.0)))
        lyr_g.dataProvider().addFeatures([fg])

        lyr_j = QgsVectorLayer("LineString?crs=EPSG:32750", "PEDESAAN_JTR", "memory")
        fj = QgsFeature(lyr_j.fields())
        fj.setGeometry(QgsGeometry.fromPolylineXY([
            QgsPointXY(540000.0, 9860000.0),
            QgsPointXY(540200.0, 9860000.0),
        ]))
        lyr_j.dataProvider().addFeatures([fj])

        # 12 segmen SLTR eksisting ~70m (melatih fine-tuning) + 4 APP baru berjarak 75m
        lyr_s = QgsVectorLayer("LineString?crs=EPSG:32750", "PEDESAAN_SLTR", "memory")
        lyr_a = QgsVectorLayer("Point?crs=EPSG:32750", "PEDESAAN_APP", "memory")
        sltr_feats = []
        app_feats = []
        for idx_e in range(12):
            x_e = 540010.0 + idx_e * 15.0
            y_end = 9860070.0
            fs = QgsFeature(lyr_s.fields())
            fs.setGeometry(QgsGeometry.fromPolylineXY([
                QgsPointXY(x_e, 9860000.0),
                QgsPointXY(x_e, y_end),
            ]))
            sltr_feats.append(fs)
            fa = QgsFeature(lyr_a.fields())
            fa.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x_e, y_end)))
            app_feats.append(fa)
        for idx_n in range(4):
            fa_new = QgsFeature(lyr_a.fields())
            fa_new.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(540190.0, 9860070.0 + idx_n * 75.0)))
            app_feats.append(fa_new)
        lyr_s.dataProvider().addFeatures(sltr_feats)
        lyr_a.dataProvider().addFeatures(app_feats)

        hasil = jalankan_pipeline(PipelineConfig(
            layer_gardu=lyr_g,
            layer_jtr=lyr_j,
            layer_sltr=lyr_s,
            layer_app=lyr_a,
            sltr_berantai=True,
            sltr_bercabang=True,
            proses_layer_group=False,
        ))
        self.assertTrue(hasil.sukses, hasil.pesan_error)
        self.assertEqual(hasil.ringkasan.get("ml_tuning_mode"), "ONLINE_FINE_TUNE_SLTR_EKSISTING")
        self.assertEqual(hasil.ringkasan.get("app_tanpa_usulan"), 0)
        self.assertEqual(hasil.ringkasan.get("app_tersambung_final"), 16)


if __name__ == "__main__":
    unittest.main()
