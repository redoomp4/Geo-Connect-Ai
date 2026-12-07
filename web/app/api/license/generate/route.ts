import { NextRequest, NextResponse } from "next/server";
import {
  generateDeviceLicense,
  normalizeDeviceId,
  verifyCheckoutToken,
  type LicenseMode,
} from "@/lib/license";
import { fetchMidtransOrderStatus } from "@/lib/midtrans";

interface GenerateBody {
  deviceId?: string;
  orderId?: string;
  sig?: string;
  mode?: string;
}

export async function POST(req: NextRequest) {
  let body: GenerateBody;
  try {
    body = (await req.json()) as GenerateBody;
  } catch {
    return NextResponse.json(
      { ok: false, message: "Body permintaan harus berupa JSON yang valid." },
      { status: 400 }
    );
  }

  const deviceId = normalizeDeviceId(body.deviceId);
  const orderId = String(body.orderId ?? "").trim();
  const sig = String(body.sig ?? "").trim();

  if (deviceId.length < 4 || !orderId || !sig) {
    return NextResponse.json(
      {
        ok: false,
        message: "Akses ditolak. Kode lisensi hanya diterbitkan setelah checkout dari QGIS dan pembayaran Midtrans selesai.",
      },
      { status: 403 }
    );
  }

  if (!verifyCheckoutToken(orderId, deviceId, sig)) {
    return NextResponse.json(
      {
        ok: false,
        message: "Token otorisasi pembayaran tidak valid atau telah diubah.",
      },
      { status: 403 }
    );
  }

  try {
    const midtransStatus = await fetchMidtransOrderStatus(
      orderId,
      process.env.MIDTRANS_SERVER_KEY ?? ""
    );
    if (!midtransStatus.paid) {
      return NextResponse.json(
        {
          ok: false,
          message: midtransStatus.reason || "Pembayaran Midtrans belum berstatus lunas.",
          transactionStatus: midtransStatus.transactionStatus,
        },
        { status: 402 }
      );
    }
  } catch {
    return NextResponse.json(
      {
        ok: false,
        message: "Gagal memverifikasi status pembayaran ke server Midtrans.",
      },
      { status: 502 }
    );
  }

  const requestedMode: LicenseMode =
    String(body.mode ?? "SBX").toUpperCase() === "PRO" && Boolean(process.env.GEOCONNECT_LICENSE_SECRET)
      ? "PRO"
      : "SBX";

  try {
    const result = generateDeviceLicense(deviceId, { mode: requestedMode });
    return NextResponse.json({
      ok: true,
      code: result.code,
      deviceId: result.deviceId,
      nonce: result.nonce,
      mode: result.mode,
      orderId,
      issuedAt: new Date().toISOString(),
    });
  } catch (err) {
    const message = err instanceof Error ? err.message : "Gagal menerbitkan kode lisensi.";
    return NextResponse.json({ ok: false, message }, { status: 400 });
  }
}
