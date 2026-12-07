"""Unit test murni (pure Python) untuk GeoConnect-AI.

Dapat dijalankan secara mandiri tanpa memerlukan instalasi QGIS
menggunakan `python -m unittest tests/test_unit_murni.py`.
"""

import math
import os
import unittest
from geoconnect_ai.core.config import ToleransiConfig, PipelineConfig, HasilValidasi
from geoconnect_ai.core.crs_utils import (
    hitung_zona_utm,
    hitung_epsg_utm,
    infer_authid_dari_bounds,
)
from geoconnect_ai.core.excel_importer import (
    deteksi_peran_dari_teks,
    tebak_crs_dari_koordinat,
)
from geoconnect_ai.core.graph_builder import (
    kunci_node,
    DisjointSet,
    bangun_graf,
    cari_connected_components,
    tandai_komponen_aktif,
)
from geoconnect_ai.core.sltr_berantai import (
    _normalisasi_kode_tiang,
    deteksi_kolom_pln,
)
from geoconnect_ai.core.lisensi import (
    BATAS_KUOTA_GRATIS,
    ManajerLisensi,
    _MemSettingsFallback,
    ambil_id_perangkat,
    ambil_url_pembayaran,
    buat_kode_lisensi,
    buat_kode_lisensi_perangkat,
    validasi_kode_lisensi,
)


class TestConfig(unittest.TestCase):
    """Pengujian konfigurasi default dan kustom."""

    def test_toleransi_default(self):
        cfg = ToleransiConfig()
        self.assertEqual(cfg.jtr_gardu_m, 50.0)
        self.assertEqual(cfg.dangling_m, 8.0)
        self.assertEqual(cfg.app_cover_m, 0.5)
        self.assertEqual(cfg.app_usulan_maks_m, 50.0)
        self.assertEqual(cfg.epsilon_node_m, 0.05)

    def test_pipeline_config_instansiasi(self):
        pcfg = PipelineConfig()
        self.assertTrue(pcfg.proses_snapping)
        self.assertFalse(pcfg.proses_dangling)
        self.assertTrue(pcfg.proses_anomali_app)
        self.assertTrue(pcfg.proses_styling)
        self.assertTrue(pcfg.proses_layer_group)
        self.assertIsInstance(pcfg.toleransi, ToleransiConfig)

    def test_hasil_validasi_default(self):
        hv = HasilValidasi()
        self.assertEqual(len(hv.valid), 0)
        self.assertEqual(len(hv.bermasalah), 0)


class TestCRSUtils(unittest.TestCase):
    """Pengujian perhitungan zona UTM dan EPSG otomatis."""

    def test_zona_utm_balikpapan(self):
        # Balikpapan bujur ~116.82 E -> UTM Zona 50
        zona = hitung_zona_utm(116.82)
        self.assertEqual(zona, 50)

    def test_zona_utm_jakarta(self):
        # Jakarta bujur ~106.82 E -> UTM Zona 48
        zona = hitung_zona_utm(106.82)
        self.assertEqual(zona, 48)

    def test_zona_utm_jayapura(self):
        # Jayapura bujur ~140.7 E -> UTM Zona 54
        zona = hitung_zona_utm(140.7)
        self.assertEqual(zona, 54)

    def test_zona_utm_batas(self):
        # Batas bujur -180 -> zona 1, +180 -> zona 60
        self.assertEqual(hitung_zona_utm(-179.9), 1)
        self.assertEqual(hitung_zona_utm(179.9), 60)
        self.assertEqual(hitung_zona_utm(0.0), 31)

    def test_epsg_utm_balikpapan(self):
        # Balikpapan: lintang selatan (-1.26), bujur 116.82 -> EPSG:32750
        epsg = hitung_epsg_utm(116.82, -1.26)
        self.assertEqual(epsg, 32750)

    def test_epsg_utm_tarakan(self):
        # Tarakan, Kaltara: lintang utara (+3.32), bujur 117.58 -> EPSG:32650
        epsg = hitung_epsg_utm(117.58, 3.32)
        self.assertEqual(epsg, 32650)


