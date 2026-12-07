"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

interface CheckoutResponse {
  ok: boolean;
  orderId?: string;
  deviceId?: string;
  redirectUrl?: string;
  finishUrl?: string;
  message?: string;
}

function cleanDeviceInput(raw: string): string {
  return raw.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 8);
}

export function CheckoutLauncher() {
  const searchParams = useSearchParams();
  const deviceParam = searchParams.get("device");

  const [deviceId, setDeviceId] = useState("");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (deviceParam) {
      setDeviceId(cleanDeviceInput(deviceParam));
    }
  }, [deviceParam]);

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

  return (
    <>
      <section className="section-head" aria-labelledby="judul-bayar">
        <div className="status-pill is-sandbox">Midtrans Snap API (Sandbox)</div>
        <h1 id="judul-bayar">Upgrade ke Lisensi GeoConnect-AI Pro</h1>
        <p className="section-desc">
          Sesi pembayaran dibuat langsung oleh backend melalui <code>POST /api/midtrans/checkout</code>. Setelah pembayaran di Midtrans Sandbox selesai, browser otomatis diarahkan ke halaman penerbitan kode lisensi untuk perangkat ini.
        </p>
      </section>

      <div className="api-grid">
        <div className="panel-card">
          <h2 className="panel-title">Konfirmasi Perangkat &amp; Checkout</h2>
          <p className="panel-subtitle">
            Kode lisensi terbit hanya berlaku pada 1 ID perangkat yang Anda daftarkan di bawah ini.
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
              Anda tidak perlu mentransfer uang sungguhan di mode Sandbox. Setelah bayar, sistem otomatis kembali ke <code>/sukses-bayar</code>.
            </div>
          )}
        </div>

        <aside className="panel-surface" aria-label="Rincian pesanan lisensi">
          <h2 className="panel-title">Rincian Pesanan</h2>
          <p className="panel-subtitle">Parameter transaksi yang dikirim ke Midtrans Snap.</p>

          <ul className="summary-list">
            <li className="summary-row">
              <span className="summary-key">Paket</span>
              <span className="summary-val">GeoConnect-AI Pro (Unlimited)</span>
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
              <span className="summary-key">Tujuan Redirect</span>
              <span className="summary-val">/sukses-bayar</span>
            </li>
          </ul>

          <h3 className="panel-title">Metode Uji Coba Midtrans</h3>
          <ol className="plan-list">
            <li>Pilih <strong>Virtual Account</strong> (BCA/BNI/BRI), <strong>QRIS</strong>, atau <strong>GoPay</strong> di halaman Snap.</li>
            <li>Selesaikan simulasi lewat Midtrans Sandbox Simulator.</li>
            <li>Klik tombol kembali atau tunggu pengalihan otomatis ke halaman kode lisensi.</li>
          </ol>
        </aside>
      </div>
    </>
  );
}
