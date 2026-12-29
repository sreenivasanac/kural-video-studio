---
name: Kural Video Studio
description: Direction A (Oxide Verdigris & Mineral Limestone) study-room design system for multilingual transcripts, cadence-honest pacing, and spend-gated voice tools.
colors:
  ochre-primary: "#9F5306"
  ochre-hover: "#834304"
  ochre-ink: "#FFFDF9"
  ochre-soft: "#FDF3E4"
  ochre-border: "#E5BC86"
  verdigris-rail: "#103736"
  verdigris-surface: "#174645"
  verdigris-surface-hover: "#1E5352"
  verdigris-ink: "#F2F7F6"
  verdigris-muted: "#A9C5C2"
  verdigris-accent-tint: "#F5C384"
  verdigris-online: "#48C7A1"
  stage-obsidian: "#0D2020"
  mineral-jade: "#146E5A"
  mineral-jade-soft: "#E5F3EF"
  mineral-jade-border: "#A3D4C7"
  terracotta-warn: "#B04B19"
  terracotta-soft: "#FDEEE8"
  terracotta-border: "#E7B6A2"
  limestone-ground: "#F2F4EE"
  chalk-surface: "#FCFDFB"
  limestone-subtle: "#EAECE5"
  hairline-border: "#D6DCD4"
  strong-border: "#B8C3B8"
  charcoal-ink: "#11201F"
  slate-teal-ink: "#415553"
  muted-teal-ink: "#526764"
typography:
  display:
    fontFamily: "'Figtree', 'Noto Sans Tamil', 'Noto Sans Devanagari', -apple-system, BlinkMacSystemFont, sans-serif"
    fontSize: "2.75rem"
    fontWeight: 600
    lineHeight: 1.15
    letterSpacing: "-0.028em"
  headline:
    fontFamily: "'Figtree', 'Noto Sans Tamil', 'Noto Sans Devanagari', -apple-system, BlinkMacSystemFont, sans-serif"
    fontSize: "1.375rem"
    fontWeight: 600
    lineHeight: 1.25
    letterSpacing: "-0.02em"
  title:
    fontFamily: "'Figtree', 'Noto Sans Tamil', 'Noto Sans Devanagari', -apple-system, BlinkMacSystemFont, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: "-0.01em"
  body:
    fontFamily: "'Figtree', 'Noto Sans Tamil', 'Noto Sans Devanagari', -apple-system, BlinkMacSystemFont, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.65
    letterSpacing: "0em"
  label:
    fontFamily: "'Figtree', 'Noto Sans Tamil', 'Noto Sans Devanagari', -apple-system, BlinkMacSystemFont, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 500
    lineHeight: 1.4
    letterSpacing: "0em"
  mono-tabular:
    fontFamily: "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace"
    fontSize: "0.75rem"
    fontWeight: 500
    lineHeight: 1.35
    letterSpacing: "0em"
    fontFeature: "tnum"
  metric-tabular:
    fontFamily: "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace"
    fontSize: "1.25rem"
    fontWeight: 600
    lineHeight: 1.2
    letterSpacing: "-0.02em"
    fontFeature: "tnum"
rounded:
  sm: "6px"
  md: "10px"
  lg: "14px"
  car-deck: "22px"
  pill: "999px"
spacing:
  xs: "6px"
  sm: "10px"
  md: "14px"
  panel: "18px"
  stage: "24px"
  rail: "236px"
  extension: "380px"
