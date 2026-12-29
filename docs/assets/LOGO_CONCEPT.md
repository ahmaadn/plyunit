# `plyunit` Logo Concept

This document summarizes the visual concept, grid construction, color palette, typography, and usage guidelines for the **plyunit** brand identity draft. All SVG assets live in this directory (`docs/assets/`) for review and integration across `README.md` and the MkDocs documentation.

## 1. Philosophy & Metaphor

`plyunit` is a Python 2D game engine built on raylib and a unified native Rust extension (`plyunit._native`), designed around an explicit hierarchy: **`App` → `SceneUnit` → `NodeUnit` → `Component`**.

The primary mark combines two ideas in a single minimal form:
- **Node Tree / Graph** — 4 rounded-square blocks linked by rounded orthogonal connectors, evoking a node editor graph and a 2D tile grid.
- **"P" Monogram** — the 4 nodes and connector path form a crisp letter **"P"** silhouette that stays legible down to 16×16 px.

### Node Roles
```text
  [A] ─────── [B*]      A = Hub / Scene (neutral)
   │           │        B* = Active node / Spark (Emerald/Mint accent)
   │           │
  [C] ─────────┘        C = Junction / Branch (neutral)
   │
  [D]                   D = Root / App (neutral)
```

- **Rounded-square nodes** reinforce modularity, *units*, and 2D tiles.
- **Rounded orthogonal connectors** (90° bends with radius `10`) pair engineering precision with clean node-editor wire styling.
- **Emerald/Mint accent on the top-right node (`B*`)** draws the eye outward along the branch, acting as an active *spark* for the game engine.

## 2. Grid Construction & Proportions

All icon variants are built on a **`64 × 64`** square canvas:

| Element | Value / Coordinates |
| --- | --- |
| Icon canvas (`viewBox`) | `0 0 64 64` |
| Icon ink bounds | `x: 11.5..52.5` (`41`), `y: 7.5..56.5` (`49`), ratio `≈ 0.84` |
| Node size (×4) | `11 × 11`, corner radius `rx="2.6"` |
| Node `A` center (top-left) | `(17, 13)` |
| Node `B*` center (top-right, accent) | `(47, 13)` |
| Node `C` center (mid-left) | `(17, 33)` |
| Node `D` center (bottom-left) | `(17, 51)` |
| Single connector path | `M 17 51 V 13 H 47 V 23 A 10 10 0 0 1 37 33 H 17` |
| Connector stroke width | `5` (standalone icon), `5.2` (app icon) |
| Line caps & joins | `stroke-linecap="round"`, `stroke-linejoin="round"` |
| Inner node gaps | `A↔C = 9`, `C↔D = 7`, `A↔B = 19` |
| App icon container | `64 × 64`, `rx="14"`, inner hairline `1.5`, glyph scaled `0.82` centered |

## 3. Color Palette

The palette maintains strong contrast on both **light** and **dark** backgrounds (matching the MkDocs Material `default` and `slate` schemes).

| Role | Name | Hex | Usage |
| --- | --- | --- | --- |
| Accent (Light Mode) | Emerald 600 | `#059669` | Active node `B*` on light backgrounds (strong non-text contrast on `#FFFFFF`) |
| Accent (Dark Mode / App Icon) | Mint / Emerald 400 | `#34D399` | Active node `B*` on dark backgrounds `#0F172A` / `#111827` / `#1E2129` |
| Accent (Mid Reference) | Emerald 500 | `#10B981` | General brand color (badges, docs highlights, graphics) |
| Dark Neutral | Deep Charcoal | `#111827` | Connectors, 3 secondary nodes, light-mode wordmark, app icon background |
| Hairline Border | Slate Border | `#1E293B` | Subtle `1.5px` border on `plyunit-app-icon.svg` |
| Light Neutral | Off-White | `#F8FAFC` | Connectors, 3 secondary nodes, dark-mode wordmark |

## 4. Wordmark Typography

