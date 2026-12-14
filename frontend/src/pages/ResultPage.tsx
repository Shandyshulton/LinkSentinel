import { useEffect, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { Screen } from "../components/Screen";
import { PageHeader } from "../components/PageHeader";
import { Button } from "../components/Button";
import { FeedbackPrompt } from "../components/FeedbackPrompt";
import { ShareAlertButton } from "../components/ShareAlertButton";
import {
  ClipboardIcon,
  GlobeIcon,
  LockIcon,
  RadarIcon,
  ShieldAlertIcon,
  ShieldCheckIcon,
  ShieldDangerIcon,
} from "../components/Icons";
import { api } from "../api/client";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import type { Check, RiskLevel, SignalsSummary } from "../types";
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

function VerdictIcon({ level }: { level: RiskLevel }) {
  if (level === "low") {
    return <ShieldCheckIcon size={22} color="var(--color-low)" strokeWidth={2.2} />;
  }
  if (level === "suspicious") {
    return <ShieldAlertIcon size={22} color="var(--color-suspicious)" strokeWidth={2.2} />;
  }
  return <ShieldDangerIcon size={22} color="var(--color-high)" strokeWidth={2.2} />;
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

  const riskTitlePrefix = check?.risk_level
    ? `Risiko ${RISK_META[check.risk_level].label} — `
    : "";

  useDocumentTitle(
    `${riskTitlePrefix}Hasil Pemeriksaan | LinkSentinel`,
    "Ringkasan inspeksi keamanan URL berlapis di LinkSentinel.",
    { robots: "noindex" },
  );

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
        <div className={styles.loading}>
          <div className={styles.skeletonHero} />
          <div className={styles.skeletonCard} />
        </div>
      </Screen>
    );
  }

  if (!check || !check.risk_level) {
    return (
      <Screen showNav>
        <PageHeader title="Hasil pemeriksaan" showBack />
        <div className={styles.empty}>Hasil tidak ditemukan.</div>
      </Screen>
    );
  }

  const level = check.risk_level;
  const meta = RISK_META[level];
  const hasResolved = Boolean(
    check.signals_summary?.resolved_url &&
      check.signals_summary.resolved_url !== check.url,
  );

  return (
    <Screen showNav>
      <PageHeader title="Hasil pemeriksaan" showBack />

      <div className={styles.body}>
        <div className={styles.leftCol}>
          {/* Banner Status Risiko (garis aksen kiri 4px) */}
          <div
            className={styles.verdictBanner}
            style={{
              background: meta.bgVar,
              borderColor: meta.borderVar,
              borderLeftColor: meta.colorVar,
            }}
          >
            <div className={styles.verdictTop}>
              <div className={styles.verdictIdentity}>
                <VerdictIcon level={level} />
                <span className={styles.verdictKicker} style={{ color: meta.colorVar }}>
                  TINGKAT RISIKO
                </span>
              </div>
              <span className={styles.scoreBadge} style={{ color: meta.colorVar, borderColor: meta.borderVar }}>
                {meta.score}/3
              </span>
            </div>
            <h2 className={styles.verdictHeadline} style={{ color: meta.colorVar }}>
              {RISK_HEADLINE[level]}
            </h2>
            <p className={styles.verdictSummary}>{RISK_SUMMARY[level]}</p>
          </div>

          {/* Trace Log Jalur Tautan */}
          <div className={styles.tracePanel}>
            <div className={styles.traceBlock}>
              <div className={styles.traceRowHead}>
                <span className={styles.traceLabel}>URL DIPERIKSA</span>
                <span className={styles.traceTime}>
                  {formatRelativeTime(check.created_at)}
                </span>
              </div>
              <span className={styles.traceUrl}>{check.url}</span>
            </div>

            {hasResolved && check.signals_summary?.resolved_url && (
              <div className={styles.traceBlockResolved}>
                <div className={styles.traceRowHead}>
                  <span className={styles.traceLabel}>
                    Tujuan Akhir Tautan
                    {(check.signals_summary.redirect_hops ?? 0) > 0 &&
                      ` · Dialihkan ${check.signals_summary.redirect_hops} kali`}
                  </span>
                  <button
                    type="button"
                    className={styles.copyBtn}
                    onClick={() =>
                      handleCopyResolved(check.signals_summary!.resolved_url!)
                    }
                  >
                    <ClipboardIcon size={12} />
                    <span>{copiedResolved ? "Tersalin" : "Salin aman"}</span>
                  </button>
                </div>
                <span className={styles.traceUrl}>
                  {check.signals_summary.resolved_url}
                </span>
              </div>
            )}
          </div>

          {check.status === "completed" && <ShareAlertButton check={check} />}

          {check.id > 0 && <FeedbackPrompt scanId={check.id} />}
        </div>

        <div className={styles.rightCol}>
          {/* Grid Spesifikasi Teknis (2 kolom, border presisi 1px) */}
          {check.signals_summary && (
            <section className={styles.specsPanel} aria-label="Ringkasan pemeriksaan">
              <div className={styles.panelHead}>
                <h3 className={styles.panelTitle}>Ringkasan Pemeriksaan</h3>
                {check.signals_summary.is_shortener && (
                  <span className={styles.shortenerTag}>Tautan Pemendek</span>
                )}
              </div>
              <div className={styles.specsGrid}>
                <div className={styles.specCell}>
                  <span className={styles.specLabel}>
                    <GlobeIcon size={13} color="var(--color-text-muted)" />
                    Domain &amp; Umur
                  </span>
                  <span className={styles.specValue}>
                    {check.signals_summary.registrable_domain} ·{" "}
                    {formatDomainAge(
                      check.signals_summary.domain_age_days,
                      check.signals_summary.is_shortener &&
                        !check.signals_summary.resolved_url,
                    )}
                  </span>
                </div>

                <div className={styles.specCell}>
                  <span className={styles.specLabel}>
                    <LockIcon size={13} color="var(--color-text-muted)" />
                    Sertifikat SSL/TLS
                  </span>
                  <span className={styles.specValue}>
                    {formatTlsLabel(check.signals_summary)}
                  </span>
                </div>

                {check.signals_summary.threat_intel_status !== "skipped" && (
                  <div className={styles.specCell}>
                    <span className={styles.specLabel}>
                      <RadarIcon size={13} color="var(--color-text-muted)" />
                      Reputasi Global
                    </span>
                    <span className={styles.specValue}>
                      {formatThreatIntelLabel(check.signals_summary.threat_intel_status)}
                    </span>
                  </div>
                )}

                {check.signals_summary.ml_boost_applied && (
                  <div className={styles.specCell}>
                    <span className={styles.specLabel}>
                      <RadarIcon size={13} color="var(--color-suspicious)" />
                      Deteksi Pola ML
                    </span>
                    <span className={styles.specValue}>Indikasi terdeteksi</span>
                  </div>
                )}
              </div>
            </section>
          )}

          {/* Dasar penilaian */}
          <div className={styles.reasonsPanel}>
            <div className={styles.panelHead}>
              <h3 className={styles.panelTitle}>Dasar penilaian</h3>
            </div>
            <ul className={styles.reasonList}>
              {check.reasons.map((reason, i) => (
                <li key={i} className={styles.reasonItem}>
                  <span
                    className={styles.reasonBullet}
                    style={{ background: meta.colorVar }}
                    aria-hidden="true"
                  />
                  <span>{reason}</span>
                </li>
              ))}
            </ul>
          </div>

          {/* Panduan tindak lanjut */}
          <div className={styles.guidePanel}>
            <h3 className={styles.guideTitle}>{RISK_GUIDE_TITLE[level]}</h3>
            <p className={styles.guideText}>{RISK_GUIDE_TEXT[level]}</p>
          </div>

          <div className={styles.actions}>
            <Button fullWidth onClick={() => navigate("/home")}>
              Periksa URL lain
            </Button>
            <Button variant="secondary" fullWidth onClick={() => navigate("/history")}>
              Lihat riwayat
            </Button>
          </div>

          <p className={styles.disclaimer}>
            Hasil tersimpan di riwayat perangkat. Penilaian dapat berubah.
          </p>
        </div>
      </div>
    </Screen>
  );
}
