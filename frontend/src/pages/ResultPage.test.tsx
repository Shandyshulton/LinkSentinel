import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ResultPage } from "./ResultPage";
import type { Check } from "../types";

function renderResult(check: Check) {
  return render(
    <MemoryRouter initialEntries={[{ pathname: `/result/${check.id}`, state: { check } }]}>
      <Routes>
        <Route path="/result/:id" element={<ResultPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("ResultPage", () => {
  it("menampilkan panel Ringkasan Pemeriksaan dan badge shortener bila tersedia", () => {
    const check: Check = {
      id: 10,
      url: "https://s.id/promo",
      domain: "s.id",
      status: "completed",
      risk_level: "suspicious",
      risk_score: 2,
      reasons: [
        "Tautan menggunakan layanan pemendek URL; alamat tujuan akhir tidak terlihat secara langsung sebelum dibuka.",
      ],
      signals_summary: {
        registrable_domain: "s.id",
        domain_age_days: 2000,
        is_shortener: true,
        uses_https: true,
        tls_issuer: "Let's Encrypt",
        tls_valid: true,
        threat_intel_status: "clean",
        ml_boost_applied: false,
      },
      error_message: null,
      created_at: new Date().toISOString(),
    };

    renderResult(check);

    expect(screen.getByText("Ringkasan Pemeriksaan")).toBeInTheDocument();
    expect(screen.getByText("Tautan Pemendek")).toBeInTheDocument();
    expect(screen.getByText("s.id · 5 tahun (penyedia pemendek)")).toBeInTheDocument();
    expect(screen.getByText(/Valid · Let's Encrypt/)).toBeInTheDocument();
    expect(screen.getByText("Bersih")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Bagikan Peringatan" })).toBeInTheDocument();
  });

  it("menampilkan format umur normal dan label reputasi skipped/unavailable", () => {
    const check: Check = {
      id: 12,
      url: "https://contoh-promo.example/hadiah",
      domain: "contoh-promo.example",
      status: "completed",
      risk_level: "suspicious",
      risk_score: 2,
      reasons: ["Pemeriksaan daftar ancaman eksternal tidak aktif."],
      signals_summary: {
        registrable_domain: "contoh-promo.example",
        domain_age_days: 1825,
        is_shortener: false,
        uses_https: true,
        tls_issuer: null,
        tls_valid: null,
        threat_intel_status: "skipped",
        ml_boost_applied: false,
      },
      error_message: null,
      created_at: new Date().toISOString(),
    };

    renderResult(check);

    expect(screen.getByText("contoh-promo.example · 5 tahun")).toBeInTheDocument();
    expect(screen.queryByText(/penyedia pemendek/)).not.toBeInTheDocument();
    expect(screen.queryByText("Reputasi Global")).not.toBeInTheDocument();
    expect(screen.queryByText("Tujuan Akhir Tautan")).not.toBeInTheDocument();

    renderResult({
      ...check,
      id: 13,
      signals_summary: {
        ...check.signals_summary!,
        threat_intel_status: "unavailable",
      },
    });
    expect(screen.getByText("Reputasi Global")).toBeInTheDocument();
    expect(screen.getByText("Tidak tersedia sementara")).toBeInTheDocument();
  });

  it("menampilkan blok Tujuan Akhir Tautan, jumlah lompatan, tombol salin defanged, dan umur domain tujuan", async () => {
    const check: Check = {
      id: 14,
      url: "https://bit.ly/layanan30",
      domain: "bit.ly",
      status: "completed",
      risk_level: "low",
      risk_score: 1,
      reasons: [
        "Tautan menggunakan layanan pemendek URL (bit.ly) yang mengarah ke wikipedia.org.",
      ],
      signals_summary: {
        registrable_domain: "wikipedia.org",
        domain_age_days: 7300,
        is_shortener: true,
        resolved_url: "https://id.wikipedia.org",
        redirect_hops: 2,
        uses_https: true,
        tls_issuer: "Let's Encrypt",
        tls_valid: true,
        threat_intel_status: "skipped",
        ml_boost_applied: false,
      },
      error_message: null,
      created_at: new Date().toISOString(),
    };

    const user = userEvent.setup();
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(globalThis.navigator, "clipboard", {
      value: { writeText },
      configurable: true,
      writable: true,
    });
    renderResult(check);

    expect(screen.getByText(/Tujuan Akhir Tautan/)).toBeInTheDocument();
    expect(screen.getByText(/Dialihkan 2 kali/)).toBeInTheDocument();
    expect(screen.getByText("https://id.wikipedia.org")).toBeInTheDocument();
    expect(screen.getByText("wikipedia.org · 20 tahun")).toBeInTheDocument();
    expect(screen.queryByText(/penyedia pemendek/)).not.toBeInTheDocument();
    expect(screen.queryByText("Reputasi Global")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Salin aman" }));
    expect(writeText).toHaveBeenCalledWith("hxxps://id[.]wikipedia[.]org");
    expect(await screen.findByRole("button", { name: "Tersalin" })).toBeInTheDocument();
  });

  it("tetap aman merender entri riwayat lama tanpa signals_summary", () => {
    const check: Check = {
      id: 11,
      url: "https://id.wikipedia.org",
      domain: "id.wikipedia.org",
      status: "completed",
      risk_level: "low",
      risk_score: 1,
      reasons: ["Domain dikenal dan tidak terdeteksi dalam daftar phishing yang diperiksa."],
      signals_summary: null,
      error_message: null,
      created_at: new Date().toISOString(),
    };

    renderResult(check);

    expect(screen.queryByText("Ringkasan Pemeriksaan")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Bagikan Hasil" })).toBeInTheDocument();
  });
});
