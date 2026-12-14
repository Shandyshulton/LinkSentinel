import { useNavigate } from "react-router-dom";
import { Screen } from "../components/Screen";
import { Button } from "../components/Button";
import { ShieldCheckIcon } from "../components/Icons";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import styles from "./SplashPage.module.css";

export function SplashPage() {
  const navigate = useNavigate();

  useDocumentTitle(
    "LinkSentinel — Inspeksi Tautan Sebelum Anda Membukanya",
    "Inspeksi tautan mencurigakan sebelum dibuka menggunakan deteksi berlapis tanpa login dan tanpa pelacakan.",
  );

  return (
    <Screen>
      <div className={styles.wrap}>
        <div className={styles.center}>
          <div className={styles.logo} aria-hidden="true">
            <ShieldCheckIcon size={28} color="#ffffff" strokeWidth={2.2} />
          </div>
          <h1 className={styles.title}>LinkSentinel</h1>
          <p className={styles.tagline}>
            Kenali risiko phishing sebelum membuka tautan.
          </p>
        </div>

        <div className={styles.footer}>
          <Button fullWidth onClick={() => navigate("/home")}>
            Mulai periksa URL
          </Button>
          <p className={styles.disclaimer}>
            Pemeriksaan membantu menilai risiko,
            <br />
            bukan menjamin keamanan tautan.
          </p>
        </div>
      </div>
    </Screen>
  );
}
