---
name: Lucid
description: A dark cutting room for long talks, with a daylight theme for sunny rooms.
colors:
  ground: "#090d16"
  panel: "#101726"
  active: "#172238"
  line: "#22324f"
  line-2: "#34486d"
  edge: "#5f769e"
  ink: "#edf2fa"
  ink-2: "#8da1be"
  ink-3: "#c3cfe2"
  jade: "#99f6e4"
  gold: "#fbbf24"
  time: "#38bdf8"
  cta: "#22d3ee"
  cta-hover: "#67e3f5"
  cta-ink: "#06131c"
  on: "#0e7490"
  bad: "#fda4af"
  rail: "#0b111d"
  bar: "#5b739b"
typography:
  display:
    fontFamily: "Sora Variable, Noto Sans Tamil, Noto Sans Devanagari, sans-serif"
    fontSize: "clamp(29px, 3.1vw, 42px)"
    fontWeight: 600
    lineHeight: 1.12
    letterSpacing: "-0.03em"
  title:
    fontFamily: "Sora Variable, Noto Sans Tamil, Noto Sans Devanagari, sans-serif"
    fontSize: "21px"
    fontWeight: 600
    lineHeight: 1.25
    letterSpacing: "-0.02em"
  body:
    fontFamily: "Public Sans Variable, Noto Sans Tamil, Noto Sans Devanagari, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.6
  label:
    fontFamily: "Public Sans Variable, Noto Sans Tamil, Noto Sans Devanagari, sans-serif"
    fontSize: "14px"
    fontWeight: 500
    lineHeight: 1.4
  time:
    fontFamily: "Fira Code, Public Sans Variable, monospace"
    fontSize: "0.92em"
    fontWeight: 400
rounded:
  sm: "8px"
  md: "10px"
  lg: "12px"
components:
  button-primary:
    backgroundColor: "{colors.cta}"
    textColor: "{colors.cta-ink}"
    rounded: "{rounded.md}"
    height: "44px"
  button-primary-hover:
    backgroundColor: "{colors.cta-hover}"
  button-secondary:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    height: "44px"
  input:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    height: "44px"
---

# Lucid design system

The approved direction is "Midnight Cine" (`docs/design/prototypes/prototype-b-midnight-cine.html`), with a dark and a light theme of equal standing. The values above are the dark theme. The stylesheet `packages/companion-ui/src/styles.css` is the source for both, and `apps/web/src/app.css` holds the web app's own layout.

## Overview

Lucid looks like a cutting room: the video is the brightest thing on the screen, and the panels around it are slate-indigo and still. The signature element is the strip under the player, a map of the talk made from its real audio. Bars are speech, hollow dots are long pauses, ticks are the moments the insights cite, and the chapters sit below. The bars come from measured levels or they aren't drawn: a talk whose audio Lucid never had gets a plain line with the same chapters.

A person can spend an hour here reading. Text comes first; colour marks what can be clicked or what matters in the talk.

## Colors

| Token | Dark | Light | Used for |
| --- | --- | --- | --- |
| `ground` | #090d16 | #f3f6fa | Page |
| `panel` | #101726 | #ffffff | Companion, fields, cards |
| `active` | #172238 | #e2e9f3 | Selected tab, hovered row |
| `rail` | #0b111d | #e9eef6 | Navigation |
| `line`, `line-2` | #22324f, #34486d | #d3dce9, #b3c1d5 | Dividers, button outlines |
| `edge` | #5f769e | #71829c | Field borders, 3:1 against the page |
| `ink`, `ink-3`, `ink-2` | #edf2fa, #c3cfe2, #8da1be | #0d1626, #2b3a53, #4a5a74 | Headings, reading text, quiet text |
| `jade` on `jade-wash` | #99f6e4 | #0b5f57 | The key phrases in an insight |
| `gold` | #fbbf24 | #92400e | Quotations |
| `time` | #38bdf8 | #0369a1 | Timestamps |
| `cta` | #22d3ee | #0e7490 | The one main action |
| `on` | #0e7490 | #0e7490 | Switches that are on |
| `bad` | #fda4af | #be123c | Errors |
| `bar` | #5b739b | #7587a5 | Speech in the strip |

- One filled `cta` button per view. The rest are outlined.
- `time` belongs to things that move the video. A blue number that does nothing is a bug.
- `jade` marks two to four phrases per point.
- Screens use token names. A raw hex value in a component is a mistake.
- Every pair meets WCAG AA in both themes; the browser tests check it on 26 screens.

## Typography

- Sora 600 for headings, with slight negative tracking.
- Public Sans for everything read, 15 px at 1.6. Fields are 16 px on a phone so iOS doesn't zoom.
- Fira Code for times, durations and money, so digits line up.
- Noto Sans Tamil and Noto Sans Devanagari for those scripts, at line height 1.75, because their marks collide at 1.6. Mark the element with `lang="ta"`, `"hi"` or `"sa"`; the style follows the attribute.
- Nothing is set below 11.5 px, and only the tab labels on a phone go that low.

## Layout

- Desktop: a 56 px rail, the video column, and the companion on the right. The page never scrolls sideways; on wide screens the companion scrolls by itself.
- Below 1060 px the companion moves under the video. Below 760 px the rail becomes a bottom bar.
- The companion adapts to its own width with container queries at 375 and 330 px, because the browser extension will show it in a side panel.
- Every screen holds at 320 px and at 200% zoom.

## Elevation & Depth

Panels are flat and separated by `line`. Only things that float (menus, dialogs, tooltips) get `--lift`, which pairs a shadow with a one-pixel outline so the edge still shows on the dark ground. Dialogs dim the page with `scrim`.

## Shapes

Controls have a 10 px radius, small controls 8 px, the video and cards 12 px. Avatars and switches are round. There are no pills otherwise.

## Components

- **Companion:** four tabs with an icon over a label (Insights, Summary, Comments, Transcript), then copy, share and tune. Arrow keys move between tabs.
- **Strip:** a slider. Click or drag to seek, arrow keys move 10 seconds, and a tooltip names the time and chapter.
- **Segmented control:** two to four exclusive views, such as the transcript scripts.
- **Buttons:** 44 px high, or 36 px inside dense toolbars on a desktop. On a touch screen they are always 44 px.
- **Confirming money:** a dialog that names the amount and the provider. The button repeats the amount.
- **Waiting:** a skeleton in the shape of what is coming, with the current step in words. No percentages unless they are measured.
- **Errors:** what happened, then the one thing to do next, in the place where the content would have been.
- **Icons:** Lucide only, 1.75 stroke. An icon without a label has a tooltip and an accessible name.
- **Motion:** 180 ms for colour, `--ease` for things that arrive. With reduced motion on, nothing moves.

## Do's and Don'ts

- Do show the video from its real source, with a link to it and the speaker's name.
- Do say when something is missing: "Comments aren't available for X videos".
- Don't stand in fake data, invented waveforms or a browser voice for a feature that isn't there.
- Don't put developer words (API, ingest, VAD) on a screen a listener reads.
- Don't use gradients on text, glass panels, or a second accent colour for decoration.
- Don't check a change in one theme only.