class TestKunciNode(unittest.TestCase):
    """Pengujian kuantisasi node pada grid epsilon."""

    def test_kunci_node_berimpit(self):
        p1 = kunci_node(500000.00, 9800000.00, epsilon=0.05)
        p2 = kunci_node(500000.02, 9800000.01, epsilon=0.05)
        self.assertEqual(p1, p2)

    def test_kunci_node_berbeda(self):
        p1 = kunci_node(500000.00, 9800000.00, epsilon=0.05)
        p2 = kunci_node(500000.20, 9800000.00, epsilon=0.05)
        self.assertNotEqual(p1, p2)


class TestUnionFindDanGraf(unittest.TestCase):
    """Pengujian struktur data Union-Find dan pembuatan graf topologi."""

    def test_disjoint_set_dasar(self):
        ds = DisjointSet()
        ds.make_set("A")
        ds.make_set("B")
        ds.make_set("C")

        self.assertFalse(ds.connected("A", "B"))
        ds.union("A", "B")
        self.assertTrue(ds.connected("A", "B"))
        self.assertFalse(ds.connected("A", "C"))

        ds.union("B", "C")
        self.assertTrue(ds.connected("A", "C"))

        comps = ds.get_components()
        self.assertEqual(len(comps), 1)

    def test_bangun_graf_dan_komponen(self):
        # Komponen 1: S1 (0,0)->(10,0), S2 (10,0)->(20,0) [Panjang 20]
        # Gardu G1 di (0,0)
        # Komponen 2: S3 (100,100)->(150,100) [Panjang 50, terisolasi tanpa gardu]
        segmen = [
            {"id": "S1", "start": (0.0, 0.0), "end": (10.0, 0.0), "length": 10.0},
            {"id": "S2", "start": (10.0, 0.0), "end": (20.0, 0.0), "length": 10.0},
            {"id": "S3", "start": (100.0, 100.0), "end": (150.0, 100.0), "length": 50.0},
        ]
        gardu = [
            {"id": "G1", "pos": (0.0, 0.0)},
        ]

        graf = bangun_graf(segmen, gardu, epsilon=0.05)
        komponen = cari_connected_components(graf)

        self.assertEqual(len(komponen), 2)

        # Cari komponen yang terhubung ke gardu
        aktif_comp_ids, aktif_segmen_ids = tandai_komponen_aktif(graf, komponen)

        self.assertEqual(len(aktif_comp_ids), 1)
        self.assertIn("S1", aktif_segmen_ids)
        self.assertIn("S2", aktif_segmen_ids)
        self.assertNotIn("S3", aktif_segmen_ids)

    def test_fallback_tanpa_gardu(self):
        # Jika tidak ada gardu yang menyentuh, fallback ke komponen terbesar
        segmen = [
            {"id": "S1", "start": (0.0, 0.0), "end": (10.0, 0.0), "length": 10.0},
            {"id": "S2", "start": (100.0, 100.0), "end": (160.0, 100.0), "length": 60.0},
        ]
        gardu = [] # Tidak ada gardu

        log_messages = []
        def catat_log(msg):
            log_messages.append(msg)

        graf = bangun_graf(segmen, gardu, epsilon=0.05)
        komponen = cari_connected_components(graf)
        aktif_comp_ids, aktif_segmen_ids = tandai_komponen_aktif(graf, komponen, log_cb=catat_log)

        # Komponen S2 (panjang 60) adalah komponen terbesar
        self.assertEqual(len(aktif_comp_ids), 1)
        self.assertIn("S2", aktif_segmen_ids)
        self.assertNotIn("S1", aktif_segmen_ids)
        self.assertTrue(len(log_messages) > 0)
        self.assertIn("PERINGATAN", log_messages[0])

    def test_graf_kosong(self):
        graf = bangun_graf([], [])
        komponen = cari_connected_components(graf)
        self.assertEqual(len(komponen), 0)
        aktif_comp_ids, aktif_segmen_ids = tandai_komponen_aktif(graf, komponen)
        self.assertEqual(len(aktif_comp_ids), 0)
        self.assertEqual(len(aktif_segmen_ids), 0)


