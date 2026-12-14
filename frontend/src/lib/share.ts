import type { Check, RiskLevel } from "../types";
import { RISK_HEADLINE } from "./risk";

/** Samarkan URL agar tidak terklik tak sengaja saat dibagikan. */
export function defangUrl(url: string): string {
  return url
    .trim()
    .replace(/^https:\/\//i, "hxxps://")
    .replace(/^http:\/\//i, "hxxp://")
    .replace(/\./g, "[.]")
    .replace(/\?/g, "[?]")
    .replace(/=/g, "[=]")
    .replace(/@/g, "[@]");
}

const RISK_ADVICE: Record<RiskLevel, string> = {
  low: "Tidak ditemukan indikasi phishing yang kuat. Tetap periksa alamat situs sebelum mengisi data.",
  suspicious: "Ada indikasi yang perlu diwaspadai. Jangan isi data pribadi dulu.",
  high: "Hindari membuka tautan ini. Jangan masukkan kata sandi, OTP, atau data keuangan.",
};

/** Judul ringkasan dinamis berdasarkan tingkat risiko. */
export function getShareTitle(riskLevel: RiskLevel | null): string {
  return riskLevel === "low"
    ? "Hasil Pemeriksaan LinkSentinel"
    : "Peringatan Keamanan LinkSentinel";
}

/** Susun ringkasan berbahasa Indonesia siap tempel di WhatsApp/Telegram. */
export function buildAlertSummary(check: Check): string {
  const level = check.risk_level;
  const headline = level ? RISK_HEADLINE[level] : "Belum dinilai";
  const advice = level ? RISK_ADVICE[level] : "";
  const primaryReason = check.reasons[0] ?? "Tidak ada alasan tambahan.";
  const prefix = level === "low" ? "✅" : "⚠️";

  return [
    `${prefix} ${getShareTitle(level)}`,
    `Tingkat risiko: ${headline}`,
    `Alasan utama: ${primaryReason}`,
    `URL (disamarkan): ${defangUrl(check.url)}`,
    advice,
    "Penilaian membantu mengenali indikasi phishing, bukan jaminan keamanan.",
  ]
    .filter(Boolean)
    .join("\n");
}

export type ShareOutcome = "shared" | "copied" | "failed";

/**
 * Bagikan ringkasan: `navigator.share` bila tersedia, else salin ke clipboard.
 * Melempar error hanya bila keduanya gagal.
 */
export async function shareAlert(check: Check): Promise<ShareOutcome> {
  const text = buildAlertSummary(check);
  const title = getShareTitle(check.risk_level);

  if (typeof navigator.share === "function") {
    try {
      await navigator.share({ title, text });
      return "shared";
    } catch (err) {
      // Pengguna membatalkan (AbortError) -> jangan paksa salin.
      if (err instanceof DOMException && err.name === "AbortError") {
        return "failed";
      }
      // Gagal karena alasan lain -> coba clipboard.
    }
  }

  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text);
    return "copied";
  }

  throw new Error("Berbagi tidak didukung perangkat ini.");
}