components:
  button-primary:
    backgroundColor: "{colors.ochre-primary}"
    textColor: "{colors.ochre-ink}"
    rounded: "{rounded.md}"
    padding: "0 16px"
    height: "38px"
  button-primary-hover:
    backgroundColor: "{colors.ochre-hover}"
    textColor: "{colors.ochre-ink}"
  button-outline:
    backgroundColor: "{colors.chalk-surface}"
    textColor: "{colors.charcoal-ink}"
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "36px"
  button-outline-hover:
    backgroundColor: "{colors.limestone-subtle}"
    textColor: "{colors.charcoal-ink}"
  rail-nav-item:
    backgroundColor: "{colors.verdigris-rail}"
    textColor: "{colors.verdigris-muted}"
    rounded: "{rounded.md}"
    padding: "0 10px"
    height: "40px"
  rail-nav-item-active:
    backgroundColor: "{colors.verdigris-surface}"
    textColor: "{colors.verdigris-ink}"
  script-tab-group:
    backgroundColor: "{colors.limestone-subtle}"
    textColor: "{colors.slate-teal-ink}"
    rounded: "{rounded.md}"
    padding: "2px"
  script-tab-active:
    backgroundColor: "{colors.chalk-surface}"
    textColor: "{colors.charcoal-ink}"
    rounded: "{rounded.sm}"
    padding: "5px 11px"
  transcript-clause:
    backgroundColor: "{colors.chalk-surface}"
    textColor: "{colors.charcoal-ink}"
    rounded: "{rounded.md}"
    padding: "13px 16px"
  transcript-clause-active:
    backgroundColor: "{colors.ochre-soft}"
    textColor: "{colors.charcoal-ink}"
  vad-cadence-chip:
    backgroundColor: "{colors.mineral-jade-soft}"
    textColor: "{colors.mineral-jade}"
    rounded: "{rounded.pill}"
    padding: "2px 9px"
  voice-spend-gate:
    backgroundColor: "{colors.terracotta-soft}"
    textColor: "{colors.terracotta-warn}"
    padding: "16px 18px"
  switch-toggle:
    backgroundColor: "{colors.strong-border}"
    rounded: "{rounded.pill}"
    width: "44px"
    height: "24px"
  switch-toggle-checked:
    backgroundColor: "{colors.ochre-primary}"
---

# Design System: Kural Video Studio

## Overview

**Creative North Star: "The Oxide-Verdigris Study Room"**

Kural Video Studio is a calm daylight architectural study room (Direction A, `seed:6fd98e25b8f91970`): a deep Chettinad oxide-verdigris navigation rail beside warm mineral-limestone paper and chalk reading sheets. Long-form Tamil, Devanagari, and English discourses sit comfortably alongside cadence sliders, local daemon telemetry, and spend gates without fatigue.

This visual world rejects both bright-white indigo SaaS clutter and near-black glowing neon waveform costumes. Five catalog disciplines anchor every screen: split-flap fixed-width tabular timing honesty, J-card right-aligned running-time anchors, botanical folio registered dual-baseline cadence comparison, streaming-wall spotlight active-clause isolation, and Labanotation proportional fill-coded acoustic states.

One shared stylesheet (`packages/ui/src/tokens.css`), extended by `apps/web/src/styles/app.css` and mirrored in `apps/extension/src/sidepanel/styles.css`, unifies the responsive Web PWA and 380px Chrome/Comet side panel while isolating paid Voice/GPU jobs behind unmistakable terracotta spend gates.

**Key Characteristics:**
- Deep Chettinad oxide-verdigris rail (`#103736`) paired with daylight mineral-limestone ground (`#F2F4EE`) and chalk reading panels (`#FCFDFB`).
- Burnished saffron-ochre primary action and active-clause spotlight (`#9F5306`, >= 5.5:1 AA contrast), strictly one filled button per view.
- Mineral jade (`#146E5A`) reserved exclusively for preserved breath margins, `$0` local compute, and duration savings.
- Terracotta warning family (`#B04B19` on `#FDEEE8`) isolating paid Voice/GPU spend gates, cap breaches, and exceptions.
- Multilingual `Figtree` + `Noto Sans Tamil` + `Noto Sans Devanagari` prose paired with tabular `JetBrains Mono` timings and costs.
- Flat `1px solid #D6DCD4` hairlines, zero nested cards, pointer-gated hovers, and `>= 44px` mobile/Car touch targets.

## Colors

An architectural daylight palette balancing a deep oxide-verdigris spine against warm limestone paper, disciplined ochre focus, jade breath safety, and terracotta spend boundaries.

### Primary
- **Burnished Saffron Ochre** (`#9F5306`, `--accent`): Primary filled CTA, active timestamp stamp, progress fill, sliders, checked switches, and `:focus-visible` ring (5.57:1 on `#FFFDF9`, 5.54:1 on chalk).
- **Deep Ochre Hover** (`#834304`, `--accent-hover`): Fine-pointer hover for primary buttons (7.46:1 AAA).
- **Warm Chalk Ink** (`#FFFDF9`, `--accent-ink`): Text on filled ochre buttons, active timestamps, and Car Listen active lines.
- **Saffron Parchment Tint** (`#FDF3E4`, `--accent-soft`): Active transcript clause wash, selected Voice engine fill, and text selection.
- **Warm Ochre Border** (`#E5BC86`, `--accent-border`): Active transcript row and citation chip border.

