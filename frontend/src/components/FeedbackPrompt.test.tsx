import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FeedbackPrompt } from "./FeedbackPrompt";
import { api, ApiError } from "../api/client";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    api: { ...actual.api, submitFeedback: vi.fn() },
  };
});

const submitMock = vi.mocked(api.submitFeedback);

beforeEach(() => {
  submitMock.mockReset();
  submitMock.mockResolvedValue({
    id: 1,
    scan_id: 42,
    normalized_url: "contoh.com",
    predicted_risk_level: "low",
    reported_label: "false_negative",
    notes: null,
    created_at: new Date().toISOString(),
  });
});

describe("FeedbackPrompt", () => {
  it("menampilkan dua pilihan label", () => {
    render(<FeedbackPrompt scanId={42} />);
    expect(
      screen.getByRole("button", { name: "Seharusnya Aman" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Seharusnya Berbahaya" }),
    ).toBeInTheDocument();
  });

  it("mengirim label false_negative lalu menampilkan konfirmasi", async () => {
    const user = userEvent.setup();
    render(<FeedbackPrompt scanId={42} />);

    await user.click(screen.getByRole("button", { name: "Seharusnya Berbahaya" }));

    expect(submitMock).toHaveBeenCalledWith(42, "false_negative");
    expect(
      await screen.findByRole("status"),
    ).toHaveTextContent(/Terima kasih/);
  });

  it("mengirim label false_positive", async () => {
    const user = userEvent.setup();
    render(<FeedbackPrompt scanId={42} />);

    await user.click(screen.getByRole("button", { name: "Seharusnya Aman" }));

    expect(submitMock).toHaveBeenCalledWith(42, "false_positive");
  });

  it("menampilkan pesan duplikat untuk respons 409", async () => {
    submitMock.mockRejectedValue(new ApiError(409, "Sudah dikirim."));
    const user = userEvent.setup();
    render(<FeedbackPrompt scanId={42} />);

    await user.click(screen.getByRole("button", { name: "Seharusnya Aman" }));

    expect(await screen.findByRole("status")).toHaveTextContent("Sudah dikirim.");
  });

  it("menampilkan error bila pengiriman gagal", async () => {
    submitMock.mockRejectedValue(new Error("jaringan"));
    const user = userEvent.setup();
    render(<FeedbackPrompt scanId={42} />);

    await user.click(screen.getByRole("button", { name: "Seharusnya Aman" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /Umpan balik gagal/,
    );
  });
});