class TestAdaptivitasLintasWilayah(unittest.TestCase):
    """Pengujian inferensi CRS, ketahanan outlier, dan deteksi variasi skema antar wilayah."""

    def test_infer_authid_dan_ketahanan_outlier_koordinat(self):
        self.assertEqual(infer_authid_dari_bounds(116.1, 116.9, -1.9, -1.1), "EPSG:4326")
        self.assertEqual(infer_authid_dari_bounds(12878206.0, 13052403.0, -268204.0, -89090.0), "EPSG:3857")
        self.assertEqual(infer_authid_dari_bounds(500100.0, 520000.0, 9870000.0, 9890000.0), "EPSG:32750")

        # 4 titik WGS84 + 1 outlier besar + titik (0, 0) harus tetap mendeteksi EPSG:4326 via median
        pts = [(0.0, 0.0), (116.2, -1.8), (116.3, -1.9), (116.4, -1.7), (12934000.0, -209000.0)]
        self.assertEqual(tebak_crs_dari_koordinat(pts), "EPSG:4326")

    def test_normalisasi_tiang_dan_skema_korporat_lintas_wilayah(self):
        self.assertEqual(_normalisasi_kode_tiang("SUTR_GD SBJ0045_C_C004"), "C004")
        self.assertEqual(_normalisasi_kode_tiang("TIANGTR_GD RDS0323_C012L001"), "C012L001")
        self.assertEqual(_normalisasi_kode_tiang("GRT.02 T0109R01L15"), "T0109R01L15")

        pemetaan_mas8 = deteksi_kolom_pln([
            "assetgroup", "assettype", "assetnum", "tujdnumber", "ssotnumber",
            "location", "description", "parent_location",
        ])
        self.assertEqual(pemetaan_mas8["id_app"], "assetnum")
        self.assertEqual(pemetaan_mas8["gardu"], "parent_location")

        self.assertEqual(deteksi_peran_dari_teks("SR_SumberJTR_BPS"), "SLTR")
        self.assertEqual(deteksi_peran_dari_teks("LV_CABLE"), "JTR")
        self.assertEqual(deteksi_peran_dari_teks("GARDU_DISTRIBUSI"), "GARDU")


