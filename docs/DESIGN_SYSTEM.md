# Design system — JobFacts

A calm, dense, data-first interface. Dark by default with a light theme. The base colour is a deep navy close to the theme colour used by remote-job platforms such as the one this project targets (`#0A1020`); no third-party logo, name or artwork is used.

## 1. Colour tokens

| Token | Dark (default) | Light | Use |
|---|---|---|---|
| `--bg` | `#0A1020` | `#F6F8FC` | page background |
| `--surface` | `#111A2E` | `#FFFFFF` | cards, panels |
| `--surface-2` | `#18233A` | `#EEF2F9` | inputs, table stripes |
| `--border` | `#26324D` | `#D7DEEA` | 1 px borders, dividers |
| `--text` | `#E8EDF7` | `#0F172A` | body text |
| `--text-muted` | `#9AA7BF` | `#55627A` | labels, meta |
| `--accent` | `#5B9BFF` | `#2563EB` | primary buttons, links, focus ring |
| `--accent-ink` | `#06101F` | `#FFFFFF` | text on accent |
| `--ok` | `#34C38F` | `#15803D` | eligible, correct |
| `--warn` | `#F4B740` | `#B45309` | unknown, fallback |
| `--danger` | `#F26D6D` | `#B91C1C` | not eligible, errors, excluded |
| `--info` | `#7CC4FF` | `#0369A1` | preferred countries |

Badges use the colour at 16 % opacity as background and the full colour for text and border, plus an icon or word, so meaning never relies on colour alone. All text/background pairs meet WCAG AA (≥ 4.5:1).

## 2. Typography

| Token | Value |
|---|---|
| Font family | `Inter, "Segoe UI", system-ui, -apple-system, Roboto, sans-serif` |
| Mono | `"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace` |
| `--fs-xs` | 12 px — badges, meta |
| `--fs-sm` | 14 px — labels, table cells |
| `--fs-md` | 15 px — body |
| `--fs-lg` | 18 px — card titles |
| `--fs-xl` | 24 px — page title |
| Weights | 400 body, 500 labels, 600 titles |
| Numbers | `font-variant-numeric: tabular-nums` in tables and pay |

## 3. Spacing, radius, elevation

- Spacing scale (px): 4, 8, 12, 16, 24, 32, 48.
- Radius: 6 px inputs and badges, 10 px cards, 999 px chips.
- Elevation: one shadow only, `0 1px 2px rgb(0 0 0 / .25), 0 8px 24px rgb(0 0 0 / .18)` on cards in dark theme; light theme uses border only.
- Max content width 1,120 px; two columns ≥ 900 px (input left, result right), one column below.

## 4. Components

| Component | Spec |
|---|---|
| **Header** | 56 px, logo-type "JobFacts" in 600 weight, tabs on the left, theme toggle and engine status dot on the right. |
| **Tabs** | Text buttons, active tab has 2 px accent underline. |
| **Button (primary)** | Accent background, accent-ink text, 40 px high, 16 px horizontal padding, spinner replaces label while loading. |
| **Button (ghost)** | Transparent, border token, text token. |
| **Textarea** | Surface-2, mono 14 px, 14 lines high, resizable vertically, counter bottom-right. |
| **Select** | Native select styled with surface-2 and border. |
| **Chip (sample)** | Pill, surface-2, 13 px, hover border accent. |
| **Fact row** | Label (muted, 13 px, uppercase letter-spacing .04em) above value (15 px); *Report a mistake* link appears on hover/focus. |
| **Badge** | 12 px, 2 px × 8 px padding, radius 6, semantic colours above. |
| **Verdict badge** | 14 px, larger padding, icon + word: ✓ Eligible, ★ Preferred, ✕ Not eligible, ? Unknown. |
| **Card** | Surface, border, radius 10, 24 px padding. |
| **Table** | Sticky header, zebra rows with surface-2, numbers right-aligned. |
| **Accuracy bar** | 6 px high track (surface-2) with accent fill, value label right. |
| **Toast** | Bottom-right, surface, 4 s, `role="status"`. |
| **Error card** | Card with 3 px left border danger, title + message + optional action link. |

## 5. Screens

1. **Extract** — left: textarea, sample chips, engine select, Extract button. Right: fact card, country selector with verdict, meta line, Raw JSON panel.
2. **Compare** — engine checkboxes and Compare button on top; one column per engine below, disagreeing rows highlighted with warn background at 10 %.
3. **Evaluation** — full-width table of runs; detail drawer with per-field bars.

## 6. Voice

Short, factual labels. *Not stated* rather than *N/A*. Numbers with units (`$72,000 – $114,000 / year`). No exclamation marks.
