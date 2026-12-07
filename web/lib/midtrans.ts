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

export interface SnapCheckoutInput {
  orderId: string;
  grossAmount: number;
  deviceId: string;
  finishUrl: string;
}

export interface SnapTransactionPayload {
  transaction_details: {
    order_id: string;
    gross_amount: number;
  };
  item_details: Array<{
    id: string;
    price: number;
    quantity: number;
    name: string;
  }>;
  callbacks: {
    finish: string;
  };
}

export interface SnapTransactionResult {
  ok: boolean;
  token?: string;
  redirectUrl?: string;
  errorMessage?: string;
}

/**
 * Menyusun payload transaksi Midtrans Snap dengan finish callback eksplisit
 * agar setelah pembayaran selesai browser langsung kembali ke /bayar.
 */
export function buildSnapTransactionPayload(input: SnapCheckoutInput): SnapTransactionPayload {
  return {
    transaction_details: {
      order_id: input.orderId,
      gross_amount: input.grossAmount,
    },
    item_details: [
      {
        id: `GC-PRO-${input.deviceId}`,
        price: input.grossAmount,
        quantity: 1,
        name: `GeoConnect-AI Pro (Device ${input.deviceId})`,
      },
    ],
    callbacks: {
      finish: input.finishUrl,
    },
  };
}

export async function createMidtransSnapTransaction(
  input: SnapCheckoutInput,
  serverKey: string
): Promise<SnapTransactionResult> {
  const cleanKey = (serverKey ?? "").trim();
  if (!cleanKey || cleanKey.startsWith("GANTI_DENGAN_")) {
    return {
      ok: false,
      errorMessage: "MIDTRANS_SERVER_KEY belum dikonfigurasi pada environment server Vercel/Next.js.",
    };
  }

  const endpoint = cleanKey.startsWith("SB-Mid-server-")
    ? "https://app.sandbox.midtrans.com/snap/v1/transactions"
    : "https://app.midtrans.com/snap/v1/transactions";

  const authHeader = `Basic ${Buffer.from(`${cleanKey}:`, "utf8").toString("base64")}`;
  const payload = buildSnapTransactionPayload(input);

  const response = await fetch(endpoint, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: authHeader,
    },
    body: JSON.stringify(payload),
  });

  const data = (await response.json()) as {
    token?: string;
    redirect_url?: string;
    error_messages?: string[];
  };

  if (!response.ok || !data.redirect_url || !data.token) {
    const errText = data.error_messages?.join("; ") || `Midtrans HTTP ${response.status}`;
    return { ok: false, errorMessage: errText };
  }

  return {
    ok: true,
    token: data.token,
    redirectUrl: data.redirect_url,
  };
}

export interface MidtransOrderStatusResult {
  paid: boolean;
  transactionStatus: string;
  reason?: string;
}

/**
 * Memverifikasi status transaksi asli ke server Midtrans (/v2/{order_id}/status)
 * sehingga kode lisensi tidak bisa diterbitkan tanpa pembayaran nyata yang lunas.
 */
export async function fetchMidtransOrderStatus(
  orderId: string,
  serverKey: string
): Promise<MidtransOrderStatusResult> {
  const cleanOrder = String(orderId ?? "").trim();
  const cleanKey = (serverKey ?? "").trim();
  if (!cleanOrder) {
    return { paid: false, transactionStatus: "missing", reason: "ID pesanan tidak ditemukan." };
  }
  if (!cleanKey || cleanKey.startsWith("GANTI_DENGAN_")) {
    return {
      paid: false,
      transactionStatus: "unconfigured",
      reason: "MIDTRANS_SERVER_KEY belum dikonfigurasi pada server.",
    };
  }

  const baseHost = cleanKey.startsWith("SB-Mid-server-")
    ? "https://api.sandbox.midtrans.com"
    : "https://api.midtrans.com";
  const endpoint = `${baseHost}/v2/${encodeURIComponent(cleanOrder)}/status`;
  const authHeader = `Basic ${Buffer.from(`${cleanKey}:`, "utf8").toString("base64")}`;

  const response = await fetch(endpoint, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: authHeader,
    },
    cache: "no-store",
  });

  const data = (await response.json()) as {
    status_code?: string;
    transaction_status?: string;
    fraud_status?: string;
    status_message?: string;
  };

  if (!response.ok || data.status_code === "404") {
    return {
      paid: false,
      transactionStatus: "not_found",
      reason: data.status_message || "Transaksi belum ditemukan di server Midtrans.",
    };
  }

  const trxStatus = String(data.transaction_status ?? "").trim();
  const mapped = mapMidtransStatus(trxStatus, data.fraud_status);
  if (mapped !== "paid") {
    return {
      paid: false,
      transactionStatus: trxStatus || "pending",
      reason: `Pembayaran Midtrans belum lunas (status saat ini: ${trxStatus || "pending"}).`,
    };
  }

  return {
    paid: true,
    transactionStatus: trxStatus,
  };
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
