from datetime import date, datetime, timedelta
import hashlib
import hmac
import os
from pathlib import Path
import platform
import secrets
import shutil
import subprocess
from typing import Any, Callable, Dict, Optional, Tuple
import uuid
import webbrowser

BATAS_KUOTA_GRATIS = 5
BATAS_APP_GRATIS = 500
BATAS_GARDU_GRATIS = 50
URL_PEMBAYARAN_PRO = "https://geo-connect-ai.vercel.app/bayar"
_KUNCI_DEV_FALLBACK = "GeoConnectAI-Dev-Local-Fallback"

_KODE_DEMO_RESMI = {
    "GC-PRO-2026-PLN1": "PT PLN (Demo)",
    "GC-PRO-2026-ITK1": "ITK Akademik",
    "GC-PRO-DEMO-2026": "Demo Penguji",
}

_KEY_PAKAI = "GeoConnectAI/lisensi_pakai_gratis"
_KEY_TANGGAL = "GeoConnectAI/lisensi_tanggal_kuota"
_KEY_PRO = "GeoConnectAI/lisensi_pro_aktif"
_KEY_KODE = "GeoConnectAI/lisensi_kode"
_KEY_PEMILIK = "GeoConnectAI/lisensi_pemilik"
_KEY_DEVICE = "GeoConnectAI/lisensi_device_id"


def _normalisasi_device_id(device_id: Optional[str]) -> str:
    return "".join(ch for ch in (device_id or "").upper() if ch.isalnum())[:8]


def ambil_id_perangkat() -> str:
    sidik = f"{uuid.getnode()}|{platform.node()}|{platform.machine()}"
    return hashlib.sha256(sidik.encode("utf-8")).hexdigest()[:8].upper()


def _muat_env_lokal(path_env: Optional[str] = None) -> None:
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
    _muat_env_lokal()
    nilai = (os.environ.get("GEOCONNECT_LICENSE_SECRET") or "").strip()
    if not nilai or nilai.startswith("GANTI_DENGAN_SECRET"):
        nilai = _KUNCI_DEV_FALLBACK
    return nilai.encode("utf-8")


def ambil_url_pembayaran(device_id: Optional[str] = None) -> str:
    _muat_env_lokal()
    env_url = (os.environ.get("GEOCONNECT_PAYMENT_URL") or "").strip()
    target = ""
    if env_url and "guardian-lab.alfian-gading.my.id" not in env_url:
        target = env_url
    elif URL_PEMBAYARAN_PRO:
        target = URL_PEMBAYARAN_PRO
    else:
        kandidat_html = [
            os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "docs", "upgrade-pro.html")),
            os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "upgrade-pro.html")),
        ]
        for html_path in kandidat_html:
            if os.path.isfile(html_path):
                target = Path(html_path).as_uri()
                break

    if not target:
        return ""

    if target.startswith(("http://", "https://")) and "device=" not in target:
        if device_id or target.rstrip("/").endswith("/bayar"):
            dev = _normalisasi_device_id(device_id) if device_id else ambil_id_perangkat()
            if dev:
                pemisah = "&" if "?" in target else "?"
                target = f"{target}{pemisah}device={dev}&src=qgis"
    return target


def buat_kode_lisensi(nama_pemilik: str) -> str:
    bersih = "".join(ch for ch in (nama_pemilik or "USER").upper() if ch.isalnum())[:8] or "USER"
    sig = hmac.new(_ambil_kunci_rahasia(), bersih.encode("utf-8"), hashlib.sha256).hexdigest()[:6].upper()
    return f"GC-PRO-{bersih}-{sig}"


