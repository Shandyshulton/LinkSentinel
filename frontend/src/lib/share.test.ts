import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { buildAlertSummary, defangUrl, shareAlert } from "./share";
import type { Check } from "../types";

function makeCheck(overrides: Partial<Check> = {}): Check {
  return {
    id: 1,
    url: "https://verifikasi-akun.example/login",
    domain: "verifikasi-akun.example",
    status: "completed",
    risk_level: "high",
    risk_score: 3,
    reasons: ["Domain terdeteksi dalam daftar phishing yang diperiksa."],
    error_message: null,
    created_at: new Date().toISOString(),
    ...overrides,
  };
}

describe("defangUrl", () => {
  it("menyamarkan https dan titik", () => {
    expect(defangUrl("https://contoh.com/login")).toBe("hxxps://contoh[.]com/login");
  });

  it("menyamarkan http", () => {
    expect(defangUrl("http://contoh.com")).toBe("hxxp://contoh[.]com");
  });

  it("menyamarkan query dan substansi subdomain", () => {
    expect(defangUrl("https://a.b.example.com/x?y=1")).toBe(
      "hxxps://a[.]b[.]example[.]com/x[?]y[=]1",
    );
  });

  it("menyamarkan karakter @", () => {
    expect(defangUrl("https://user@evil.example/")).toBe(
      "hxxps://user[@]evil[.]example/",
    );
  });

  it("memangkas spasi di awal/akhir", () => {
    expect(defangUrl("  https://contoh.com  ")).toBe("hxxps://contoh[.]com");
  });

  it("URL tanpa skema tetap disamarkan titiknya", () => {
    expect(defangUrl("contoh.com/login")).toBe("contoh[.]com/login");
  });
});

describe("buildAlertSummary", () => {
  it("memuat tingkat risiko, alasan utama, dan URL tersamarkan", () => {
    const summary = buildAlertSummary(makeCheck());

    expect(summary).toContain("Peringatan Keamanan LinkSentinel");
    expect(summary).toContain("Risiko tinggi");
    expect(summary).toContain("Domain terdeteksi dalam daftar phishing");
    expect(summary).toContain("hxxps://verifikasi-akun[.]example/login");
    // URL asli tidak boleh muncul utuh (bisa terklik).
    expect(summary).not.toContain("https://verifikasi-akun.example");
  });

  it("memakai judul Hasil Pemeriksaan untuk risiko rendah", () => {
    const summary = buildAlertSummary(makeCheck({ risk_level: "low", risk_score: 1 }));
    expect(summary).toContain("Hasil Pemeriksaan LinkSentinel");
    expect(summary).not.toContain("Peringatan Keamanan LinkSentinel");
  });

  it("memberi saran berbeda per tingkat risiko", () => {
    expect(buildAlertSummary(makeCheck({ risk_level: "low" }))).toContain(
      "Tidak ditemukan indikasi phishing yang kuat",
    );
    expect(buildAlertSummary(makeCheck({ risk_level: "suspicious" }))).toContain(
      "Jangan isi data pribadi",
    );
    expect(buildAlertSummary(makeCheck({ risk_level: "high" }))).toContain(
      "Hindari membuka tautan ini",
    );
  });

  it("tetap menyusun ringkasan bila tidak ada alasan", () => {
    const summary = buildAlertSummary(makeCheck({ reasons: [] }));
    expect(summary).toContain("Tidak ada alasan tambahan");
  });
});

describe("shareAlert", () => {
  const originalNavigator = globalThis.navigator;

  beforeEach(() => {
    Object.defineProperty(globalThis, "navigator", {
      value: { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } },
      configurable: true,
      writable: true,
    });
  });

  afterEach(() => {
    Object.defineProperty(globalThis, "navigator", {
      value: originalNavigator,
      configurable: true,
      writable: true,
    });
  });

  it("memakai navigator.share bila tersedia", async () => {
    const share = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(globalThis.navigator, "share", {
      value: share,
      configurable: true,
    });

    const outcome = await shareAlert(makeCheck());

    expect(outcome).toBe("shared");
    expect(share).toHaveBeenCalledOnce();
    const payload = share.mock.calls[0][0];
    expect(payload.text).toContain("hxxps://");
  });

  it("jatuh ke clipboard bila share gagal", async () => {
    Object.defineProperty(globalThis.navigator, "share", {
      value: vi.fn().mockRejectedValue(new Error("tidak didukung")),
      configurable: true,
    });

    const outcome = await shareAlert(makeCheck());

    expect(outcome).toBe("copied");
    expect(navigator.clipboard.writeText).toHaveBeenCalledOnce();
    const copied = (navigator.clipboard.writeText as ReturnType<typeof vi.fn>).mock
      .calls[0][0];
    expect(copied).toContain("Peringatan Keamanan LinkSentinel");
  });

  it("memakai clipboard bila navigator.share tidak ada", async () => {
    const outcome = await shareAlert(makeCheck());
    expect(outcome).toBe("copied");
  });

  it("tidak menyalin bila pengguna membatalkan share", async () => {
    Object.defineProperty(globalThis.navigator, "share", {
      value: vi.fn().mockRejectedValue(new DOMException("batal", "AbortError")),
      configurable: true,
    });

    const outcome = await shareAlert(makeCheck());

    expect(outcome).toBe("failed");
    expect(navigator.clipboard.writeText).not.toHaveBeenCalled();
  });
});
