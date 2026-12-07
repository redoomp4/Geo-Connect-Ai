"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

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

function cleanDeviceInput(raw: string): string {
  return raw.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 8);
}

export function CheckoutLauncher() {
  const searchParams = useSearchParams();
  const deviceParam = searchParams.get("device");
  const orderIdParam = searchParams.get("order_id");
  const trxStatusParam = searchParams.get("transaction_status");
  const statusCodeParam = searchParams.get("status_code");

  const trxNormalized = (trxStatusParam ?? "").toLowerCase();
  const isPaid =
    trxNormalized === "settlement" || trxNormalized === "capture" || statusCodeParam === "200";

  const [deviceId, setDeviceId] = useState("");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [issuedCode, setIssuedCode] = useState("");
  const [issuedMeta, setIssuedMeta] = useState("");
  const [copyMsg, setCopyMsg] = useState<string | null>(null);
  const autoIssuedRef = useRef(false);

  const requestLicenseOnPaid = useCallback(
    async (targetDevice: string) => {
      setLoading(true);
      setErrorMsg(null);
      try {
        const res = await fetch("/api/license/generate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            deviceId: targetDevice,
            orderId: orderIdParam ?? undefined,
            mode: "SBX",
          }),
        });
        const data = (await res.json()) as GenerateResponse;
        if (!res.ok || !data.ok || !data.code) {
          setErrorMsg(data.message || "Gagal menerbitkan kode lisensi dari server.");
          return;
        }
        setIssuedCode(data.code);
        setIssuedMeta(
          `Terikat pada perangkat ${data.deviceId} dengan token acak ${data.nonce}. Kode ini ditolak di perangkat lain.`
        );
      } catch {
        setErrorMsg("Koneksi ke server terputus saat menerbitkan kode lisensi.");
      } finally {
        setLoading(false);
      }
    },
    [orderIdParam]
  );

  useEffect(() => {
    if (!deviceParam) {
      return;
    }
    const cleaned = cleanDeviceInput(deviceParam);
    setDeviceId(cleaned);
    if (isPaid && cleaned.length >= 4 && !autoIssuedRef.current) {
      autoIssuedRef.current = true;
      void requestLicenseOnPaid(cleaned);
    }
  }, [deviceParam, isPaid, requestLicenseOnPaid]);

  async function handleCheckout(event: React.FormEvent) {
    event.preventDefault();
    const cleaned = cleanDeviceInput(deviceId);
    setDeviceId(cleaned);

    if (cleaned.length < 4) {
      setErrorMsg("Masukkan ID Perangkat minimal 4 karakter dari plugin QGIS (contoh: A1B2C3D4).");
      return;
    }

    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetch("/api/midtrans/checkout", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ deviceId: cleaned }),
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

  if (isPaid) {
    return (
      <>
        <section className="section-head" aria-labelledby="judul-bayar-lunas">
          <div className="status-pill is-paid">Pembayaran Sandbox Lunas</div>
          <h1 id="judul-bayar-lunas">Lisensi GeoConnect-AI Pro Siap Diaktifkan</h1>
          <p className="section-desc">
            Pembayaran melalui Midtrans Sandbox berhasil diverifikasi. Salin kode lisensi di bawah dan tempel pada plugin GeoConnect-AI di QGIS.
          </p>
        </section>

        <div className="api-grid">
          <div className="panel-card">
            <h2 className="panel-title">Kode Lisensi Perangkat Anda</h2>
            <p className="panel-subtitle">
              Kode dibuat otomatis berdasarkan ID Perangkat dari sesi pembayaran Midtrans Anda.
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
                    ? "Menerbitkan kode lisensi..."
                    : issuedCode || "Masukkan ID Perangkat melalui alur pembayaran dari QGIS."}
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
                <span className="summary-val">{orderIdParam || "Midtrans Sandbox"}</span>
              </li>
              <li className="summary-row">
                <span className="summary-key">Status Bayar</span>
                <span className="summary-val">{trxStatusParam || "Lunas (200)"}</span>
              </li>
              <li className="summary-row">
                <span className="summary-key">ID Perangkat</span>
                <span className="summary-val">{deviceId || "-"}</span>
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
      </>
    );
  }

  return (
    <>
      <section className="section-head" aria-labelledby="judul-bayar">
        <div className="status-pill is-sandbox">Midtrans Snap API (Sandbox)</div>
        <h1 id="judul-bayar">Upgrade ke Lisensi GeoConnect-AI Pro</h1>
        <p className="section-desc">
          Setelah pembayaran di Midtrans Sandbox selesai, browser otomatis kembali ke halaman ini untuk menampilkan kode lisensi perangkat Anda.
        </p>
      </section>

      <div className="api-grid">
        <div className="panel-card">
          <h2 className="panel-title">Konfirmasi Perangkat &amp; Checkout</h2>
          <p className="panel-subtitle">
            Lisensi berlaku permanen pada 1 ID perangkat yang didaftarkan (bukan langganan bulanan).
          </p>

          <form onSubmit={handleCheckout}>
            <div className="field-group">
              <label className="field-label" htmlFor="checkoutDeviceId">
                ID Perangkat QGIS (8 karakter)
              </label>
              <input
                id="checkoutDeviceId"
                className="text-input is-uppercase"
                type="text"
                maxLength={8}
                autoComplete="off"
                spellCheck={false}
                placeholder="Contoh: A1B2C3D4"
                value={deviceId}
                onChange={(e) => {
                  setDeviceId(cleanDeviceInput(e.target.value));
                  if (errorMsg) {
                    setErrorMsg(null);
                  }
                }}
              />
              <p className="field-hint">
                Jika Anda membuka halaman ini dari tombol Bayar di QGIS, ID Perangkat terisi otomatis.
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
              <span className="summary-val">{deviceId || "Belum diisi"}</span>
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
            <li>Tunggu pengalihan otomatis kembali ke halaman ini untuk menyalin kode lisensi.</li>
          </ol>
        </aside>
      </div>
    </>
  );
}
