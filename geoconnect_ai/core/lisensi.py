"""Modul manajemen kuota uji coba gratis (5x) dan aktivasi lisensi Pro GeoConnect-AI.

Menyediakan mekanisme freemium non-destruktif:
- Operator mendapat 5x pemakaian gratis penuh.
- Setelah kuota 5x habis, proses pipeline terkunci sampai operator melakukan
  pembayaran melalui tautan checkout (dibuka di Google Chrome / browser) dan
  memasukkan kode lisensi Pro yang valid.
"""

import hashlib
import hmac
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any, Dict, Optional, Tuple
import webbrowser

BATAS_KUOTA_GRATIS = 5
URL_PEMBAYARAN_PRO = "https://guardian-lab.alfian-gading.my.id/upgrade-pro"
_KUNCI_DEV_FALLBACK = "GeoConnectAI-Dev-Local-Fallback"

# Kode demo resmi untuk pengujian akademik / demo tanpa server backend
_KODE_DEMO_RESMI = {
    "GC-PRO-2026-PLN1": "PT PLN (Demo)",
    "GC-PRO-2026-ITK1": "ITK Akademik",
    "GC-PRO-DEMO-2026": "Demo Penguji",
}

_KEY_PAKAI = "GeoConnectAI/lisensi_pakai_gratis"
_KEY_PRO = "GeoConnectAI/lisensi_pro_aktif"
_KEY_KODE = "GeoConnectAI/lisensi_kode"
_KEY_PEMILIK = "GeoConnectAI/lisensi_pemilik"


def _muat_env_lokal(path_env: Optional[str] = None) -> None:
    """Memuat variabel dari file `.env` lokal ke os.environ (jika ada) tanpa library luar."""
    kandidat = [path_env] if path_env else [
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".env")),
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".env")),
    ]
    for p in kandidat:
        if not p or not os.path.isfile(p):
            continue
        try:
            with open(p, "r", encoding="utf-8") as fh:
                for baris in fh:
                    teks = baris.strip()
                    if not teks or teks.startswith("#") or "=" not in teks:
                        continue
                    kunci, nilai = teks.split("=", 1)
                    kunci = kunci.strip()
                    nilai = nilai.strip().strip('"').strip("'")
                    if kunci and kunci not in os.environ:
                        os.environ[kunci] = nilai
            break
        except OSError:
            continue


def _ambil_kunci_rahasia() -> bytes:
    """Mengambil secret lisensi dari environment (`GEOCONNECT_LICENSE_SECRET`) tanpa hardcode."""
    _muat_env_lokal()
    nilai = (os.environ.get("GEOCONNECT_LICENSE_SECRET") or "").strip()
    if not nilai or nilai.startswith("GANTI_DENGAN_SECRET"):
        nilai = _KUNCI_DEV_FALLBACK
    return nilai.encode("utf-8")


def ambil_url_pembayaran() -> str:
    """Mengambil tautan checkout pembayaran: `.env` -> halaman Sandbox lokal -> URL default."""
    _muat_env_lokal()
    env_url = (os.environ.get("GEOCONNECT_PAYMENT_URL") or "").strip()
    if env_url and "guardian-lab.alfian-gading.my.id" not in env_url:
        return env_url
    kandidat_html = [
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "docs", "upgrade-pro.html")),
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "upgrade-pro.html")),
    ]
    for html_path in kandidat_html:
        if os.path.isfile(html_path):
            return Path(html_path).as_uri()
    return env_url or URL_PEMBAYARAN_PRO


def buat_kode_lisensi(nama_pemilik: str) -> str:
    """Membuat kode lisensi Pro bertanda tangan HMAC-SHA256 untuk pemilik tertentu."""
    bersih = "".join(ch for ch in (nama_pemilik or "USER").upper() if ch.isalnum())[:8] or "USER"
    sig = hmac.new(_ambil_kunci_rahasia(), bersih.encode("utf-8"), hashlib.sha256).hexdigest()[:6].upper()
    return f"GC-PRO-{bersih}-{sig}"


def validasi_kode_lisensi(kode: str) -> Tuple[bool, str]:
    """Memeriksa keabsahan format & checksum kode lisensi Pro.

    Mendukung:
    1. Kode demo resmi (`GC-PRO-2026-PLN1`, `GC-PRO-2026-ITK1`, `GC-PRO-DEMO-2026`).
    2. Kode bertanda tangan `GC-PRO-<PEMILIK>-<6_HEX_HMAC>`.
    """
    kode_norm = (kode or "").strip().upper()
    if not kode_norm:
        return False, "Kode lisensi tidak boleh kosong."

    if kode_norm in _KODE_DEMO_RESMI:
        return True, _KODE_DEMO_RESMI[kode_norm]

    bagian = kode_norm.split("-")
    if len(bagian) == 4 and bagian[0] == "GC" and bagian[1] == "PRO":
        pemilik = bagian[2]
        sig_input = bagian[3]
        if pemilik and len(sig_input) == 6:
            diharapkan = buat_kode_lisensi(pemilik)
            if hmac.compare_digest(kode_norm, diharapkan):
                return True, pemilik

    return False, "Kode lisensi tidak valid. Pastikan format sesuai bukti pembayaran."


