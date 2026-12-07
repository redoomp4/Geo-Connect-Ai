import { NextRequest, NextResponse } from "next/server";
import { normalizeDeviceId } from "@/lib/license";
import { createMidtransSnapTransaction } from "@/lib/midtrans";

interface CheckoutBody {
  deviceId?: string;
}

const LICENSE_PRICE_IDR = 50000;

export async function POST(req: NextRequest) {
  let body: CheckoutBody = {};
  try {
    body = (await req.json()) as CheckoutBody;
  } catch {
    return NextResponse.json(
      { ok: false, message: "Body permintaan harus berupa JSON yang valid." },
      { status: 400 }
    );
  }

  const deviceId = normalizeDeviceId(body.deviceId);
  if (deviceId.length < 4) {
    return NextResponse.json(
      {
        ok: false,
        message: "Masukkan ID Perangkat minimal 4 karakter sebelum lanjut ke pembayaran Midtrans.",
      },
      { status: 400 }
    );
  }

  const baseOrigin = (process.env.NEXT_PUBLIC_APP_URL || req.nextUrl.origin).replace(/\/$/, "");
  const finishUrl = `${baseOrigin}/sukses-bayar?device=${encodeURIComponent(deviceId)}`;
  const orderId = `GC-${deviceId}-${Date.now()}`;

  try {
    const snap = await createMidtransSnapTransaction(
      {
        orderId,
        grossAmount: LICENSE_PRICE_IDR,
        deviceId,
        finishUrl,
      },
      process.env.MIDTRANS_SERVER_KEY ?? ""
    );

    if (!snap.ok || !snap.redirectUrl) {
      const statusCode = snap.errorMessage?.includes("belum dikonfigurasi") ? 503 : 502;
      return NextResponse.json(
        {
          ok: false,
          message: snap.errorMessage || "Gagal membuat sesi transaksi Midtrans Snap.",
        },
        { status: statusCode }
      );
    }

    return NextResponse.json({
      ok: true,
      orderId,
      deviceId,
      token: snap.token,
      redirectUrl: snap.redirectUrl,
      finishUrl,
    });
  } catch (err) {
    const message = err instanceof Error ? err.message : "Gagal menghubungi Midtrans Snap API.";
    return NextResponse.json({ ok: false, message }, { status: 502 });
  }
}
