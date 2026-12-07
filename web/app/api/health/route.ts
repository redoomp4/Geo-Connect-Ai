import { NextResponse } from "next/server";

export async function GET() {
  return NextResponse.json({
    ok: true,
    service: "geoconnect-ai-web",
    version: "0.5.0",
    features: ["device-bound-license", "hmac-sha256", "midtrans-webhook-sha512"],
    timestamp: new Date().toISOString(),
  });
}