def buka_halaman_pembayaran(url: Optional[str] = None) -> bool:
    """Membuka tautan halaman pembayaran Pro di Google Chrome (atau browser default)."""
    target = (url or ambil_url_pembayaran()).strip()
    if not target:
        return False

    # Prioritaskan Google Chrome jika terpasang di Windows/PATH
    kandidat_chrome = [
        shutil.which("chrome"),
        shutil.which("google-chrome"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for exe in kandidat_chrome:
        if exe and os.path.exists(exe):
            try:
                subprocess.Popen([exe, target])
                return True
            except Exception:
                pass

    try:
        if webbrowser.open(target, new=2):
            return True
    except Exception:
        pass

    try:
        from qgis.PyQt.QtCore import QUrl
        from qgis.PyQt.QtGui import QDesktopServices
        return bool(QDesktopServices.openUrl(QUrl(target)))
    except Exception:
        return False


class _MemSettingsFallback:
    """Penyimpanan state in-memory untuk unit test murni tanpa QgsSettings."""

    def __init__(self):
        self._data: Dict[str, Any] = {}

    def value(self, key: str, default: Any = None, type: Any = None):
        val = self._data.get(key, default)
        if type is not None and val is not None:
            try:
                if type is bool and isinstance(val, str):
                    return val.lower() in ("true", "1", "yes")
                return type(val)
            except (TypeError, ValueError):
                return default
        return val

    def setValue(self, key: str, val: Any) -> None:
        self._data[key] = val


class ManajerLisensi:
    """Mengelola kuota pemakaian gratis (maks 5x) dan status aktivasi Pro."""

    def __init__(self, settings: Optional[Any] = None, batas_gratis: int = BATAS_KUOTA_GRATIS):
        self.settings = settings if settings is not None else _MemSettingsFallback()
        self.batas_gratis = max(1, int(batas_gratis))

    def is_pro(self) -> bool:
        """Mengembalikan True jika lisensi Pro sudah aktif."""
        return bool(self.settings.value(_KEY_PRO, False, type=bool))

    def pemilik_lisensi(self) -> str:
        """Mengembalikan nama pemilik lisensi jika sudah aktif."""
        return str(self.settings.value(_KEY_PEMILIK, "", type=str) or "")

    def jumlah_terpakai(self) -> int:
        """Mengembalikan jumlah pemakaian gratis yang sudah tercatat."""
        val = int(self.settings.value(_KEY_PAKAI, 0, type=int) or 0)
        return max(0, val)

    def sisa_kuota(self) -> int:
        """Mengembalikan sisa kuota gratis (0..batas_gratis), atau -1 jika Pro."""
        if self.is_pro():
            return -1
        return max(0, self.batas_gratis - self.jumlah_terpakai())

    def boleh_jalankan(self) -> bool:
        """Mengembalikan True jika user masih punya kuota gratis atau sudah Pro."""
        return self.is_pro() or self.sisa_kuota() > 0

    def catat_pemakaian(self) -> int:
        """Mencatat 1 pemakaian gratis setelah proses berhasil; mengembalikan sisa kuota."""
        if self.is_pro():
            return -1
        baru = min(self.batas_gratis, self.jumlah_terpakai() + 1)
        self.settings.setValue(_KEY_PAKAI, baru)
        return self.sisa_kuota()

    def aktivasi_lisensi(self, kode: str) -> Tuple[bool, str]:
        """Memvalidasi dan mengaktifkan lisensi Pro secara permanen di QgsSettings."""
        valid, info = validasi_kode_lisensi(kode)
        if not valid:
            return False, info
        self.settings.setValue(_KEY_PRO, True)
        self.settings.setValue(_KEY_KODE, (kode or "").strip().upper())
        self.settings.setValue(_KEY_PEMILIK, info)
        return True, f"Lisensi Pro berhasil diaktifkan atas nama '{info}' (Akses Unlimited)."

    def reset_kuota_untuk_uji(self) -> None:
        """Mengatur ulang kuota & status lisensi ke kondisi awal (khusus pengujian)."""
        self.settings.setValue(_KEY_PAKAI, 0)
        self.settings.setValue(_KEY_PRO, False)
        self.settings.setValue(_KEY_KODE, "")
        self.settings.setValue(_KEY_PEMILIK, "")