### Secondary
- **Chettinad Oxide Verdigris** (`#103736`, `--rail-bg`): 236px desktop rail, landing nav, extension header, Car Listen deck, and spoken VAD bars.
- **Verdigris Elevated Surface** (`#174645`, `--rail-surface`): Active rail mode indicator, active discourse row, and mobile discourse picker.
- **Verdigris Hover Surface** (`#1E5352`, `--rail-surface-hover`): Hover state for rail and extension header buttons.
- **Rail Mist Ink** (`#F2F7F6`, `--rail-ink`): Primary text on dark verdigris (11.97:1 AAA).
- **Rail Sage Muted** (`#A9C5C2`, `--rail-muted`): Inactive rail labels and secondary Car lines (7.06:1 AAA on `#103736`, 5.73:1 AA on `#174645`).
- **Rail Saffron Tint** (`#F5C384`, `--rail-accent-tint`): Active rail metadata and cloud-route dot (6.52:1 AA on `#174645`).
- **Local Daemon Mint** (`#48C7A1`, `--rail-dot-online`): Live indicator dot for paired Mac M4 Pro local compute.
- **Monitor Obsidian** (`#0D2020`, `--stage-bg`): 16:9 dark video monitor stage with `rgba(11, 24, 24, 0.86)` caption scrim.

### Tertiary
- **Mineral Jade** (`#146E5A`, `--jade`): Preserved breaths, `$0` local compute, and time-saved readouts (6.04:1 on chalk, 5.40:1 on `#E5F3EF`).
- **Jade Breath Wash** (`#E5F3EF`, `--jade-soft`) & **Jade Hairline Border** (`#A3D4C7`, `--jade-border`): Preserved-breath VAD spans, live-pacing active banner, and confirmation notices.
- **Terracotta Warn** (`#B04B19`, `--warn`): Paid Voice/GPU spend-gate titles, over-cap totals, exception badges, and error alerts (4.80:1 AA on `#FDEEE8`).
- **Terracotta Gate Wash** (`#FDEEE8`, `--warn-soft`) & **Terracotta Gate Border** (`#E7B6A2`, `--warn-border`): Flush Voice confirmation band, cut dead-air VAD spans, and critical errors.

### Neutral
- **Mineral Limestone Ground** (`#F2F4EE`, `--ground`): Page canvas, topbar metric well, VAD track, and flush footers.
- **Chalk Reading Surface** (`#FCFDFB`, `--surface`): Primary panels and extension body.
- **Limestone Subtle** (`#EAECE5`, `--surface-subtle`): Segmented tracks, inactive timestamps, outline hovers, and skeleton shimmer.
- **Limestone Hairline Border** (`#D6DCD4`, `--border`) & **Pressed Limestone Border** (`#B8C3B8`, `--border-strong`): Panel hairlines, field borders, outline buttons, and unchecked switches.
- **Charcoal-Teal Ink** (`#11201F`, `--ink`), **Slate-Teal Ink** (`#415553`, `--ink-secondary`), **Muted-Teal Ink** (`#526764`, `--ink-muted`): Primary (16.46:1 AAA), dimmed prose (7.77:1 AAA), and metadata/timestamps (5.91:1 on chalk, 5.06:1 AA on `#EAECE5`).

### Named Rules
**The One Filled Ochre Rule.** Every view—and every dialog or drawer treated as its own view—permits at most one filled burnished-ochre primary button (`#9F5306`); peer actions use chalk outline (`#FCFDFB` + `#B8C3B8`) or ghost buttons.

**The Semantic Color Isolation Rule.** Ochre signals primary action and active reading position, jade exclusively marks `$0` local compute and preserved breaths, and terracotta exclusively guards paid Voice/GPU spend gates and exceptions.

## Typography

**Display / Body / Label-Mono Fonts:** `Figtree` pairs in one unified stack with `Noto Sans Tamil` and `Noto Sans Devanagari` (`'Figtree', 'Noto Sans Tamil', 'Noto Sans Devanagari', -apple-system, BlinkMacSystemFont, sans-serif`) for seamless code-mixed Indic reading, while `JetBrains Mono` (`font-variant-numeric: tabular-nums`) anchors timestamps, duration deltas, and dollar estimates.

### Hierarchy
- **Display** (`600`, `clamp(30px, 4.4vw, 44px)` / `2.75rem`, `1.15`, `-0.028em`): Landing hero headline only.
- **Headline** (`600`, `22px` desktop / `18px` mobile, `1.25`, `-0.02em`): Discourse and Studio route titles.
- **Title** (`600`, `15px`, `1.3`, `-0.01em`): Panel, rail brand, and drawer titles.
- **Body** (`400`, `15px` web / `13px` ext, `1.65` web / `1.55` ext, `66ch` max measure): Synchronized multilingual transcript clauses and summaries.
- **Label** (`500`, `13px` web / `11.5px–12.5px` ext, `1.4`): Buttons, tabs, form labels, and rail nav items.
- **Mono-Tabular** (`500`, `12px`, `1.35`, `tnum`): Timestamps (`00:34`), right-aligned J-card durations (`18s`), and cost caps (`$1.00`).
- **Metric-Tabular** (`600`, `20px`, `1.2`, `-0.02em`, `tnum`): Pace duration and savings tiles (`1h 24m`, `54m`, `-36%`).