def buat_kode_lisensi_perangkat(
    device_id: str,
    nonce: Optional[str] = None,
    mode: str = "PRO",
) -> str:
    dev = _normalisasi_device_id(device_id)
    if len(dev) < 4:
        raise ValueError("ID perangkat minimal 4 karakter alfanumerik.")
    nonce_norm = _normalisasi_device_id(nonce)[:4] if nonce else secrets.token_hex(2).upper()
    if len(nonce_norm) < 4:
        nonce_norm = secrets.token_hex(2).upper()

    mode_up = (mode or "PRO").strip().upper()
    if mode_up == "SBX":
        chk = hashlib.sha256(f"GC-SBX-V1:{dev}:{nonce_norm}".encode("utf-8")).hexdigest()[:6].upper()
        return f"GC-SBX-{dev}-{nonce_norm}-{chk}"

    sig = hmac.new(
        _ambil_kunci_rahasia(),
        f"{dev}:{nonce_norm}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:6].upper()
    return f"GC-PRO-{dev}-{nonce_norm}-{sig}"


def validasi_kode_lisensi(kode: str, device_id: Optional[str] = None) -> Tuple[bool, str]:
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

    if len(bagian) == 5 and bagian[0] == "GC" and bagian[1] in ("SBX", "PRO"):
        prefix, dev, nonce, sig_input = bagian[1], bagian[2], bagian[3], bagian[4]
        if dev and len(nonce) == 4 and len(sig_input) == 6:
            diharapkan = buat_kode_lisensi_perangkat(dev, nonce=nonce, mode=prefix)
            if not hmac.compare_digest(kode_norm, diharapkan):
                return False, "Kode lisensi tidak valid atau checksum tidak cocok."
            target_dev = _normalisasi_device_id(device_id) if device_id else ambil_id_perangkat()
            if dev != target_dev:
                return False, (
                    f"Kode lisensi ini terdaftar untuk perangkat {dev}, "
                    f"bukan perangkat ini ({target_dev})."
                )
            label_mode = "Sandbox" if prefix == "SBX" else "Pro"
            return True, f"Perangkat {dev} ({label_mode})"

    return False, "Kode lisensi tidak valid. Pastikan format sesuai bukti pembayaran."


def buka_halaman_pembayaran(url: Optional[str] = None) -> bool:
    target = (url or ambil_url_pembayaran()).strip()
    if not target:
        return False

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

    def __init__(
        self,
        settings: Optional[Any] = None,
        batas_gratis: int = BATAS_KUOTA_GRATIS,
        batas_app_gratis: int = BATAS_APP_GRATIS,
        batas_gardu_gratis: int = BATAS_GARDU_GRATIS,
        penyedia_tanggal: Optional[Callable[[], str]] = None,
        penyedia_waktu: Optional[Callable[[], datetime]] = None,
        penyedia_device_id: Optional[Callable[[], str]] = None,
    ):
        self.settings = settings if settings is not None else _MemSettingsFallback()
        self.batas_gratis = max(1, int(batas_gratis))
        self.batas_app_gratis = max(1, int(batas_app_gratis))
        self.batas_gardu_gratis = max(1, int(batas_gardu_gratis))
        self._penyedia_waktu = penyedia_waktu or datetime.now
        self._penyedia_tanggal = penyedia_tanggal or (lambda: self._penyedia_waktu().date().isoformat())
        self._penyedia_device_id = penyedia_device_id or ambil_id_perangkat

    def id_perangkat(self) -> str:
        return _normalisasi_device_id(self._penyedia_device_id()) or ambil_id_perangkat()

    def _hari_ini(self) -> str:
        return str(self._penyedia_tanggal() or date.today().isoformat())

    def waktu_tunggu_reset(self) -> Tuple[int, int]:
        sekarang = self._penyedia_waktu()
        tengah_malam = datetime.combine(sekarang.date() + timedelta(days=1), datetime.min.time())
        sisa_detik = max(0, int((tengah_malam - sekarang).total_seconds()))
        jam, sisa = divmod(sisa_detik, 3600)
        menit = sisa // 60
        return jam, menit

    def teks_waktu_tunggu_reset(self) -> str:
        jam, menit = self.waktu_tunggu_reset()
        if jam == 0 and menit == 0:
            return "< 1 menit"
        if jam == 0:
            return f"{menit} menit"
        if menit == 0:
            return f"{jam} jam"
        return f"{jam} jam {menit} menit"

    def _sinkronkan_reset_harian(self) -> None:
        if self.is_pro():
            return
        hari_ini = self._hari_ini()
        tgl_simpan = str(self.settings.value(_KEY_TANGGAL, "", type=str) or "")
        if tgl_simpan != hari_ini:
            self.settings.setValue(_KEY_PAKAI, 0)
            self.settings.setValue(_KEY_TANGGAL, hari_ini)

    def is_pro(self) -> bool:
        if not bool(self.settings.value(_KEY_PRO, False, type=bool)):
            return False
        dev_simpan = _normalisasi_device_id(str(self.settings.value(_KEY_DEVICE, "", type=str) or ""))
        if dev_simpan and dev_simpan != self.id_perangkat():
            return False
        return True

    def pemilik_lisensi(self) -> str:
        return str(self.settings.value(_KEY_PEMILIK, "", type=str) or "")

    def jumlah_terpakai(self) -> int:
        self._sinkronkan_reset_harian()
        val = int(self.settings.value(_KEY_PAKAI, 0, type=int) or 0)
        return max(0, val)

    def sisa_kuota(self) -> int:
        if self.is_pro():
            return -1
        return max(0, self.batas_gratis - self.jumlah_terpakai())

    def boleh_jalankan(self) -> bool:
        return self.is_pro() or self.sisa_kuota() > 0

    def cek_batas_dataset(self, jumlah_app: int, jumlah_gardu: int) -> Tuple[bool, str]:
        if self.is_pro():
            return True, ""
        if jumlah_app > self.batas_app_gratis or jumlah_gardu > self.batas_gardu_gratis:
            return False, (
                f"Dataset skala besar ({jumlah_app} APP, {jumlah_gardu} Gardu) melebihi batas paket gratis "
                f"(maks {self.batas_app_gratis} APP / {self.batas_gardu_gratis} Gardu). "
                "Silakan Upgrade Pro untuk memproses data master penuh."
            )
        return True, ""

    def catat_pemakaian(self) -> int:
        if self.is_pro():
            return -1
        self._sinkronkan_reset_harian()
        baru = min(self.batas_gratis, self.jumlah_terpakai() + 1)
        self.settings.setValue(_KEY_PAKAI, baru)
        self.settings.setValue(_KEY_TANGGAL, self._hari_ini())
        return self.sisa_kuota()

    def aktivasi_lisensi(self, kode: str) -> Tuple[bool, str]:
        dev_ini = self.id_perangkat()
        valid, info = validasi_kode_lisensi(kode, device_id=dev_ini)
        if not valid:
            return False, info
        self.settings.setValue(_KEY_PRO, True)
        self.settings.setValue(_KEY_KODE, (kode or "").strip().upper())
        self.settings.setValue(_KEY_PEMILIK, info)
        self.settings.setValue(_KEY_DEVICE, dev_ini)
        return True, f"Lisensi Pro berhasil diaktifkan atas nama '{info}' untuk perangkat {dev_ini}."

    def reset_kuota_untuk_uji(self) -> None:
        self.settings.setValue(_KEY_PAKAI, 0)
        self.settings.setValue(_KEY_TANGGAL, self._hari_ini())
        self.settings.setValue(_KEY_PRO, False)
        self.settings.setValue(_KEY_DEVICE, "")
        self.settings.setValue(_KEY_KODE, "")
        self.settings.setValue(_KEY_PEMILIK, "")