- **Text**: `plyunit` (always lowercase, single weight, single solid color — consistent with `README.md` and `mkdocs.yml`).
- **Typeface style**: Geometric / neo-grotesk sans-serif, **Bold (700)**, tight tracking **`-0.03em`**.
- **Recommended fonts**: `Plus Jakarta Sans` (primary) or `Inter` (alternative); SVG system fallback stack: `'Segoe UI', system-ui, -apple-system, sans-serif`.
- **Horizontal lockup proportions (`208 × 64`)**:
  - Icon: occupies `0..64` (ink left `11.5`, ink right `52.5`).
  - Icon-to-wordmark gap: `13.5` units (`x="66"`, `y="43"`, `font-size="40"`), with balanced right margin (`≈ 11.5`).

> **Production note:** The lockup SVGs currently render `plyunit` with a `<text>` element so the type stays easy to preview and tweak. Before final distribution, print, or cross-OS packaging without bundled fonts, convert the `<text>` element to *outlined paths* in Figma or Inkscape using `Plus Jakarta Sans Bold`.

## 5. Asset Inventory

| File | Variant | Primary Usage |
| --- | --- | --- |
| `plyunit-icon-light.svg` | Standalone icon, light mode | Light docs headers, white surfaces, print docs |
| `plyunit-icon-dark.svg` | Standalone icon, dark mode | Dark docs headers (`slate`), dark README |
| `plyunit-icon-mono-dark.svg` | Single-color dark icon | Watermarks, monochrome docs, stencils |
| `plyunit-icon-mono-light.svg` | Single-color light icon | Overlays on dark screenshots/banners |
| `plyunit-app-icon.svg` | Rounded-square container | Favicons (`16–32px`), window icons, taskbars, GitHub avatar |
| `plyunit-logo-light.svg` | Horizontal lockup, light | Light README banner, light website/docs header |
| `plyunit-logo-dark.svg` | Horizontal lockup, dark | Dark README banner, dark website/docs header |
| `preview.html` | Local preview page | Visual checks across surfaces and `16px–128px` scales |

## 6. Clear Space, Minimum Sizes & Usage Rules

- **Minimum clear space**: keep at least **1× node width** (`11/64 ≈ 17%` of icon height) empty around all four sides.
- **Recommended minimum sizes**:
  - `plyunit-app-icon.svg`: **16 × 16 px** (browser favicon).
  - `plyunit-icon-*.svg`: **16 × 16 px** (UI icon) — optimal starting at **24 × 24 px**.
  - `plyunit-logo-*.svg`: minimum height **24 px** (width `≈ 78 px`).
- **Do**:
  - Use `light` variants on light backgrounds and `dark` variants on dark backgrounds.
  - Use `plyunit-app-icon.svg` for small square avatars/favicons so the silhouette stays neatly framed across OSes and browsers.
  - Keep the accent color strictly on **1 node** (top-right node `B*`).
- **Do not**:
  - Add drop shadows, gradients, or heavy glow effects.
  - Rotate, stretch, or alter the spacing between nodes and connectors.
  - Recolor each node differently (breaks the single-focus `"P"` monogram).
  - Place `plyunit-icon-light.svg` on dark surfaces or vice versa.

## 7. Integration Snippets

- **GitHub README (`README.md`)** — centered hero lockup with automatic light/dark switching via `<picture>`:
  ```html
  <p align="center">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/assets/plyunit-logo-dark.svg" />
      <source media="(prefers-color-scheme: light)" srcset="docs/assets/plyunit-logo-light.svg" />
      <img alt="plyunit" src="docs/assets/plyunit-logo-light.svg" width="440" />
    </picture>
  </p>
  ```
- **MkDocs Material (`docs/en/index.md` & `docs/id/index.md`)** — theme-aware light/dark switching using `#only-light` / `#only-dark` (Markdown syntax lets MkDocs rewrite relative paths per locale):
  ```markdown
  ![plyunit](../assets/plyunit-logo-light.svg#only-light)
  ![plyunit](../assets/plyunit-logo-dark.svg#only-dark)
  ```
- **MkDocs Material header & favicon (`mkdocs.yml`, optional)**:
  ```yaml
  theme:
    logo: assets/plyunit-icon-dark.svg
    favicon: assets/plyunit-app-icon.svg
  ```
- **Raster export for window/executable icons**: export `plyunit-app-icon.svg` to PNG (`16, 32, 48, 64, 128, 256, 512 px`) and multi-size `.ico` (`16/32/48/256`) for Windows/Nuitka builds.
