import { useEffect, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { Screen } from "../components/Screen";
import { PageHeader } from "../components/PageHeader";
import { Button } from "../components/Button";
import { FeedbackPrompt } from "../components/FeedbackPrompt";
import { ShareAlertButton } from "../components/ShareAlertButton";
import { api } from "../api/client";
import type { Check, SignalsSummary } from "../types";
import { formatRelativeTime } from "../lib/format";
import { defangUrl } from "../lib/share";
import {
  RISK_GUIDE_TEXT,
  RISK_GUIDE_TITLE,
  RISK_HEADLINE,
  RISK_META,
  RISK_SUMMARY,
} from "../lib/risk";
import styles from "./ResultPage.module.css";

function formatDomainAge(days: number | null, isShortener = false): string {
  if (days === null) return "Umur belum tersedia";
  let base: string;
  if (days < 30) base = `Baru (${days} hari)`;
  else if (days < 365) base = `${Math.floor(days / 30)} bulan`;
  else base = `${Math.floor(days / 365)} tahun`;
  return isShortener ? `${base} (penyedia pemendek)` : base;
}

function formatTlsLabel(summary: SignalsSummary): string {
  if (!summary.uses_https) return "Tanpa HTTPS";
  if (summary.tls_valid === false) return "Sertifikat tidak valid";
  if (summary.tls_valid === true) {
    return summary.tls_issuer ? `Valid · ${summary.tls_issuer}` : "HTTPS valid";
  }
  return "HTTPS aktif";
}

function formatThreatIntelLabel(status: SignalsSummary["threat_intel_status"]): string {
  switch (status) {
    case "clean":
      return "Bersih";
    case "threat_detected":
      return "Terdeteksi Ancaman";
    case "skipped":
      return "Tidak diperiksa (API nonaktif)";
    default:
      return "Tidak tersedia sementara";
  }
}

interface LocationState {
  check?: Check;
}

export function ResultPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const passed = (location.state as LocationState | null)?.check;

  const [check, setCheck] = useState<Check | null>(passed ?? null);
  const [loading, setLoading] = useState(!passed);
  const [copiedResolved, setCopiedResolved] = useState(false);

  const handleCopyResolved = async (resolvedUrl: string) => {
    if (!navigator.clipboard?.writeText) return;
    try {
      await navigator.clipboard.writeText(defangUrl(resolvedUrl));
      setCopiedResolved(true);
      window.setTimeout(() => setCopiedResolved(false), 2000);
    } catch {
      // Abaikan bila clipboard tidak diizinkan
    }
  };

  useEffect(() => {
    if (passed || !id) return;
    let active = true;
    api
      .getCheck(Number(id))
      .then((c) => active && setCheck(c))
      .catch(() => active && setCheck(null))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [id, passed]);

  if (loading) {
    return (
      <Screen showNav>
        <PageHeader title="Hasil pemeriksaan" showBack />
        <div className={styles.loading}>Memuat hasil…</div>
      </Screen>
    );
  }

  if (!check || !check.risk_level) {
    return (
      <Screen showNav>
        <PageHeader title="Hasil pemeriksaan" showBack />
        <div className={styles.loading}>Hasil tidak ditemukan.</div>
      </Screen>
    );
  }

  const level = check.risk_level;
  const meta = RISK_META[level];

  return (
    <Screen showNav>
      <PageHeader title="Hasil pemeriksaan" showBack />

      <div className={styles.body}>
        {/* Kartu risiko utama */}
        <div
          className={styles.riskCard}
          style={{ background: meta.bgVar, borderColor: meta.borderVar }}
        >
          <div className={styles.riskTop}>
            <span className={styles.scoreDot} style={{ background: meta.colorVar }}>
              {meta.score}
            </span>
            <span className={styles.riskKicker} style={{ color: meta.colorVar }}>
              Tingkat risiko · {meta.score} dari 3
            </span>
          </div>
          <h2 className={styles.riskHeadline} style={{ color: meta.colorVar }}>
            {RISK_HEADLINE[level]}
          </h2>
          <p className={styles.riskSummary} style={{ color: meta.colorVar }}>
            {RISK_SUMMARY[level]}
          </p>
        </div>

        {/* URL + waktu */}
        <div className={styles.urlMeta}>
          <span className={styles.urlMetaLabel}>
            URL diperiksa · {formatRelativeTime(check.created_at)}
          </span>
          <span className={styles.urlMetaValue}>{check.url}</span>
        </div>

        {/* Tujuan akhir tautan pemendek (bila berhasil ditelusuri) */}
        {check.signals_summary?.resolved_url &&
          check.signals_summary.resolved_url !== check.url && (
            <div className={styles.resolvedMeta}>
              <div className={styles.resolvedTop}>
                <span className={styles.resolvedLabel}>
                  Tujuan Akhir Tautan
                  {(check.signals_summary.redirect_hops ?? 0) > 0 &&
                    ` · Dialihkan ${check.signals_summary.redirect_hops} kali`}
                </span>
                <button
                  type="button"
                  className={styles.copyResolvedBtn}
                  onClick={() =>
                    handleCopyResolved(check.signals_summary!.resolved_url!)
                  }
                >
                  {copiedResolved ? "Tersalin" : "Salin aman"}
                </button>
              </div>
              <span className={styles.resolvedValue}>
                {check.signals_summary.resolved_url}
              </span>
            </div>
          )}

        {/* Ringkasan pemeriksaan teknis (hanya bila tersedia pada entri) */}
        {check.signals_summary && (
          <section className={styles.signalsCard} aria-label="Ringkasan pemeriksaan">
            <div className={styles.signalsHeader}>
              <h3 className={styles.signalsTitle}>Ringkasan Pemeriksaan</h3>
              {check.signals_summary.is_shortener && (
                <span className={styles.shortenerBadge}>Tautan Pemendek</span>
              )}
            </div>
            <div className={styles.signalsGrid}>
              <div className={styles.signalChip}>
                <span className={styles.signalLabel}>Domain &amp; Umur</span>
                <span className={styles.signalValue}>
                  {check.signals_summary.registrable_domain} ·{" "}
                  {formatDomainAge(
                    check.signals_summary.domain_age_days,
                    check.signals_summary.is_shortener &&
                      !check.signals_summary.resolved_url,
                  )}
                </span>
              </div>
              <div className={styles.signalChip}>
                <span className={styles.signalLabel}>Sertifikat SSL/TLS</span>
                <span className={styles.signalValue}>
                  {formatTlsLabel(check.signals_summary)}
                </span>
              </div>
              {check.signals_summary.threat_intel_status !== "skipped" && (
                <div className={styles.signalChip}>
                  <span className={styles.signalLabel}>Reputasi Global</span>
                  <span className={styles.signalValue}>
                    {formatThreatIntelLabel(check.signals_summary.threat_intel_status)}
                  </span>
                </div>
              )}
              {check.signals_summary.ml_boost_applied && (
                <div className={styles.signalChip}>
                  <span className={styles.signalLabel}>Deteksi Pola ML</span>
                  <span className={styles.signalValue}>Indikasi terdeteksi</span>
                </div>
              )}
            </div>
          </section>
        )}

        {/* Dasar penilaian */}
        <div className={styles.reasonCard}>
          <h3 className={styles.reasonTitle}>Dasar penilaian</h3>
          <ul className={styles.reasonList}>
            {check.reasons.map((reason, i) => (
              <li key={i}>{reason}</li>
            ))}
          </ul>
        </div>

        {/* Panduan tindak lanjut */}
        <div className={styles.guide}>
          <h3 className={styles.guideTitle}>{RISK_GUIDE_TITLE[level]}</h3>
          <p className={styles.guideText}>{RISK_GUIDE_TEXT[level]}</p>
        </div>

        {/* Bagikan peringatan (hanya hasil berhasil yang punya penilaian) */}
        {check.status === "completed" && <ShareAlertButton check={check} />}

        {/* Umpan balik anonim: hanya untuk hasil tersimpan (id > 0) */}
        {check.id > 0 && <FeedbackPrompt scanId={check.id} />}

        {/* Aksi */}
        <div className={styles.actions}>
          <Button fullWidth onClick={() => navigate("/home")}>
            Periksa URL lain
          </Button>
          <Button variant="secondary" fullWidth onClick={() => navigate("/history")}>
            Lihat riwayat
          </Button>
        </div>

        <p className={styles.disclaimer}>
          Hasil tersimpan di riwayat. Penilaian dapat berubah.
        </p>
      </div>
    </Screen>
  );
}
