import { useState } from "react";
import { api, ApiError } from "../api/client";
import type { FeedbackLabel } from "../types";
import styles from "./FeedbackPrompt.module.css";

interface FeedbackPromptProps {
  scanId: number;
}

type Phase = "idle" | "sending" | "sent" | "duplicate" | "error";

const OPTIONS: { label: FeedbackLabel; text: string }[] = [
  { label: "false_positive", text: "Seharusnya Aman" },
  { label: "false_negative", text: "Seharusnya Berbahaya" },
];

/** Aksi ringan "Hasil tidak akurat?" pada layar hasil pemindaian. */
export function FeedbackPrompt({ scanId }: FeedbackPromptProps) {
  const [phase, setPhase] = useState<Phase>("idle");
  const [message, setMessage] = useState<string>("");

  const send = async (label: FeedbackLabel) => {
    setPhase("sending");
    try {
      await api.submitFeedback(scanId, label);
      setPhase("sent");
    } catch (err) {
      // 409 = sudah pernah mengirim umpan balik untuk scan ini.
      if (err instanceof ApiError && err.status === 409) {
        setPhase("duplicate");
        setMessage(err.message);
        return;
      }
      setPhase("error");
      setMessage("Umpan balik gagal dikirim. Coba lagi nanti.");
    }
  };

  if (phase === "sent" || phase === "duplicate") {
    return (
      <div className={styles.done} role="status">
        {phase === "sent"
          ? "Terima kasih. Umpan balik Anda membantu meningkatkan deteksi."
          : message}
      </div>
    );
  }

  return (
    <div className={styles.wrap}>
      <div className={styles.head}>
        <span className={styles.title}>Hasil tidak akurat?</span>
        <span className={styles.subtitle}>
          Umpan balik anonim, tanpa data pribadi.
        </span>
      </div>
      <div className={styles.choices}>
        {OPTIONS.map((option) => (
          <button
            key={option.label}
            className={styles.choice}
            disabled={phase === "sending"}
            onClick={() => send(option.label)}
          >
            {option.text}
          </button>
        ))}
      </div>
      {phase === "sending" && <p className={styles.note}>Mengirim…</p>}
      {phase === "error" && (
        <p className={styles.error} role="alert">
          {message}
        </p>
      )}
    </div>
  );
}
