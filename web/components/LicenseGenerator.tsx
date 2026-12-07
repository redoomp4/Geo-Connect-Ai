"use client";

import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

interface GenerateResponse {
  ok: boolean;
  code?: string;
  deviceId?: string;
  nonce?: string;
  mode?: string;
  orderId?: string;
  message?: string;
}

function cleanDeviceInput(raw: string): string {
  return raw.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 8);
}

export function LicenseGenerator() {
  const searchParams = useSearchParams();
  const orderIdParam = searchParams.get("order_id");
  const trxStatusParam = searchParams.get("transaction_status");
  const statusCodeParam = searchParams.get("status_code");
  const deviceParam = searchParams.get("device");

  const [deviceId, setDeviceId] = useState("");
  const [issuedCode, setIssuedCode] = useState("");
  const [issuedMeta, setIssuedMeta] = useState(
    "Format kode: GC-SBX-[ID PERANGKAT]-[TOKEN ACAK]-[CHECKSUM]."
  );
  const [loading, setLoading] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const autoIssuedRef = useRef(false);

  const trxNormalized = (trxStatusParam ?? "").toLowerCase();
  const isPaid =
    trxNormalized === "settlement" || trxNormalized === "capture" || statusCodeParam === "200";

  const requestLicenseCode = useCallback(
    async (targetDevice: string) => {
      setLoading(true);
      setFeedback(null);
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
          setFeedback({
            kind: "error",
            text: data.message || "Gagal menerbitkan kode lisensi dari server.",
          });
          return;
        }

        setIssuedCode(data.code);
        setIssuedMeta(
          `Terikat ke perangkat ${data.deviceId} dengan token acak ${data.nonce}. Kode ini ditolak di perangkat lain.`
        );
        setFeedback({
          kind: "ok",
          text: `Kode lisensi baru (${data.mode}) berhasil diterbitkan otomatis untuk perangkat ${data.deviceId}.`,
        });
      } catch {
        setFeedback({
          kind: "error",
          text: "Koneksi ke /api/license/generate terputus. Coba ulangi beberapa saat lagi.",
        });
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
      void requestLicenseCode(cleaned);
    }
  }, [deviceParam, isPaid, requestLicenseCode]);

  const orderLabel = orderIdParam || "Mode Sandbox Langsung";
  const statusLabel = trxStatusParam
    ? isPaid
      ? `Berhasil (${trxStatusParam})`
      : trxStatusParam
    : statusCodeParam === "200"
      ? "Berhasil (status_code=200)"
      : "Menunggu parameter Midtrans";

  async function handleGenerate(event: React.FormEvent) {
    event.preventDefault();
    const cleaned = cleanDeviceInput(deviceId);
    setDeviceId(cleaned);

    if (cleaned.length < 4) {
      setFeedback({
        kind: "error",
        text: "Masukkan ID Perangkat minimal 4 karakter dari plugin QGIS (contoh: A1B2C3D4).",
      });
      return;
    }

    await requestLicenseCode(cleaned);
  }

  async function handleCopy() {
    if (!issuedCode) {
      return;
    }
    try {
      await navigator.clipboard.writeText(issuedCode);
      setFeedback({
        kind: "ok",
        text: `Kode ${issuedCode} berhasil disalin. Tempel di kolom Kode Lisensi pada plugin QGIS.`,
      });
    } catch {
      setFeedback({
        kind: "error",
        text: "Browser menolak akses clipboard otomatis. Salin kode secara manual dari kotak hasil.",
      });
    }
  }

  return (
    <>
      <section className="section-head" aria-labelledby="judul-sukses">
        <div className={isPaid ? "status-pill is-paid" : "status-pill is-sandbox"}>
          {isPaid ? "Pembayaran Sandbox Lunas" : "Mode Sandbox"}
        </div>
        <h1 id="judul-sukses">Terbitkan Kode Lisensi Satu Perangkat</h1>
        <p className="section-desc">
          Masukkan ID Perangkat dari jendela lisensi GeoConnect-AI di QGIS. Endpoint backend{" "}
          <code>POST /api/license/generate</code> membuat token acak baru yang berbeda tiap transaksi dan hanya valid untuk perangkat tersebut.
        </p>
      </section>

      <div className="api-grid">
        <div className="panel-card">
          <h2 className="panel-title">Buat Kode Lisensi Baru</h2>
          <p className="panel-subtitle">
            Kode diterbitkan di server Next.js dan diverifikasi secara lokal maupun via API untuk 1 ID perangkat.
          </p>

          <form onSubmit={handleGenerate}>
            <div className="field-group">
              <label className="field-label" htmlFor="deviceId">
                ID Perangkat QGIS (8 karakter)
              </label>
              <div className="input-action-row">
                <input
                  id="deviceId"
                  className="text-input is-uppercase"
                  type="text"
                  maxLength={8}
                  autoComplete="off"
                  spellCheck={false}
                  placeholder="Contoh: A1B2C3D4"
                  value={deviceId}
                  onChange={(e) => {
                    setDeviceId(cleanDeviceInput(e.target.value));
                    if (feedback) {
                      setFeedback(null);
                    }
                  }}
                />
                <button className="btn-primary" type="submit" disabled={loading}>
                  {loading ? "Menerbitkan..." : "Buat Kode Lisensi"}
                </button>
              </div>
              <p className="field-hint">
                Salin ID Perangkat di plugin QGIS melalui tombol Upgrade Pro atau Kelola Lisensi.
              </p>
            </div>
          </form>

          {feedback ? (
            <div
              className={`status-banner ${feedback.kind === "error" ? "is-error" : "is-ok"}`}
              role="status"
              aria-live="polite"
            >
              {feedback.text}
            </div>
          ) : null}

          <div className="code-output-box">
            <span className="field-label">Kode Lisensi Terbit (Berubah Setiap Dibuat)</span>
            <div className="code-bar">
              <span className={issuedCode ? "code-text" : "code-text is-empty"}>
                {issuedCode || "Belum ada kode dibuat. Masukkan ID Perangkat lalu klik Buat Kode Lisensi."}
              </span>
              <button
                type="button"
                className="btn-secondary btn-compact"
                disabled={!issuedCode}
                onClick={handleCopy}
              >
                Salin Kode
              </button>
            </div>
            <p className="field-hint">{issuedMeta}</p>
          </div>
        </div>

        <aside className="panel-surface" aria-label="Ringkasan transaksi dan langkah aktivasi">
          <h2 className="panel-title">Ringkasan Transaksi &amp; Aktivasi</h2>
          <p className="panel-subtitle">
            Status dibaca langsung dari parameter redirect Midtrans pada URL browser.
          </p>

          <ul className="summary-list">
            <li className="summary-row">
              <span className="summary-key">Produk</span>
              <span className="summary-val">GeoConnect-AI Pro</span>
            </li>
            <li className="summary-row">
              <span className="summary-key">ID Pesanan</span>
              <span className="summary-val">{orderLabel}</span>
            </li>
            <li className="summary-row">
              <span className="summary-key">Status Bayar</span>
              <span className="summary-val">{statusLabel}</span>
            </li>
            <li className="summary-row">
              <span className="summary-key">Cakupan Lisensi</span>
              <span className="summary-val">1 Perangkat Terdaftar</span>
            </li>
          </ul>

          <h3 className="panel-title">Cara Aktivasi di QGIS</h3>
          <ol className="plan-list">
            <li>Buka dialog GeoConnect-AI di QGIS lalu klik <strong>Upgrade Pro</strong>.</li>
            <li>Klik <strong>Salin ID</strong> pada baris ID Perangkat, tempel di sebelah, lalu klik <strong>Buat Kode Lisensi</strong>.</li>
            <li>Klik <strong>Salin Kode</strong>, tempel di kolom Kode Lisensi QGIS, lalu klik <strong>Aktifkan Lisensi</strong>.</li>
          </ol>
        </aside>
      </div>
    </>
  );
}
