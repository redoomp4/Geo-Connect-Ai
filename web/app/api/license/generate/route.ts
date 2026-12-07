import { NextRequest, NextResponse } from "next/server";
import { generateDeviceLicense, type LicenseMode } from "@/lib/license";

interface GenerateBody {
  deviceId?: string;
  orderId?: string;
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

  const requestedMode: LicenseMode =
    String(body.mode ?? "SBX").toUpperCase() === "PRO" && Boolean(process.env.GEOCONNECT_LICENSE_SECRET)
      ? "PRO"
      : "SBX";

  try {
    const result = generateDeviceLicense(body.deviceId ?? "", { mode: requestedMode });
    return NextResponse.json({
      ok: true,
      code: result.code,
      deviceId: result.deviceId,
      nonce: result.nonce,
      mode: result.mode,
      orderId: body.orderId?.trim() || "SANDBOX-DIRECT",
      issuedAt: new Date().toISOString(),
    });
  } catch (err) {
    const message = err instanceof Error ? err.message : "Gagal menerbitkan kode lisensi.";
    return NextResponse.json({ ok: false, message }, { status: 400 });
  }
}
