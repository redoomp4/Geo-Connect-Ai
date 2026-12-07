"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { Reveal } from "@/components/Reveal";

interface CheckoutResponse {
  ok: boolean;
  orderId?: string;
  deviceId?: string;
  redirectUrl?: string;
  finishUrl?: string;
  message?: string;
}

interface GenerateResponse {
  ok: boolean;
  code?: string;
  deviceId?: string;
  nonce?: string;
  mode?: string;
  message?: string;
}

function cleanDeviceInput(raw: string | null): string {
  return String(raw ?? "")
    .toUpperCase()
    .replace(/[^A-Z0-9]/g, "")
    .slice(0, 8);
}

export function CheckoutLauncher() {
  const searchParams = useSearchParams();
  const deviceParam = searchParams.get("device");
  const srcParam = searchParams.get("src");
  const sigParam = searchParams.get("sig");
  const orderIdParam = searchParams.get("order_id");
  const trxStatusParam = searchParams.get("transaction_status");
  const statusCodeParam = searchParams.get("status_code");

  const deviceId = cleanDeviceInput(deviceParam);
  const trxNormalized = (trxStatusParam ?? "").toLowerCase();
  const isPaidCallback =
    Boolean(orderIdParam) &&
    Boolean(sigParam) &&
    deviceId.length >= 4 &&
    (trxNormalized === "settlement" || trxNormalized === "capture" || statusCodeParam === "200");

  const isFromQgis = srcParam === "qgis" && deviceId.length >= 4;

  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [issuedCode, setIssuedCode] = useState("");
  const [issuedMeta, setIssuedMeta] = useState("");
  const [copyMsg, setCopyMsg] = useState<string | null>(null);
  const autoIssuedRef = useRef(false);

  const requestLicenseOnPaid = useCallback(async () => {
    if (!orderIdParam || !sigParam || deviceId.length < 4) {
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetch("/api/license/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          deviceId,
          orderId: orderIdParam,
          sig: sigParam,
          mode: "SBX",
        }),
      });
      const data = (await res.json()) as GenerateResponse;
      if (!res.ok || !data.ok || !data.code) {
        setErrorMsg(
          data.message ||
            "Pembayaran belum terverifikasi lunas di Midtrans. Selesaikan pembayaran terlebih dahulu."
        );
        return;
      }
      setIssuedCode(data.code);
      setIssuedMeta(
        `Terikat pada perangkat ${data.deviceId} dengan token acak ${data.nonce}. Kode ini ditolak di perangkat lain.`
      );
    } catch {
      setErrorMsg("Koneksi ke server terputus saat memverifikasi pembayaran Midtrans.");
    } finally {
      setLoading(false);
    }
  }, [deviceId, orderIdParam, sigParam]);

  useEffect(() => {
    if (isPaidCallback && !autoIssuedRef.current) {
      autoIssuedRef.current = true;
      void requestLicenseOnPaid();
    }
  }, [isPaidCallback, requestLicenseOnPaid]);

  async function handleCheckout(event: React.FormEvent) {
    event.preventDefault();
    if (!isFromQgis) {
      setErrorMsg("Halaman ini hanya dapat dijalankan dari tombol Bayar di plugin QGIS.");
      return;
    }

    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetch("/api/midtrans/checkout", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ deviceId, source: "qgis" }),
      });
      const data = (await res.json()) as CheckoutResponse;
      if (!res.ok || !data.ok || !data.redirectUrl) {
        setErrorMsg(data.message || "Gagal membuat sesi transaksi Midtrans Snap.");
        setLoading(false);
        return;
      }

      window.location.href = data.redirectUrl;
    } catch {
      setErrorMsg("Gagal terhubung ke endpoint /api/midtrans/checkout. Periksa koneksi lalu coba lagi.");
      setLoading(false);
    }
  }

  async function handleCopyCode() {
    if (!issuedCode) {
      return;
    }
    try {
      await navigator.clipboard.writeText(issuedCode);
      setCopyMsg(`Kode ${issuedCode} berhasil disalin. Tempel di kolom Kode Lisensi pada plugin QGIS.`);
    } catch {
      setCopyMsg("Salin kode secara manual dari kotak hasil di atas.");
    }
  }

  /* 1. Tampilan Penerbitan Kode HANYA setelah Midtrans callback membawa order_id & sig terverifikasi */
  if (isPaidCallback) {
    return (
      <Reveal>
        <section className="section-head" aria-labelledby="judul-bayar-lunas">
          <div className={errorMsg ? "status-pill is-sandbox" : "status-pill is-paid"}>
            {errorMsg ? "Menunggu Verifikasi Pembayaran" : "Pembayaran Terverifikasi Lunas"}
          </div>
          <h1 id="judul-bayar-lunas">
            {errorMsg ? "Verifikasi Pembayaran Midtrans" : "Lisensi GeoConnect-AI Pro Siap Diaktifkan"}
          </h1>
          <p className="section-desc">
            Server memeriksa status lunas transaksi langsung ke API Midtrans sebelum menerbitkan kode lisensi untuk perangkat Anda.
          </p>
        </section>

        <div className="api-grid">
          <div className="panel-card">
            <h2 className="panel-title">Kode Lisensi Perangkat Anda</h2>
            <p className="panel-subtitle">
              Kode unik hanya diterbitkan bila transaksi Midtrans berstatus settlement/capture.
            </p>

            {errorMsg ? (
              <div className="status-banner is-error" role="status" aria-live="polite">
                {errorMsg}
              </div>
            ) : null}

            <div className="code-output-box">
              <span className="field-label">Kode Lisensi Pro</span>
              <div className="code-bar">
                <span className={issuedCode ? "code-text" : "code-text is-empty"}>
                  {loading
                    ? "Memverifikasi status ke Midtrans..."
                    : issuedCode || "Kode tidak diterbitkan karena pembayaran belum terverifikasi."}
                </span>
                <button
                  type="button"
                  className="btn-primary btn-compact"
                  disabled={!issuedCode}
                  onClick={handleCopyCode}
                >
                  Salin Kode
                </button>
              </div>
              {issuedMeta ? <p className="field-hint">{issuedMeta}</p> : null}
            </div>

            {copyMsg ? (
              <div className="status-banner is-ok" role="status" aria-live="polite">
                {copyMsg}
              </div>
            ) : null}

            <div className="action-row" style={{ marginTop: "20px" }}>
              {errorMsg ? (
                <button
                  type="button"
                  className="btn-primary"
                  disabled={loading}
                  onClick={() => void requestLicenseOnPaid()}
                >
                  {loading ? "Memeriksa..." : "Cek Ulang Status Pembayaran"}
                </button>
              ) : null}
              <Link className="btn-secondary" href="/">
                Kembali ke Beranda
              </Link>
            </div>
          </div>

          <aside className="panel-surface" aria-label="Ringkasan pembayaran dan aktivasi">
            <h2 className="panel-title">Ringkasan Transaksi</h2>
            <ul className="summary-list">
              <li className="summary-row">
                <span className="summary-key">ID Pesanan</span>
                <span className="summary-val">{orderIdParam}</span>
              </li>
              <li className="summary-row">
                <span className="summary-key">Status Callback</span>
                <span className="summary-val">{trxStatusParam || "200"}</span>
              </li>
              <li className="summary-row">
                <span className="summary-key">ID Perangkat</span>
                <span className="summary-val">{deviceId}</span>
              </li>
            </ul>

            <h3 className="panel-title">Langkah di QGIS</h3>
            <ol className="plan-list">
              <li>Klik <strong>Salin Kode</strong> pada kotak di sebelah.</li>
              <li>Kembali ke dialog GeoConnect-AI di QGIS dan tempel ke kolom <strong>Kode Lisensi</strong>.</li>
              <li>Klik <strong>Aktifkan Lisensi</strong> untuk membuka akses penuh tanpa batas.</li>
            </ol>
          </aside>
        </div>
      </Reveal>
    );
  }

  /* 2. Akses langsung dari browser tanpa tombol plugin QGIS ditolak secara bersih */
  if (!isFromQgis) {
    return (
      <Reveal>
        <section className="panel-card" aria-labelledby="judul-terbatas">
        <div className="status-pill is-sandbox">Akses Terbatas</div>
        <h1 id="judul-terbatas">Buka Pembayaran Langsung dari Plugin QGIS</h1>
        <p className="panel-subtitle">
          Halaman checkout dan penerbitan kode lisensi hanya dapat diakses melalui tombol <strong>Bayar via Midtrans</strong> di dalam plugin GeoConnect-AI pada QGIS, agar sesi pembayaran terikat langsung dengan ID perangkat Anda dan melewati verifikasi pembayaran Midtrans.
        </p>

        <ol className="plan-list" style={{ marginBottom: "22px" }}>
          <li>Pasang dan buka plugin <strong>GeoConnect-AI</strong> di QGIS 3 atau QGIS 4.</li>
          <li>Klik tombol <strong>Upgrade Pro</strong> atau <strong>Bayar via Midtrans</strong> di jendela plugin.</li>
          <li>Selesaikan pembayaran simulasi Midtrans Sandbox; kode lisensi otomatis terbit setelah lunas.</li>
        </ol>

        <div className="action-row">
          <Link className="btn-primary" href="/#pasang">
            Lihat Cara Pasang di QGIS
          </Link>
          <Link className="btn-secondary" href="/">
            Kembali ke Beranda
          </Link>
        </div>
        </section>
      </Reveal>
    );
  }

  /* 3. Tampilan Checkout ketika dibuka sah dari tombol plugin QGIS (?device=...&src=qgis) */
  return (
    <Reveal>
      <section className="section-head" aria-labelledby="judul-bayar">
        <div className="status-pill is-sandbox">Midtrans Snap API (Sandbox)</div>
        <h1 id="judul-bayar">Upgrade ke Lisensi GeoConnect-AI Pro</h1>
        <p className="section-desc">
          ID Perangkat dikirim otomatis dari plugin QGIS. Setelah pembayaran di Midtrans Sandbox lunas, server memverifikasi transaksi sebelum menampilkan kode lisensi Anda.
        </p>
      </section>

      <div className="api-grid">
        <div className="panel-card">
          <h2 className="panel-title">Konfirmasi Perangkat &amp; Checkout</h2>
          <p className="panel-subtitle">
            Lisensi berlaku permanen pada 1 ID perangkat yang terhubung di bawah ini (bukan langganan bulanan).
          </p>

          <form onSubmit={handleCheckout}>
            <div className="field-group">
              <label className="field-label" htmlFor="checkoutDeviceId">
                ID Perangkat QGIS Terdaftar
              </label>
              <input
                id="checkoutDeviceId"
                className="text-input is-uppercase"
                type="text"
                readOnly
                value={deviceId}
              />
              <p className="field-hint">
                ID Perangkat dikunci langsung dari sesi QGIS Anda untuk mencegah penyalahgunaan.
              </p>
            </div>

            <div className="action-row">
              <button className="btn-primary" type="submit" disabled={loading}>
                {loading ? "Menyiapkan Midtrans Snap..." : "Lanjut ke Midtrans Sandbox"}
              </button>
              <Link className="btn-secondary" href="/">
                Kembali ke Beranda
              </Link>
            </div>
          </form>

          {errorMsg ? (
            <div className="status-banner is-error" role="status" aria-live="polite">
              {errorMsg}
            </div>
          ) : (
            <div className="status-banner is-info">
              Di mode Sandbox tidak ada penarikan uang sungguhan. Setelah simulasi bayar lunas, Anda otomatis kembali ke halaman ini untuk menerima kode lisensi.
            </div>
          )}
        </div>

        <aside className="panel-surface" aria-label="Rincian pesanan lisensi">
          <h2 className="panel-title">Rincian Pesanan</h2>
          <p className="panel-subtitle">Detail paket lisensi 1 perangkat GeoConnect-AI Pro.</p>

          <ul className="summary-list">
            <li className="summary-row">
              <span className="summary-key">Paket</span>
              <span className="summary-val">GeoConnect-AI Pro (Sekali Bayar)</span>
            </li>
            <li className="summary-row">
              <span className="summary-key">Nominal Simulasi</span>
              <span className="summary-val">Rp 50.000 (Sandbox)</span>
            </li>
            <li className="summary-row">
              <span className="summary-key">ID Perangkat</span>
              <span className="summary-val">{deviceId}</span>
            </li>
            <li className="summary-row">
              <span className="summary-key">Cakupan</span>
              <span className="summary-val">1 Perangkat Terdaftar</span>
            </li>
          </ul>

          <h3 className="panel-title">Metode Uji Coba Midtrans</h3>
          <ol className="plan-list">
            <li>Pilih <strong>Virtual Account</strong> (BCA/BNI/BRI), <strong>QRIS</strong>, atau <strong>GoPay</strong> di halaman Snap.</li>
            <li>Selesaikan simulasi lewat Midtrans Sandbox Simulator.</li>
            <li>Tunggu pengalihan otomatis kembali ke halaman ini setelah lunas untuk menyalin kode lisensi.</li>
          </ol>
        </aside>
      </div>
    </Reveal>
  );
}
