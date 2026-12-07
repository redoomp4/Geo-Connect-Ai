import crypto from "node:crypto";

export type LicenseMode = "SBX" | "PRO";

const DEV_FALLBACK_SECRET = "GeoConnectAI-Dev-Local-Fallback";

const OFFICIAL_DEMO_CODES: Record<string, string> = {
  "GC-PRO-2026-PLN1": "PT PLN (Demo)",
  "GC-PRO-2026-ITK1": "ITK Akademik",
  "GC-PRO-DEMO-2026": "Demo Penguji",
};

export function normalizeDeviceId(raw: string | null | undefined): string {
  return String(raw ?? "")
    .toUpperCase()
    .replace(/[^A-Z0-9]/g, "")
    .slice(0, 8);
}

function resolveSecret(explicitSecret?: string): string {
  const candidate = (explicitSecret ?? process.env.GEOCONNECT_LICENSE_SECRET ?? "").trim();
  if (!candidate || candidate.startsWith("GANTI_DENGAN_SECRET")) {
    return DEV_FALLBACK_SECRET;
  }
  return candidate;
}

function safeEqual(a: string, b: string): boolean {
  const bufA = Buffer.from(a, "utf8");
  const bufB = Buffer.from(b, "utf8");
  if (bufA.length !== bufB.length) {
    return false;
  }
  return crypto.timingSafeEqual(bufA, bufB);
}

/**
 * Membuat tanda tangan HMAC untuk mengikat sesi order Midtrans ke ID perangkat,
 * mencegah pemalsuan query parameter callback ?order_id=...&status_code=200.
 */
export function createCheckoutToken(
  orderId: string,
  rawDeviceId: string,
  secret?: string
): string {
  const cleanOrder = String(orderId ?? "").trim();
  const deviceId = normalizeDeviceId(rawDeviceId);
  return crypto
    .createHmac("sha256", resolveSecret(secret))
    .update(`CHECKOUT:${cleanOrder}:${deviceId}`, "utf8")
    .digest("hex")
    .slice(0, 24);
}

export function verifyCheckoutToken(
  orderId: string,
  rawDeviceId: string,
  token: string | null | undefined,
  secret?: string
): boolean {
  const cleanToken = String(token ?? "").trim().toLowerCase();
  if (cleanToken.length !== 24) {
    return false;
  }
  const expected = createCheckoutToken(orderId, rawDeviceId, secret);
  return safeEqual(cleanToken, expected);
}

export interface GenerateLicenseOptions {
  nonce?: string;
  mode?: LicenseMode;
  secret?: string;
}

export interface GeneratedLicense {
  code: string;
  deviceId: string;
  nonce: string;
  mode: LicenseMode;
}

/**
 * Membangkitkan kode lisensi dinamis (token acak per transaksi) yang terikat
 * pada 1 ID perangkat. Algoritma checksum dan HMAC identik dengan
 * `geoconnect_ai/core/lisensi.py`.
 */
export function generateDeviceLicense(
  rawDeviceId: string,
  options: GenerateLicenseOptions = {}
): GeneratedLicense {
  const deviceId = normalizeDeviceId(rawDeviceId);
  if (deviceId.length < 4) {
    throw new Error("ID perangkat minimal 4 karakter alfanumerik.");
  }

  const normalizedNonce = options.nonce ? normalizeDeviceId(options.nonce).slice(0, 4) : "";
  const nonce =
    normalizedNonce.length === 4
      ? normalizedNonce
      : crypto.randomBytes(2).toString("hex").toUpperCase();

  const mode: LicenseMode = options.mode === "PRO" ? "PRO" : "SBX";

  if (mode === "SBX") {
    const checksum = crypto
      .createHash("sha256")
      .update(`GC-SBX-V1:${deviceId}:${nonce}`, "utf8")
      .digest("hex")
      .slice(0, 6)
      .toUpperCase();
    return {
      code: `GC-SBX-${deviceId}-${nonce}-${checksum}`,
      deviceId,
      nonce,
      mode,
    };
  }

  const secret = resolveSecret(options.secret);
  const sig = crypto
    .createHmac("sha256", secret)
    .update(`${deviceId}:${nonce}`, "utf8")
    .digest("hex")
    .slice(0, 6)
    .toUpperCase();

  return {
    code: `GC-PRO-${deviceId}-${nonce}-${sig}`,
    deviceId,
    nonce,
    mode,
  };
}

