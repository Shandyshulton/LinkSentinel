# DESIGN.md — LinkSentinel Visual & UI System

## 1. Product Identity & Aesthetic Direction
- **Product:** LinkSentinel — Fast, zero-login URL phishing inspection tool.
- **Visual Direction:** Warm **Retro Editorial / Tactile Security Instrument** inspired by classic print manuals, Braun/Dieter Rams hardware, and vintage computer terminals. Warm cream paper canvas, crisp ink borders, tactile vermilion CTA accents, and strong typographic hierarchy.
- **Core Mood:** Lively, warm, authoritative, tactile, and trustworthy.

## 2. Anti-Slop Constraints (Strict Rules)
- **NO outer boxed container:** Never trap the desktop application inside a centered white box with wide empty gray margins. Use a full-bleed viewport (`min-height: 100vh`) with architectural `1px` borders dividing regions.
- **NO nested rounded cards:** Maximum 1 surface elevation level. Prefer hairline dividers (`1px solid var(--border-subtle)`) and subtle background shifts over stacked drop-shadows.
- **NO generic AI gradients or marketing fluff pills:** Do not use purple-blue gradients, neon glows, or empty marketing badges (e.g., "100% Private · Zero Login") above headings.
- **NO oversized pill radii on containers:** Use precise, technical corner radii (`6px` for inputs, buttons, and badges; `10px` for primary panels).

## 3. Color System (`frontend/src/styles/tokens.css`)
- **Canvas & Surfaces:**
  - `--bg-canvas`: `#F6F1E7` (Warm cream paper background)
  - `--bg-surface`: `#FFFDF8` (Crisp warm ivory panels, rows, input surfaces)
  - `--bg-subtle`: `#EDE4D3` (Warm sand hover states, technical metadata cells)
- **Borders:**
  - `--border-subtle`: `#D6CCBA` (`1px` warm stone structural divider)
  - `--border-strong`: `#2B2623` (Crisp retro ink borders for interactive controls)
  - `--border-focus`: `#D94E28` (Active input focus ring)
- **Typography Colors:**
  - `--text-primary`: `#1C1917` (Deep warm ink for headings, URLs, primary metrics)
  - `--text-secondary`: `#57534E` (Warm slate for descriptions, labels)
  - `--text-muted`: `#78716C` (Muted sepia-grey for timestamps, helper hints)
- **Brand & Interactive Accents:**
  - `--accent-primary`: `#D94E28` (Retro Vermilion — primary CTA buttons, solid and high-contrast)
  - `--accent-primary-hover`: `#C0401E`
  - `--accent-link`: `#1D5B79` (Classic editorial teal-blue for interactive text links and active indicators)
- **Semantic Risk Palette (Retro-Harmonized & High-Contrast):**
  - **Low Risk (Aman):** Text `#156142` | Surface `#EBF7F0` | Border `#9FD5B9`
  - **Suspicious (Mencurigakan):** Text `#A14F08` | Surface `#FEF5E6` | Border `#F2C98A`
  - **High Risk (Bahaya):** Text `#B91C2C` | Surface `#FDECEE` | Border `#F5A8B0`

## 4. Typography
- **UI & Headings:** `'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif`
  - Page Hero Title: `clamp(1.75rem, 2.8vw, 2.35rem)`, weight `700`, `letter-spacing: -0.025em`, `line-height: 1.15`.
  - Section Headings: `1.05rem`, weight `600`, `letter-spacing: -0.01em`.
  - Overline Labels: `0.6875rem` (`11px`), uppercase, weight `600`, `letter-spacing: 0.06em`.
- **Technical Data, URLs & Metrics:** `'JetBrains Mono', ui-monospace, SFMono-Regular, monospace`
  - Always apply `font-variant-numeric: tabular-nums` to scan counts, ages, and scores.
  - Render all inspected URLs, domains, redirect targets, and defanged links in monospace so lookalike characters (`0`/`O`, `l`/`I`, `xn--`) are easily distinguishable.

## 5. Layout & Responsive Architecture
- **Navigation:**
  - **Desktop (`>= 768px`):** Full-width sticky top bar (`height: 56px`, `background: rgba(250, 250, 250, 0.85)`, `backdrop-filter: blur(8px)`, `border-bottom: 1px solid #E4E4E7`). Inner content aligned to `max-width: 1120px`.
  - **Mobile (`< 768px`):** Fixed bottom navigation bar (`height: 60px`) with crisp icons and labels, comfortable for single-hand thumb reach.
- **HomePage (`/`):**
  - **Left-Aligned Hero Command Zone (`max-width: 1120px`):** Concise headline + 1-sentence subtitle, followed by a unified command input bar (`height: 52px`, `max-width: 820px`) containing URL input, inline **Tempel** button, and integrated solid CTA button **Periksa Tautan**. Below the bar, show compact monospace quick-test links instead of bloated pill buttons.
  - **Asymmetric Telemetry Grid (`1.55fr 1fr` on desktop):**
    - *Left Column:* Clean list of recent scans separated by `1px` dividers (no nested cards per row), showing monospace URL, semantic status dot + label, and relative timestamp.
    - *Right Column:* Device scan metrics (`tabular-nums`) and an **Active Inspection Layers** checklist (`Heuristik Leksikal`, `Model ML 18-Fitur`, `Google Safe Browsing`, `Safe Unshortener`) with green status dots.
- **ResultPage (`/result/:id`):**
  - **2-Column Inspection Report (`1fr 1.2fr`, `max-width: 1120px` on desktop):**
    - *Left Column:* Risk verdict banner with a `4px` left semantic accent bar, monospace URL trace (`URL Diperiksa` -> `Tujuan Akhir Tautan` with redirect hop count and defanged copy button), dynamic share button (`Bagikan Hasil` vs `Bagikan Peringatan`), and compact feedback controls.
    - *Right Column:* 2-column technical specification grid (`Domain & Umur`, `Sertifikat SSL/TLS`, `Reputasi Global` — hidden if skipped) in bordered cells, followed by clear assessment reasons (`Dasar Penilaian`).

## 6. Motion & Accessibility
- Subtle `150ms ease-out` transitions for hover/focus states.
- Respect `@media (prefers-reduced-motion: reduce)`.
- Preserve all existing accessible labels, ARIA roles, and test selectors required by the Vitest suite.