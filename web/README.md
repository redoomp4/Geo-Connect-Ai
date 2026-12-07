# GeoConnect-AI Web Portal & License API

Aplikasi web full-stack berbasis **Next.js (App Router) + TypeScript** untuk portal unduhan plugin QGIS GeoConnect-AI, penerbitan kode lisensi dinamis terikat 1 perangkat (`device-bound`), verifikasi lisensi, dan endpoint webhook Midtrans SHA-512.

## Endpoint API

| Method | Path | Fungsi |
|---|---|---|
| `GET` | `/api/health` | Status layanan backend |
| `POST` | `/api/license/generate` | Menerbitkan kode `GC-SBX-...` atau `GC-PRO-...` terikat 1 perangkat |
| `POST` | `/api/license/verify` | Memverifikasi checksum/HMAC dan kecocokan ID perangkat |
| `POST` | `/api/midtrans/webhook` | Validasi `signature_key` SHA-512 webhook Midtrans |

## Menjalankan Secara Lokal

```bash
cd web
cp .env.example .env.local
npm install
npm run dev
```

Buka `http://localhost:3000`. Halaman checkout & penerimaan kode lisensi Midtrans Sandbox berada di `/bayar`.

## Pengujian & Verifikasi Build

```bash
cd web
npm test
npm run typecheck
npm run build
```

## Deploy Gratis ke Vercel

1. Hubungkan repository GitHub ke Vercel dan atur **Root Directory** ke `web`.
2. Tambahkan Environment Variables di Vercel:
   - `GEOCONNECT_LICENSE_SECRET`
   - `MIDTRANS_SERVER_KEY` (opsional untuk webhook produksi/sandbox server-to-server)
   - `NEXT_PUBLIC_MIDTRANS_PAYMENT_URL`
3. Setelah deploy, pasang URL tujuan pada Dashboard Midtrans:
   - **Finish Redirect URL:** `https://<domain-vercel-anda>/bayar`
   - **Payment Notification URL (Webhook):** `https://<domain-vercel-anda>/api/midtrans/webhook`
