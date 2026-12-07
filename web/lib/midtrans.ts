import crypto from "node:crypto";

export interface MidtransWebhookPayload {
  order_id?: string;
  status_code?: string;
  gross_amount?: string;
  signature_key?: string;
  transaction_status?: string;
  payment_type?: string;
  fraud_status?: string;
}

export type MappedPaymentStatus = "paid" | "pending" | "failed";

export interface MidtransVerificationResult {
  valid: boolean;
  reason?: string;
  orderId?: string;
  transactionStatus?: string;
  mappedStatus?: MappedPaymentStatus;
  paymentType?: string;
}

/**
 * Menghitung signature_key Midtrans resmi:
 * SHA512(order_id + status_code + gross_amount + ServerKey).
 */
export function computeMidtransSignature(
  orderId: string,
  statusCode: string,
  grossAmount: string,
  serverKey: string
): string {
  return crypto
    .createHash("sha512")
    .update(`${orderId}${statusCode}${grossAmount}${serverKey}`, "utf8")
    .digest("hex");
}

export function mapMidtransStatus(
  transactionStatus: string,
  fraudStatus?: string
): MappedPaymentStatus {
  const status = transactionStatus.toLowerCase();
  if (status === "settlement") {
    return "paid";
  }
  if (status === "capture") {
    return (fraudStatus ?? "").toLowerCase() === "challenge" ? "pending" : "paid";
  }
  if (status === "pending") {
    return "pending";
  }
  return "failed";
}

export function verifyMidtransWebhook(
  payload: MidtransWebhookPayload,
  serverKey: string
): MidtransVerificationResult {
  const cleanKey = (serverKey ?? "").trim();
  if (!cleanKey || cleanKey.startsWith("GANTI_DENGAN_")) {
    return {
      valid: false,
      reason: "MIDTRANS_SERVER_KEY belum dikonfigurasi di environment server.",
    };
  }

  const orderId = String(payload.order_id ?? "").trim();
  const statusCode = String(payload.status_code ?? "").trim();
  const grossAmount = String(payload.gross_amount ?? "").trim();
  const signatureKey = String(payload.signature_key ?? "").trim().toLowerCase();
  const transactionStatus = String(payload.transaction_status ?? "").trim();

  if (!orderId || !statusCode || !grossAmount || !signatureKey || !transactionStatus) {
    return {
      valid: false,
      reason: "Field wajib webhook Midtrans (order_id, status_code, gross_amount, signature_key, transaction_status) tidak lengkap.",
    };
  }

  const expected = computeMidtransSignature(orderId, statusCode, grossAmount, cleanKey).toLowerCase();
  const bufIn = Buffer.from(signatureKey, "utf8");
  const bufEx = Buffer.from(expected, "utf8");

  if (bufIn.length !== bufEx.length || !crypto.timingSafeEqual(bufIn, bufEx)) {
    return {
      valid: false,
      reason: "Signature SHA-512 webhook Midtrans tidak cocok.",
    };
  }

  return {
    valid: true,
    orderId,
    transactionStatus,
    mappedStatus: mapMidtransStatus(transactionStatus, payload.fraud_status),
    paymentType: payload.payment_type ? String(payload.payment_type) : undefined,
  };
}
