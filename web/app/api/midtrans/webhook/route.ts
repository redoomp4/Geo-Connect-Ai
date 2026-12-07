import { NextRequest, NextResponse } from "next/server";
import { verifyMidtransWebhook, type MidtransWebhookPayload } from "@/lib/midtrans";

export async function POST(req: NextRequest) {
  let payload: MidtransWebhookPayload;
  try {
    payload = (await req.json()) as MidtransWebhookPayload;
  } catch {
    return NextResponse.json(
      { ok: false, message: "Payload JSON webhook tidak valid." },
      { status: 400 }
    );
  }

  const serverKey = process.env.MIDTRANS_SERVER_KEY ?? "";
  const check = verifyMidtransWebhook(payload, serverKey);
  if (!check.valid) {
    const status = check.reason?.includes("belum dikonfigurasi") ? 503 : 401;
    return NextResponse.json({ ok: false, message: check.reason }, { status });
  }

  return NextResponse.json({
    ok: true,
    orderId: check.orderId,
    transactionStatus: check.transactionStatus,
    mappedStatus: check.mappedStatus,
    paymentType: check.paymentType ?? null,
    verifiedAt: new Date().toISOString(),
  });
}
