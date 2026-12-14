import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ShareAlertButton } from "./ShareAlertButton";
import type { Check } from "../types";

const shareAlertMock = vi.fn();

vi.mock("../lib/share", () => ({
  shareAlert: (...args: unknown[]) => shareAlertMock(...args),
}));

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

beforeEach(() => {
  shareAlertMock.mockReset();
});

describe("ShareAlertButton", () => {
  it("menampilkan tombol Bagikan Peringatan untuk risiko tinggi/mencurigakan", () => {
    render(<ShareAlertButton check={makeCheck({ risk_level: "high" })} />);
    expect(
      screen.getByRole("button", { name: "Bagikan Peringatan" }),
    ).toBeInTheDocument();

    render(<ShareAlertButton check={makeCheck({ risk_level: "suspicious" })} />);
    expect(
      screen.getAllByRole("button", { name: "Bagikan Peringatan" }),
    ).toHaveLength(2);
  });

  it("menampilkan tombol Bagikan Hasil untuk risiko rendah", () => {
    render(<ShareAlertButton check={makeCheck({ risk_level: "low", risk_score: 1 })} />);
    expect(
      screen.getByRole("button", { name: "Bagikan Hasil" }),
    ).toBeInTheDocument();
  });

  it("menampilkan 'Ringkasan tersalin' setelah disalin", async () => {
    shareAlertMock.mockResolvedValue("copied");
    const user = userEvent.setup();
    render(<ShareAlertButton check={makeCheck()} />);

    await user.click(screen.getByRole("button", { name: "Bagikan Peringatan" }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Ringkasan tersalin",
    );
    expect(shareAlertMock).toHaveBeenCalledOnce();
  });

  it("menampilkan pesan berbeda saat dibagikan via share", async () => {
    shareAlertMock.mockResolvedValue("shared");
    const user = userEvent.setup();
    render(<ShareAlertButton check={makeCheck()} />);

    await user.click(screen.getByRole("button", { name: "Bagikan Peringatan" }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Ringkasan dibagikan",
    );
  });

  it("menampilkan error bila berbagi gagal total", async () => {
    shareAlertMock.mockRejectedValue(new Error("tidak didukung"));
    const user = userEvent.setup();
    render(<ShareAlertButton check={makeCheck()} />);

    await user.click(screen.getByRole("button", { name: "Bagikan Peringatan" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Tidak dapat membagikan ringkasan.",
    );
  });

  it("tidak menampilkan umpan balik bila pengguna membatalkan", async () => {
    shareAlertMock.mockResolvedValue("failed");
    const user = userEvent.setup();
    render(<ShareAlertButton check={makeCheck()} />);

    await user.click(screen.getByRole("button", { name: "Bagikan Peringatan" }));

    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
