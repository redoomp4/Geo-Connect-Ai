import { NextRequest, NextResponse } from "next/server";
import { verifyDeviceLicense } from "@/lib/license";

interface VerifyBody {
  code?: string;
  deviceId?: string;
}

export async function POST(req: NextRequest) {
  let body: VerifyBody;
  try {
    body = (await req.json()) as VerifyBody;
  } catch {
    return NextResponse.json(
      { valid: false, message: "Body permintaan harus berupa JSON yang valid." },
      { status: 400 }
    );
  }

  const result = verifyDeviceLicense(body.code ?? "", body.deviceId ?? "");
  return NextResponse.json(result, { status: result.valid ? 200 : 422 });
}
