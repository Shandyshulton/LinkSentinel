import { useState } from "react";
import type { Check } from "../types";
import { shareAlert } from "../lib/share";
import styles from "./ShareAlertButton.module.css";

interface ShareAlertButtonProps {
  check: Check;
}

type Phase = "idle" | "busy" | "copied" | "error";

export function ShareAlertButton({ check }: ShareAlertButtonProps) {
  const [phase, setPhase] = useState<Phase>("idle");
  const [message, setMessage] = useState("");

  const handleShare = async () => {
    setPhase("busy");
    try {
      const outcome = await shareAlert(check);
      if (outcome === "failed") {
        setPhase("idle");
        return;
      }
      setPhase("copied");
      setMessage(
        outcome === "copied" ? "Ringkasan tersalin" : "Ringkasan dibagikan",
      );
      window.setTimeout(() => {
        setPhase("idle");
        setMessage("");
      }, 2500);
    } catch {
      setPhase("error");
      setMessage("Tidak dapat membagikan ringkasan.");
    }
  };

  const buttonLabel =
    check.risk_level === "low" ? "Bagikan Hasil" : "Bagikan Peringatan";

  return (
    <div className={styles.wrap}>
      <button
        className={styles.button}
        onClick={handleShare}
        disabled={phase === "busy"}
        type="button"
      >
        {buttonLabel}
      </button>
      {message && (
        <span
          className={phase === "error" ? styles.error : styles.feedback}
          role={phase === "error" ? "alert" : "status"}
        >
          {message}
        </span>
      )}
    </div>
  );
}