class TestLisensiDanPembayaran(unittest.TestCase):
    """Pengujian kuota gratis 5x, penguncian, validasi kode lisensi, dan aktivasi Pro."""

    def test_kuota_gratis_5_kali_lalu_terkunci_dan_buka_via_lisensi(self):
        mgr = ManajerLisensi(batas_gratis=BATAS_KUOTA_GRATIS)
        self.assertFalse(mgr.is_pro())
        self.assertEqual(mgr.sisa_kuota(), 5)
        self.assertTrue(mgr.boleh_jalankan())

        for i in range(5):
            sisa = mgr.catat_pemakaian()
            self.assertEqual(sisa, 4 - i)

        self.assertEqual(mgr.sisa_kuota(), 0)
        self.assertFalse(mgr.boleh_jalankan())

        ok_bad, _ = mgr.aktivasi_lisensi("KODE-SALAH")
        self.assertFalse(ok_bad)
        self.assertFalse(mgr.boleh_jalankan())

        kode_valid = buat_kode_lisensi("PLN")
        self.assertTrue(validasi_kode_lisensi(kode_valid)[0])
        ok_pro, _ = mgr.aktivasi_lisensi(kode_valid)
        self.assertTrue(ok_pro)
        self.assertTrue(mgr.is_pro())
        self.assertTrue(mgr.boleh_jalankan())
        self.assertEqual(mgr.sisa_kuota(), -1)

    def test_reset_kuota_harian_dan_batas_dataset_besar(self):
        hari = ["2026-12-08"]
        mgr = ManajerLisensi(
            batas_gratis=BATAS_KUOTA_GRATIS,
            penyedia_tanggal=lambda: hari[0],
        )
        for _ in range(5):
            mgr.catat_pemakaian()
        self.assertEqual(mgr.sisa_kuota(), 0)
        self.assertFalse(mgr.boleh_jalankan())

        # Berganti hari -> kuota pulih otomatis kembali ke 5
        hari[0] = "2026-12-09"
        self.assertEqual(mgr.sisa_kuota(), 5)
        self.assertTrue(mgr.boleh_jalankan())

        # Uji batas dataset besar: ditolak di Free, diizinkan di Pro
        self.assertTrue(mgr.cek_batas_dataset(189, 1)[0])
        self.assertFalse(mgr.cek_batas_dataset(1200, 10)[0])
        self.assertFalse(mgr.cek_batas_dataset(100, 100)[0])

        mgr.aktivasi_lisensi("GC-PRO-2026-PLN1")
        self.assertTrue(mgr.cek_batas_dataset(50000, 1739)[0])

    def test_countdown_waktu_pemulihan_kuota(self):
        from datetime import datetime
        mgr = ManajerLisensi(penyedia_waktu=lambda: datetime(2026, 12, 8, 18, 30, 0))
        self.assertEqual(mgr.waktu_tunggu_reset(), (5, 30))
        self.assertEqual(mgr.teks_waktu_tunggu_reset(), "5 jam 30 menit")

    def test_lisensi_dinamis_berubah_dan_terkunci_satu_perangkat(self):
        dev_a = "A1B2C3D4"
        dev_b = "FFFF0000"
        self.assertEqual(len(ambil_id_perangkat()), 8)

        # Kode Sandbox selalu berubah-ubah (nonce acak) dan valid pada perangkat A
        kode_1 = buat_kode_lisensi_perangkat(dev_a, mode="SBX")
        kode_2 = buat_kode_lisensi_perangkat(dev_a, mode="SBX")
        self.assertNotEqual(kode_1, kode_2)
        self.assertTrue(validasi_kode_lisensi(kode_1, device_id=dev_a)[0])
        self.assertTrue(validasi_kode_lisensi(kode_2, device_id=dev_a)[0])

        # Ditolak di perangkat berbeda (B)
        self.assertFalse(validasi_kode_lisensi(kode_1, device_id=dev_b)[0])

        # Aktivasi di perangkat A berhasil, tetapi ditolak di perangkat B
        mgr_a = ManajerLisensi(penyedia_device_id=lambda: dev_a)
        ok_a, _ = mgr_a.aktivasi_lisensi(kode_1)
        self.assertTrue(ok_a)
        self.assertTrue(mgr_a.is_pro())

        mgr_b = ManajerLisensi(penyedia_device_id=lambda: dev_b)
        ok_b, msg_b = mgr_b.aktivasi_lisensi(kode_1)
        self.assertFalse(ok_b)
        self.assertIn(dev_a, msg_b)
        self.assertFalse(mgr_b.is_pro())

        # Simulasi salin file settings dari perangkat A ke perangkat B tetap tertolak
        mgr_b_clone = ManajerLisensi(
            settings=mgr_a.settings,
            penyedia_device_id=lambda: dev_b,
        )
        self.assertFalse(mgr_b_clone.is_pro())

        # Kode Produksi HMAC juga dinamis & terikat 1 perangkat
        pro_1 = buat_kode_lisensi_perangkat(dev_a, mode="PRO")
        pro_2 = buat_kode_lisensi_perangkat(dev_a, mode="PRO")
        self.assertNotEqual(pro_1, pro_2)
        self.assertTrue(validasi_kode_lisensi(pro_1, device_id=dev_a)[0])
        self.assertFalse(validasi_kode_lisensi(pro_1, device_id=dev_b)[0])

        # Pastikan halaman sukses-bayar.html tersedia dan bebas em-dash/secret
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        sukses_path = os.path.join(root, "docs", "sukses-bayar.html")
        self.assertTrue(os.path.isfile(sukses_path))
        with open(sukses_path, "r", encoding="utf-8") as fh:
            html_isi = fh.read()
        self.assertNotIn("—", html_isi)
        self.assertIn("GC-SBX-", html_isi)
        self.assertNotIn("Mid-server-", html_isi)


