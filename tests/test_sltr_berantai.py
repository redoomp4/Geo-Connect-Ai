"""Pengujian integrasi & validasi topologi SLTR Berantai (degree <= 2 per APP).

Dijalankan melalui:
  tools\\run_qgis.bat -m unittest tests/test_sltr_berantai.py
"""

import os
import unittest
from qgis.core import (
    QgsApplication,
    QgsCoordinateTransform,
    QgsFeature,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QVariant

from geoconnect_ai.core.config import PipelineConfig, ToleransiConfig
from geoconnect_ai.core.crs_utils import tentukan_crs_kerja
from geoconnect_ai.core.graph_builder import bangun_graf, tandai_komponen_aktif
from geoconnect_ai.core.pipeline import jalankan_pipeline
from geoconnect_ai.core.sltr_berantai import (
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

        # Siapkan CRS kerja (meter) dan transformasi fitur seperti di pipeline asli
        cls.crs_kerja = tentukan_crs_kerja(cls.lyr_jtr, cls.lyr_gardu, cls.lyr_app)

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

    def _verifikasi_aturan_dosen(self, hasil):
        """Memastikan setiap APP maksimal 2 garis (1 input, maks 1 output)."""
        for aid, deg in hasil.degree_app.items():
            self.assertLessEqual(deg["in"], 1, f"APP {aid} punya >1 input: {deg}")
            self.assertLessEqual(deg["out"], 1, f"APP {aid} punya >1 output: {deg}")
            self.assertLessEqual(deg["total"], 2, f"APP {aid} punya >2 garis: {deg}")

    def test_mode_spasial_murni_sbj0045(self):
        """Tanpa atribut deret sekalipun, SLTR berantai harus rapi dan degree <= 2."""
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
        dlg.chk_sltr_berantai.setChecked(True)
        dlg._simpan_pengaturan()
        dlg.chk_sltr_berantai.setChecked(False)
        dlg._muat_pengaturan()
        self.assertTrue(dlg.chk_sltr_berantai.isChecked())
        # Kembalikan ke False agar default pengaturan user tidak berubah
        dlg.chk_sltr_berantai.setChecked(False)
        dlg._simpan_pengaturan()
        dlg.close()

    def test_validasi_ground_truth_dan_cakupan_penuh_sbj0045(self):
        """Tuning multi-pass P95->P99 harus menjangkau >= 185/189 APP di SBJ0045 dengan degree <= 2."""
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
        params = muat_parameter_terkalibrasi()
        model_ml = params.get("model_ml", {})
        ev = model_ml.get("evaluasi", {})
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


if __name__ == "__main__":
    unittest.main()
