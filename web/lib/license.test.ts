import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import {
  createCheckoutToken,
  generateDeviceLicense,
  verifyCheckoutToken,
  verifyDeviceLicense,
} from "./license.ts";
import {
  buildSnapTransactionPayload,
  computeMidtransSignature,
  verifyMidtransWebhook,
} from "./midtrans.ts";

test("generateDeviceLicense selalu menghasilkan kode unik per transaksi dan terkunci 1 device", () => {
  const devA = "A1B2C3D4";
  const devB = "FFFF0000";

  const sbx1 = generateDeviceLicense(devA, { mode: "SBX" });
  const sbx2 = generateDeviceLicense(devA, { mode: "SBX" });
  assert.notEqual(sbx1.code, sbx2.code);

  const checkA = verifyDeviceLicense(sbx1.code, devA);
  assert.equal(checkA.valid, true);
  assert.equal(checkA.deviceId, devA);

  const checkB = verifyDeviceLicense(sbx1.code, devB);
  assert.equal(checkB.valid, false);
  assert.match(checkB.message, /A1B2C3D4/);
});

test("paritas checksum Sandbox dengan Python lisensi.py", () => {
  const fixed = generateDeviceLicense("A1B2C3D4", { nonce: "9F2A", mode: "SBX" });
  assert.equal(fixed.code, "GC-SBX-A1B2C3D4-9F2A-EE0388");
});

test("kode produksi HMAC valid di perangkat terdaftar dan ditolak jika secret berbeda", () => {
  const secret = "SecretUjiNextJS32KarakterAman1234";
  const pro = generateDeviceLicense("A1B2C3D4", { mode: "PRO", secret });
  assert.equal(verifyDeviceLicense(pro.code, "A1B2C3D4", secret).valid, true);
  assert.equal(verifyDeviceLicense(pro.code, "12345678", secret).valid, false);
  assert.equal(verifyDeviceLicense(pro.code, "A1B2C3D4", "SecretSalah").valid, false);
});

test("verifyMidtransWebhook memvalidasi SHA-512 signature dengan akurat", () => {
  const serverKey = "SB-Mid-server-TestKey123";
  const orderId = "GC-ORDER-001";
  const statusCode = "200";
  const grossAmount = "50000.00";
  const validSig = computeMidtransSignature(orderId, statusCode, grossAmount, serverKey);

  const ok = verifyMidtransWebhook(
    {
      order_id: orderId,
      status_code: statusCode,
      gross_amount: grossAmount,
      transaction_status: "settlement",
      signature_key: validSig,
    },
    serverKey
  );
  assert.equal(ok.valid, true);
  assert.equal(ok.mappedStatus, "paid");

  const bad = verifyMidtransWebhook(
    {
      order_id: orderId,
      status_code: statusCode,
      gross_amount: grossAmount,
      transaction_status: "settlement",
      signature_key: "0".repeat(128),
    },
    serverKey
  );
  assert.equal(bad.valid, false);
});

test("buildSnapTransactionPayload menyertakan callbacks.finish ke /bayar beserta device", () => {
  const payload = buildSnapTransactionPayload({
    orderId: "GC-A1B2C3D4-123",
    grossAmount: 50000,
    deviceId: "A1B2C3D4",
    finishUrl: "https://geo-connect-ai.vercel.app/bayar?device=A1B2C3D4",
  });
  assert.equal(payload.transaction_details.order_id, "GC-A1B2C3D4-123");
  assert.equal(payload.transaction_details.gross_amount, 50000);
  assert.equal(payload.callbacks.finish, "https://geo-connect-ai.vercel.app/bayar?device=A1B2C3D4");
});

test("createCheckoutToken dan verifyCheckoutToken mencegah pemalsuan URL callback pembayaran", () => {
  const secret = "SecretUjiNextJS32KarakterAman1234";
  const orderId = "GC-A1B2C3D4-1796685000";
  const dev = "A1B2C3D4";
  const token = createCheckoutToken(orderId, dev, secret);

  assert.equal(verifyCheckoutToken(orderId, dev, token, secret), true);
  assert.equal(verifyCheckoutToken("GC-ORDER-PALSU", dev, token, secret), false);
  assert.equal(verifyCheckoutToken(orderId, "FFFF0000", token, secret), false);
  assert.equal(verifyCheckoutToken(orderId, dev, "0".repeat(24), secret), false);
});

test("kode antarmuka web bebas em-dash dan secret hardcode", () => {
  const dirs = ["app", "components", "lib"];
  for (const dir of dirs) {
    const base = path.join(process.cwd(), dir);
    const entries = fs.readdirSync(base, { recursive: true }) as string[];
    for (const rel of entries) {
      if (!rel.endsWith(".ts") && !rel.endsWith(".tsx") && !rel.endsWith(".css")) {
        continue;
      }
      if (rel === "license.test.ts") {
        continue;
      }
      const content = fs.readFileSync(path.join(base, rel), "utf8");
      assert.equal(content.includes("\u2014"), false, `Ditemukan em-dash di ${dir}/${rel}`);
      assert.equal(/Mid-server-[A-Za-z0-9_-]{8,}/.test(content), false, `Potensi kebocoran key di ${dir}/${rel}`);
    }
  }
});