### Named Rules
**The Multilingual Baseline Rule.** Code-mixed transcript rows keep `line-height: 1.65` (`1.55` in the 380px side panel) and `max-width: 66ch` so Tamil *uyirmei* and Devanagari *shirorekha* glyphs never clip across wrapped lines.

**The Weight-Invariant Selection Rule.** Selecting or hovering tabs, script switchers, rail items, or demo chips never changes `font-weight` or `font-size` (isolated Car Listen vertical spotlight excepted), preventing layout shift.

## Layout

Desktop Studio (`1440x900`) pairs a sticky `236px` oxide-verdigris rail with a fluid limestone stage (`236px minmax(0, 1fr)`), sticky topbar, two-column workspace (`minmax(0, 1.55fr) minmax(300px, 1fr)`, `20px` gap, `96px` transport clearance) for `Read`/`Pace`/`Voice`, `1120px` single column for `Queue`/`Settings`, and `1180px` container for Landing.

At `<= 980px` (`390x844` mobile PWA), the rail collapses into a compact verdigris mode strip and `44px` discourse selector so the active clause and transport dock stay above the fold. Every interactive control (buttons, `44x44px` icon triggers, `44px` transport play button, script tabs) meets `>= 44px`, Car Listen scales to `62px`/`78px` thumb targets, and `ConfigDrawer` becomes an `85vh` bottom sheet.

The Chrome/Comet MV3 side panel (`380px`, `12px` padding, `10px` gap) holds strictly two tabs—`Read` (4-script transcript + summary) and `$0` live `Pace`—plus `Open in Studio ↗` and a slide-over `SettingsDrawer`. Paid Voice/GPU and batch queues stay in the full Studio.

## Elevation & Depth

Flat daylight tonal layering (`#F2F4EE` ground -> `#FCFDFB` panels + `1px solid #D6DCD4` hairlines) replaces decorative drop shadows.

**Shadow Vocabulary:**
- **Work panels** (`none`): Surface contrast and `1px solid #D6DCD4` hairlines only.
- **Extension active pill** (`0 1px 2px rgba(17, 32, 31, 0.08)`): Subtle lift inside the 380px script switcher.
- **Extension settings drawer** (`-8px 0 24px rgba(16, 55, 54, 0.16)`): Slide-over separation inside 380px.
- **Drawer scrim** (`rgba(12, 26, 26, 0.45)`) & **Caption scrim** (`rgba(11, 24, 24, 0.86)`): Modal and 16:9 stage legibility veils.

### Named Rules
**The Zero-Nested-Cards Rule.** Never nest a bordered card inside another bordered card; separate internal zones (Pace metrics, Voice Spend Gate, Settings rows) with flush `1px` dividers and `#F2F4EE` or `#FDEEE8` tonal bands.

## Shapes

Quiet architectural radii: `6px` (`--radius-sm`, timestamps/code), `10px` (`--radius-md`, buttons/fields/rows/ribbons), `14px` (`--radius-lg`, panels), `22px` (`16px` under `640px`, Car deck), and `999px` (`--radius-pill`, switches/badges/progress). `KuralMark` is a 5-pillar symmetric waveform (`24x24`, `stroke-width: 2.1`) in a `30px` ochre square (`8px` radius). VAD cadence segments double-encode state with fill + stroke: solid `#103736` (active `#9F5306`) speech, `#E5F3EF` + `1.5px solid #146E5A` preserved breath, and `#FDEEE8` + `1px dashed #B04B19` cut dead air.

## Components

