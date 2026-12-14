import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { HistoryPage } from "./HistoryPage";
import { api } from "../api/client";
import type { Check } from "../types";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    api: {
      ...actual.api,
      listChecks: vi.fn(),
    },
  };
});

const listChecksMock = vi.mocked(api.listChecks);

function makeCheck(overrides: Partial<Check>): Check {
  return {
    id: 1,
    url: "https://contoh.com",
    domain: "contoh.com",
    status: "completed",
    risk_level: "low",
    risk_score: 1,
    reasons: [],
    error_message: null,
    created_at: new Date().toISOString(),
    ...overrides,
  };
}

const CHECKS: Check[] = [
  makeCheck({ id: 1, url: "https://aman.example", risk_level: "low" }),
  makeCheck({
    id: 2,
    url: "https://promo.example",
    risk_level: "suspicious",
    risk_score: 2,
  }),
  makeCheck({
    id: 3,
    url: "https://bahaya.example",
    risk_level: "high",
    risk_score: 3,
  }),
  makeCheck({
    id: 4,
    url: "bukan-url",
    status: "failed",
    risk_level: null,
    risk_score: null,
    error_message: "URL tidak valid.",
  }),
];

function renderHistory() {
  return render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <HistoryPage />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  listChecksMock.mockReset();
  listChecksMock.mockResolvedValue(CHECKS);
});

describe("HistoryPage", () => {
  it("menampilkan semua entri dan ringkasannya", async () => {
    renderHistory();

    expect(await screen.findByText("https://aman.example")).toBeInTheDocument();
    expect(screen.getByText("https://promo.example")).toBeInTheDocument();
    expect(screen.getByText("https://bahaya.example")).toBeInTheDocument();
    expect(screen.getByText("bukan-url")).toBeInTheDocument();
    expect(screen.getByText("4 pemeriksaan")).toBeInTheDocument();
  });

  it("memfilter berdasarkan tingkat risiko", async () => {
    const user = userEvent.setup();
    renderHistory();

    await screen.findByText("https://aman.example");
    await user.click(screen.getByRole("button", { name: "Tinggi" }));

    expect(screen.getByText("https://bahaya.example")).toBeInTheDocument();
    expect(screen.queryByText("https://aman.example")).not.toBeInTheDocument();
    expect(screen.queryByText("bukan-url")).not.toBeInTheDocument();
    expect(screen.getByText("1 pemeriksaan")).toBeInTheDocument();
  });

  it("memfilter entri Gagal", async () => {
    const user = userEvent.setup();
    renderHistory();

    await screen.findByText("bukan-url");
    await user.click(screen.getByRole("button", { name: "Gagal" }));

    expect(screen.getByText("bukan-url")).toBeInTheDocument();
    expect(screen.queryByText("https://aman.example")).not.toBeInTheDocument();
    expect(screen.getByText("1 pemeriksaan")).toBeInTheDocument();
  });

  it("menyembunyikan filter Gagal bila tidak ada entri gagal", async () => {
    listChecksMock.mockResolvedValue(CHECKS.filter((c) => c.status !== "failed"));
    renderHistory();

    await screen.findByText("https://aman.example");
    expect(
      screen.queryByRole("button", { name: "Gagal" }),
    ).not.toBeInTheDocument();
  });
});
