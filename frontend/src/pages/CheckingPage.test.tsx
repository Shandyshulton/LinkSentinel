import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CheckingPage } from "./CheckingPage";
import { api, ApiError } from "../api/client";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    api: {
      ...actual.api,
      checkUrl: vi.fn(),
    },
  };
});

const checkUrlMock = vi.mocked(api.checkUrl);

function renderChecking(url = "bukan-url") {
  return render(
    <MemoryRouter
      initialEntries={[{ pathname: "/checking", state: { url } }]}
      future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
    >
      <Routes>
        <Route path="/checking" element={<CheckingPage />} />
        <Route path="/home" element={<div>Beranda</div>} />
        <Route path="/result/:id" element={<div>Hasil</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  checkUrlMock.mockReset();
});

describe("CheckingPage", () => {
  it("menampilkan layar 'URL tidak valid' untuk respons 422", async () => {
    checkUrlMock.mockRejectedValue(new ApiError(422, "URL tidak valid."));

    renderChecking("bukan-url");

    expect(await screen.findByText("URL tidak valid")).toBeInTheDocument();
    expect(
      screen.getByText("Alamat tidak dapat diperiksa"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Perbaiki URL" }),
    ).toBeInTheDocument();
  });

  it("menampilkan layar gagal dengan tombol 'Coba lagi' untuk error umum", async () => {
    checkUrlMock.mockRejectedValue(new Error("Jaringan bermasalah."));

    renderChecking("https://contoh.com");

    expect(await screen.findByText("Pemeriksaan gagal")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Coba lagi" }),
    ).toBeInTheDocument();
  });

  it("membatalkan pemeriksaan memakai AbortController dan kembali ke beranda", async () => {
    let capturedSignal: AbortSignal | undefined;

    checkUrlMock.mockImplementation((_url, options) => {
      capturedSignal = options?.signal;
      return new Promise((_resolve, reject) => {
        options?.signal?.addEventListener("abort", () => {
          reject(new DOMException("aborted", "AbortError"));
        });
      });
    });

    const user = userEvent.setup();
    renderChecking("https://contoh.com");

    await user.click(
      screen.getByRole("button", { name: "Batalkan pemeriksaan" }),
    );

    expect(capturedSignal?.aborted).toBe(true);
    expect(await screen.findByText("Beranda")).toBeInTheDocument();
  });
});
