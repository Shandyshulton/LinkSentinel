import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { Screen } from "../components/Screen";
import { PageHeader } from "../components/PageHeader";
import { HistoryRow } from "../components/HistoryRow";
import { ClipboardIcon, SearchIcon } from "../components/Icons";
import { api } from "../api/client";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import type { Check, Stats } from "../types";
import styles from "./HomePage.module.css";

interface LocationState {
  prefillUrl?: string;
}

const EXAMPLE_LINKS = [
  "tokopedia.com",
  "bit.ly/layanan30",
  "testsafebrowsing.appspot.com",
];

const INSPECTION_LAYERS = [
  "Heuristik Leksikal",
  "Model ML 18-Fitur",
  "Google Safe Browsing",
  "Safe Unshortener",
];

export function HomePage() {
  const navigate = useNavigate();

  useDocumentTitle(
    "LinkSentinel — Inspeksi Tautan Sebelum Anda Membukanya",
    "Inspeksi tautan mencurigakan menggunakan heuristik leksikal, model ML 18-fitur, Google Safe Browsing, dan penelusuran redirect aman.",
  );
  const location = useLocation();
  const prefill = (location.state as LocationState | null)?.prefillUrl;

  const [url, setUrl] = useState(prefill ?? "");
  const [error, setError] = useState<string | null>(null);
  const [recent, setRecent] = useState<Check[]>([]);
  const [stats, setStats] = useState<Stats | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    Promise.all([api.listChecks(), api.getStats()])
      .then(([checks, s]) => {
        if (!active) return;
        setRecent(checks.slice(0, 5));
        setStats(s);
      })
      .catch(() => undefined)
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, []);

  const handlePaste = async () => {
    try {
      const text = await navigator.clipboard.readText();
      if (text) {
        setUrl(text.trim());
        setError(null);
      }
    } catch {
      setError("Tidak dapat membaca papan klip. Tempel manual.");
    }
  };

  const handleCheck = () => {
    const trimmed = url.trim();
    if (!trimmed) {
      setError("Masukkan URL terlebih dahulu.");
      return;
    }
    navigate("/checking", { state: { url: trimmed } });
  };

  const hasHistory = !loading && recent.length > 0;
  const resultsAvailable = stats?.results_available ?? 0;
  const totalAttempts = stats?.total_attempts ?? 0;
  const failed = stats?.failed_count ?? 0;

  return (
    <Screen showNav>
      <div className={styles.mobileHeader}>
        <PageHeader title="LinkSentinel" />
      </div>

      <div className={styles.page}>
        {/* Zona Atas: Hero Command Zone */}
        <section className={styles.commandZone}>
          <h1 className={styles.heroTitle}>
            Inspeksi Tautan Sebelum Anda Membukanya.
          </h1>
          <p className={styles.heroSub}>
            Analisis heuristik, model ML 18-fitur, dan reputasi global secara
            instan tanpa membuka halaman maupun melacak pengguna.
          </p>

          <div className={styles.commandBar}>
            <label className={styles.srLabel} htmlFor="url">
              URL yang ingin diperiksa
            </label>
            <span className={styles.commandIcon} aria-hidden="true">
              <SearchIcon size={17} color="var(--color-text-muted)" />
            </span>
            <input
              id="url"
              className={styles.input}
              placeholder="https://contoh.com"
              value={url}
              onChange={(e) => {
                setUrl(e.target.value);
                if (error) setError(null);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") handleCheck();
              }}
              autoComplete="off"
              autoCapitalize="off"
              spellCheck={false}
            />
            <button
              type="button"
              className={styles.pasteBtn}
              onClick={handlePaste}
              aria-label="Tempel dari papan klip"
            >
              <ClipboardIcon size={14} />
              <span>Tempel</span>
            </button>
            <button
              type="button"
              className={styles.submitBtn}
              onClick={handleCheck}
            >
              Periksa Tautan
            </button>
          </div>

          {error && <p className={styles.error}>{error}</p>}

          <div className={styles.exampleRow}>
            <span className={styles.examplePrefix}>Contoh uji:</span>
            {EXAMPLE_LINKS.map((sample, idx) => (
              <span key={sample} className={styles.exampleItem}>
                {idx > 0 && <span className={styles.exampleSep}>·</span>}
                <button
                  type="button"
                  className={styles.exampleLink}
                  onClick={() => {
                    setUrl(sample);
                    setError(null);
                  }}
                >
                  {sample}
                </button>
              </span>
            ))}
          </div>
        </section>

        {/* Zona Bawah: Grid Asimetris 1.6fr 1fr */}
        <section className={styles.splitGrid}>
          <div className={styles.activityPanel}>
            <div className={styles.panelHead}>
              <h2 className={styles.panelTitle}>Aktivitas Pemeriksaan Terakhir</h2>
              {hasHistory && (
                <button
                  type="button"
                  className={styles.seeAll}
                  onClick={() => navigate("/history")}
                >
                  Lihat semua
                </button>
              )}
            </div>

            {loading ? (
              <div className={styles.skeleton} aria-hidden="true" />
            ) : hasHistory ? (
              <div className={styles.rowList}>
                {recent.map((c) => (
                  <HistoryRow key={c.id} check={c} />
                ))}
              </div>
            ) : (
              <div className={styles.emptyState}>
                <p className={styles.emptyTitle}>Belum ada pemeriksaan</p>
                <p className={styles.emptyDesc}>
                  Tempel URL pada command bar di atas atau pilih salah satu
                  contoh uji untuk melihat hasil inspeksi berlapis.
                </p>
              </div>
            )}
          </div>

          <aside className={styles.telemetryCol}>
            <div className={styles.telemetryPanel}>
              <div className={styles.metricRow}>
                <div className={styles.metricCell}>
                  <span className={styles.metricLabel}>TOTAL PERCOBAAN</span>
                  <span className={styles.metricValue}>{totalAttempts}</span>
                </div>
                <div className={styles.metricCell}>
                  <span className={styles.metricLabel}>
                    HASIL TERSEDIA{failed > 0 ? ` · ${failed} GAGAL` : ""}
                  </span>
                  <span className={styles.metricValue}>{resultsAvailable}</span>
                </div>
              </div>
            </div>

            <div className={styles.layersPanel}>
              <h2 className={styles.panelTitle}>4 Lapisan Inspeksi</h2>
              <ul className={styles.layerList}>
                {INSPECTION_LAYERS.map((name) => (
                  <li key={name} className={styles.layerRow}>
                    <span className={styles.layerName}>{name}</span>
                    <span className={styles.layerStatus}>
                      <span className={styles.activeDot} aria-hidden="true" />
                      Aktif
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          </aside>
        </section>
      </div>
    </Screen>
  );
}