- **Buttons (`.kural-btn-primary`, `.kural-btn-outline`, `.kural-btn-ghost`, `.kural-icon-btn`):** Primary `#9F5306` / `#FFFDF9` (`38px`, `0 16px`, `10px` radius, hover `#834304`, active `scale(0.985)`, disabled `0.45`); Outline `#FCFDFB` + `#B8C3B8` (`36px`, `0 12px`, hover `#EAECE5`); Focus `2px solid #9F5306` (`2px` offset); all `>= 44px` on `<= 980px`.
- **Rail Nav & Discourse Items (`.rail-nav-btn`, `.talk-item`):** Full-width `<button>` on `#103736` with right-aligned tabular metadata (`4 scripts`, `-36%`, `7m`); active indicator `#174645` + `#F5C384` meta, constant weight `500`.
- **Script Switcher (`.kural-seg-group`, `.kural-seg-btn`):** `#EAECE5` track (`2px` pad, `10px` radius), weight-invariant `500` tabs (`Codemix`, `Native`, `Translit`, `English`) with `180ms cubic-bezier(0.23, 1, 0.32, 1)` chalk pill.
- **Transcript Clause Row (`.kural-transcript-row`):** Full-width `<button>` (`56px minmax(0, 1fr) 44px`, `13px 16px` pad). Active row highlights in `#FDF3E4` + `#E5BC86` border with inverted `#9F5306` timestamp; inactive text dims to `#415553`.
- **VAD Cadence Ribbon & Legend (`.kural-vad-ribbon`, `.kural-vad-legend`):** Stacked `60.0s` original vs compressed aligned baseline (`44px` web / `28px` ext) with fill-and-stroke coded speech, jade breath, and dashed terracotta cut segments.
- **Voice Spend Gate Banner:** Flush bottom band (`#FDEEE8`, `1px solid #E7B6A2` top border, `16px 18px` pad) pairing cap status (`#146E5A` or `#B04B19`), 3-column tabular breakdown (`Audio voice engine`, `MuseTalk 1.5 GPU`, `Estimated total`), mandatory 30s-preview checkbox, and disabled-until-confirmed `Approve & Render` button.
- **Switch Toggle & Transport / Car Deck:** `@base-ui/react` `Switch` (`44x24px` pill, `#B8C3B8` -> `#9F5306` / `#146E5A`), fixed bottom dock (`44px` `#103736` play circle), and `#103736` Car Listen deck (`62px` skip, `78px` play).

## Do's and Don'ts

### Do:
- **Do** consume tokens from `packages/ui/src/tokens.css` (mirrored in `apps/extension/src/sidepanel/styles.css`)—never raw hex literals in components.
- **Do** make every interactive row (transcript clauses, chapters, rail discourses, extension summary points) clickable across its full width via a real `<button>` or `<a>` with an always-visible cue.
- **Do** keep open mode, talk, script, inspector tab, and search query in URL params (`?talk=&mode=&script=&q=&tab=`) with zero personal data so reload, Back, and shared links restore exact state.
- **Do** permit strictly one filled `#9F5306` primary button per view (and per dialog/drawer); style sibling actions as chalk outline or ghost buttons.
- **Do** reserve badges (`.kural-badge-exception`, `.kural-badge-sample`) for exceptions, paid gates, and sample disclaimers—render normal statuses (`completed`, `queued`, `done`) as plain tabular text.
- **Do** keep only decision-guiding counts/metrics and separate adjacent facts with flex/grid spacing or columns rather than strings joined by `·` or `|`.
- **Do** show one single-shape loading skeleton matching the final desktop two-column or mobile single-column layout—never a second skeleton or premature empty state.
- **Do** keep `font-weight` and `font-size` invariant on hover/selection across tabs, script switchers, rail items, and chips so adjacent controls never shift.
- **Do** keep `ConfigDrawer` and `SettingsDrawer` single-level (never a dialog inside a dialog) and apply shared pattern fixes across Web Studio, Landing, States Review, and the 380px extension together.
- **Do** enforce `>= 44px` touch targets on mobile (`<= 980px`) and Car Listen, honor `prefers-reduced-motion: reduce`, and gate hover rules to `@media (hover: hover) and (pointer: fine)`.

### Don't:
- **Don't** use bright-white indigo SaaS themes, near-black neon waveforms, or drop-shadow cards on limestone surfaces.
- **Don't** nest bordered cards inside bordered cards; use flush `1px solid #D6DCD4` dividers and `#F2F4EE` or `#FDEEE8` tonal bands.
- **Don't** add paid Voice/GPU controls or batch queues to the 380px Chrome/Comet side panel—keep it strictly `Read`, `$0` live `Pace`, and `Open in Studio ↗`.
- **Don't** allow one-tap paid Voice or MuseTalk 1.5 GPU runs; always require the 30-second sample preview, within-cap dollar estimate, and explicit checkbox confirmation.
- **Don't** join side-by-side metadata with `·` or `|`, or let muted text drop below WCAG AA `4.5:1` (`#526764` minimum on `#EAECE5`).
- **Don't** fabricate testimonials, metrics, or unlabeled mock talks—offline/unauthenticated previews must show `Sample demo data`.