export interface LicenseVerificationResult {
  valid: boolean;
  message: string;
  mode?: "DEMO" | "LEGACY_HMAC" | LicenseMode;
  owner?: string;
  deviceId?: string;
}

export function verifyDeviceLicense(
  rawCode: string,
  rawDeviceId: string,
  secret?: string
): LicenseVerificationResult {
  const code = String(rawCode ?? "").trim().toUpperCase();
  if (!code) {
    return { valid: false, message: "Kode lisensi tidak boleh kosong." };
  }

  if (code in OFFICIAL_DEMO_CODES) {
    return {
      valid: true,
      mode: "DEMO",
      owner: OFFICIAL_DEMO_CODES[code],
      message: `Kode demo resmi aktif (${OFFICIAL_DEMO_CODES[code]}).`,
    };
  }

  const parts = code.split("-");

  if (parts.length === 4 && parts[0] === "GC" && parts[1] === "PRO") {
    const owner = normalizeDeviceId(parts[2]);
    const sigInput = parts[3];
    if (owner && sigInput.length === 6) {
      const expected = crypto
        .createHmac("sha256", resolveSecret(secret))
        .update(owner, "utf8")
        .digest("hex")
        .slice(0, 6)
        .toUpperCase();
      const expectedCode = `GC-PRO-${owner}-${expected}`;
      if (safeEqual(code, expectedCode)) {
        return {
          valid: true,
          mode: "LEGACY_HMAC",
          owner,
          message: `Lisensi Pro valid atas nama ${owner}.`,
        };
      }
    }
    return {
      valid: false,
      message: "Tanda tangan HMAC kode lisensi tidak cocok.",
    };
  }

  if (parts.length === 5 && parts[0] === "GC" && (parts[1] === "SBX" || parts[1] === "PRO")) {
    const mode: LicenseMode = parts[1];
    const codeDeviceId = normalizeDeviceId(parts[2]);
    const nonce = normalizeDeviceId(parts[3]);
    const sigInput = parts[4];

    if (!codeDeviceId || nonce.length !== 4 || sigInput.length !== 6) {
      return { valid: false, message: "Format segmen kode lisensi perangkat tidak sesuai." };
    }

    const expected = generateDeviceLicense(codeDeviceId, { nonce, mode, secret }).code;
    if (!safeEqual(code, expected)) {
      return { valid: false, message: "Checksum atau tanda tangan kode lisensi tidak valid." };
    }

    const targetDevice = normalizeDeviceId(rawDeviceId);
    if (!targetDevice || targetDevice.length < 4) {
      return { valid: false, message: "Masukkan ID perangkat (minimal 4 karakter) untuk verifikasi." };
    }

    if (codeDeviceId !== targetDevice) {
      return {
        valid: false,
        deviceId: codeDeviceId,
        message: `Kode lisensi ini terdaftar untuk perangkat ${codeDeviceId}, bukan perangkat ${targetDevice}.`,
      };
    }

    const label = mode === "SBX" ? "Sandbox" : "Pro";
    return {
      valid: true,
      mode,
      deviceId: codeDeviceId,
      owner: `Perangkat ${codeDeviceId} (${label})`,
      message: `Lisensi ${label} valid dan terikat pada perangkat ${codeDeviceId}.`,
    };
  }

  return {
    valid: false,
    message: "Kode lisensi tidak valid. Pastikan format sesuai bukti pembayaran.",
  };
}