class TestKeamananRahasiaDanEnv(unittest.TestCase):
    """Memastikan .env terlindungi di .gitignore dan tidak ada API key bocor di kode."""

    def test_gitignore_memblokir_env_dan_file_rahasia(self):
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        gitignore_path = os.path.join(root, ".gitignore")
        self.assertTrue(os.path.exists(gitignore_path))
        with open(gitignore_path, "r", encoding="utf-8") as fh:
            baris = {line.strip() for line in fh if line.strip() and not line.strip().startswith("#")}
        for aturan in (".env", ".env.*", "!.env.example", "*.key", "*.pem"):
            self.assertIn(aturan, baris, f"Aturan keamanan '{aturan}' wajib ada di .gitignore")

    def test_tidak_ada_api_key_hardcode_bocor_di_kode(self):
        import re
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "geoconnect_ai"))
        pola_rahasia = [
            re.compile(r"Mid-server-[A-Za-z0-9_-]{8,}"),
            re.compile(r"SB-Mid-server-[A-Za-z0-9_-]{8,}"),
            re.compile(r"xnd_(?:production|development)_[A-Za-z0-9_-]{8,}"),
            re.compile(r"sk_(?:live|test)_[A-Za-z0-9]{12,}"),
            re.compile(r"AIza[0-9A-Za-z_-]{35}"),
            re.compile(r"ghp_[A-Za-z0-9]{20,}"),
            re.compile(r"-----BEGIN (?:RSA |EC )?PRIVATE KEY-----"),
        ]
        temuan = []
        for dirpath, _, filenames in os.walk(root):
            for fname in filenames:
                if not fname.endswith(".py"):
                    continue
                fpath = os.path.join(dirpath, fname)
                with open(fpath, "r", encoding="utf-8", errors="ignore") as fh:
                    isi = fh.read()
                for pola in pola_rahasia:
                    if pola.search(isi):
                        temuan.append((fpath, pola.pattern))
        self.assertEqual(temuan, [], f"Terdeteksi potensi kebocoran API key/secret: {temuan}")

    def test_lisensi_membaca_env_tanpa_hardcode(self):
        lama_url = os.environ.get("GEOCONNECT_PAYMENT_URL")
        lama_sec = os.environ.get("GEOCONNECT_LICENSE_SECRET")
        try:
            os.environ["GEOCONNECT_PAYMENT_URL"] = "https://bayar.contoh-aman.local/checkout"
            os.environ["GEOCONNECT_LICENSE_SECRET"] = "SecretUjiDinamisMin32KarakterAman!"
            self.assertEqual(ambil_url_pembayaran(), "https://bayar.contoh-aman.local/checkout")
            kode = buat_kode_lisensi("SATU")
            self.assertTrue(validasi_kode_lisensi(kode)[0])
        finally:
            if lama_url is None:
                os.environ.pop("GEOCONNECT_PAYMENT_URL", None)
            else:
                os.environ["GEOCONNECT_PAYMENT_URL"] = lama_url
            if lama_sec is None:
                os.environ.pop("GEOCONNECT_LICENSE_SECRET", None)
            else:
                os.environ["GEOCONNECT_LICENSE_SECRET"] = lama_sec

    def test_sandbox_checkout_html_dan_url_default(self):
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        sandbox_path = os.path.join(root, "docs", "upgrade-pro.html")
        self.assertTrue(os.path.isfile(sandbox_path))
        with open(sandbox_path, "r", encoding="utf-8") as fh:
            isi = fh.read()
        self.assertIn("SANDBOX MODE", isi)
        self.assertIn("GC-PRO-2026-PLN1", isi)
        self.assertTrue(validasi_kode_lisensi("GC-PRO-2026-PLN1")[0])

        lama_url = os.environ.pop("GEOCONNECT_PAYMENT_URL", None)
        try:
            url = ambil_url_pembayaran()
            self.assertTrue(
                url.startswith("https://geo-connect-ai.vercel.app/bayar"),
                f"URL pembayaran default harus portal /bayar Vercel, dapat: {url}",
            )
            self.assertIn("device=", url)
            self.assertIn("src=qgis", url)
        finally:
            if lama_url is not None:
                os.environ["GEOCONNECT_PAYMENT_URL"] = lama_url


if __name__ == "__main__":
    unittest.main()
