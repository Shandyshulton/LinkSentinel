import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { HomePage } from "./HomePage";

vi.mock("../api/client", () => ({
  api: {
    listChecks: vi.fn().mockResolvedValue([]),
    getStats: vi.fn().mockResolvedValue({
      total_attempts: 0,
      results_available: 0,
      failed_count: 0,
      buckets: [],
    }),
  },
}));

describe("HomePage", () => {
  it("mengisi URL lewat tombol Tempel dan chip contoh tautan", async () => {
    const user = userEvent.setup();
    const readText = vi.fn().mockResolvedValue("https://contoh-tempel.com/login");
    Object.defineProperty(globalThis.navigator, "clipboard", {
      value: { readText },
      configurable: true,
      writable: true,
    });

    render(
      <MemoryRouter>
        <HomePage />
      </MemoryRouter>,
    );

    const input = screen.getByLabelText("URL yang ingin diperiksa");
    expect(screen.getByRole("button", { name: /Periksa Tautan/i })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Tempel dari papan klip" }));
    expect(input).toHaveValue("https://contoh-tempel.com/login");

    await user.click(screen.getByRole("button", { name: "bit.ly/layanan30" }));
    expect(input).toHaveValue("bit.ly/layanan30");
  });
});
