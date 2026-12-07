"use client";

import { useState } from "react";

interface VerifyResponse {
  valid: boolean;
  message: string;
  mode?: string;
  owner?: string;
  deviceId?: string;
}

export function LicenseVerifier() {
  const [code, setCode] = useState("");
  const [deviceId, setDeviceId] = useState("A1B2C3D4");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<VerifyResponse | null>(null);

  async function handleVerify(event: React.FormEvent) {
    event.preventDefault();
    setLoading(true);
    try {
      const res = await fetch("/api/license/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code, deviceId }),
      });
      const data = (await res.json()) as VerifyResponse;
      setResult(data);
    } catch {
      setResult({
        valid: false,
        message: "Gagal menghubungi endpoint /api/license/verify.",
      });
    } finally {
      setLoading(false);
    }
  }

  async function handleQuickSample() {
    setLoading(true);
    try {
      const genRes = await fetch("/api/license/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ deviceId: "A1B2C3D4", mode: "SBX" }),
      });
      const genData = (await genRes.json()) as { ok: boolean; code?: string };
      if (!genRes.ok || !genData.ok || !genData.code) {
        setResult({ valid: false, message: "Gagal membuat contoh kode uji." });
        return;
      }
      setCode(genData.code);
      setDeviceId("A1B2C3D4");
      const verRes = await fetch("/api/license/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: genData.code, deviceId: "A1B2C3D4" }),
      });
      const verData = (await verRes.json()) as VerifyResponse;
      setResult(verData);
    } catch {
      setResult({ valid: false, message: "Gagal menguji endpoint API." });
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="panel-card">
      <h3 className="panel-title">Uji Verifikasi Lisensi 1 Perangkat (Live API)</h3>
      <p className="panel-subtitle">
        Kirim permintaan langsung ke <code>POST /api/license/verify</code> untuk melihat bagaimana kode diterima pada ID perangkat pemilik dan ditolak pada perangkat lain.
      </p>

      <form onSubmit={handleVerify}>
        <div className="field-group">
          <label className="field-label" htmlFor="verifyCode">
            Kode Lisensi
          </label>
          <input
            id="verifyCode"
            className="text-input is-uppercase"
            type="text"
            placeholder="Contoh: GC-SBX-A1B2C3D4-9F2A-EE0388"
            value={code}
            onChange={(e) => setCode(e.target.value.toUpperCase())}
          />
        </div>

        <div className="field-group">
          <label className="field-label" htmlFor="verifyDevice">
            ID Perangkat Target (8 karakter)
          </label>
          <input
            id="verifyDevice"
            className="text-input is-uppercase"
            type="text"
            maxLength={8}
            placeholder="A1B2C3D4"
            value={deviceId}
            onChange={(e) =>
              setDeviceId(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 8))
            }
          />
          <p className="field-hint">
            Ubah ID Perangkat ke nilai lain (misalnya <code>FFFF0000</code>) setelah membuat kode uji untuk memverifikasi penguncian 1 perangkat.
          </p>
        </div>

        <div className="action-row">
          <button className="btn-dark" type="submit" disabled={loading}>
            {loading ? "Memeriksa..." : "Verifikasi via API"}
          </button>
          <button
            className="btn-secondary"
            type="button"
            disabled={loading}
            onClick={handleQuickSample}
          >
            Buat &amp; Uji Kode Dinamis
          </button>
        </div>
      </form>

      {result ? (
        <div
          className={`status-banner ${result.valid ? "is-ok" : "is-error"}`}
          role="status"
          aria-live="polite"
        >
          <strong>{result.valid ? "Valid" : "Ditolak"}:</strong> {result.message}
        </div>
      ) : (
        <div className="status-banner is-info">
          Belum ada pengujian dijalankan. Klik <strong>Buat &amp; Uji Kode Dinamis</strong> untuk mencoba alur API lengkap.
        </div>
      )}
    </div>
  );
}
