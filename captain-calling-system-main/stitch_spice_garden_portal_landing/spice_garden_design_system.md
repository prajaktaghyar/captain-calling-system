---
name: "Spice Garden — Fresh Mint Portal"
description: "Airy off-white surfaces, pure white 24px-radius cards with whisper-soft borders, jet-black typography and primary pills, and glowing pastel-mint gradient accents for local-network hospitality coordination."
---

## Overview

**Spice Garden — Fresh Mint Portal** is a light-first, ultra-clean operational interface designed for local-network restaurant floor coordination. Drawing inspiration from modern high-clarity SaaS dashboards, it pairs an airy off-white canvas (`#F6F7F6`) and crisp white cards (`#FFFFFF`, `24px` radius, `1px` `#ECEFED` border) with decisive jet-black (`#0F1110`) typography and glowing pastel-mint gradients (`#7CFF9B` to `#C4FFD6`). The visual tone is calm, immediate, and hardware-reliable—communicating offline readiness without visual clutter.

## Colors

The palette anchors on a pure off-white canvas and crisp white cards, using jet-black for high-contrast typography and primary actions, and a luminous pastel-mint gradient for signature highlights, active status, and Captain portal emphasis.

- **Mint Accent (`#7CFF9B` → `#C4FFD6`):** Signature glowing highlight used on the brand mark, Admin card top edge highlight, and the Captain primary action pill. Paired with `#0F1110` text for maximum legibility.
- **Jet Black (`#0F1110`):** Primary text, display headings, and the solid Admin portal pill button.
- **Airy Neutrals (`#F6F7F6` / `#FFFFFF` / `#ECEFED`):** Canvas ground, pure white card surfaces, and hairline 1px card borders.

```yaml
colors:
  mint-start: "#7CFF9B"
  mint-end: "#C4FFD6"
  mint-soft: "#E6F5E4"
  mint-text: "#006D31"
  success: "#07833E"
  warning: "#856F3B"
  error: "#BA1A1A"
  light:
    primary: "#0F1110"
    on-primary: "#FFFFFF"
    primary-container: "#7CFF9B"
    on-primary-container: "#0F1110"
    secondary-container: "#C4FFD6"
    on-secondary-container: "#00210A"
    surface: "#F6F7F6"
    on-surface: "#0F1110"
    surface-container: "#FFFFFF"
    on-surface-variant: "#5C5F5E"
    outline: "#ECEFED"
    outline-variant: "#E1E3E2"
  dark:
    primary: "#7CFF9B"
    on-primary: "#0B0D0C"
    primary-container: "#7CFF9B"
    on-primary-container: "#0B0D0C"
    secondary-container: "#173121"
    on-secondary-container: "#9EFFB5"
    surface: "#0B0D0C"
    on-surface: "#F2F5F3"
    surface-container: "#141715"
    on-surface-variant: "#A1A7A3"
    outline: "#232825"
    outline-variant: "#2E3531"
    success: "#188C4B"
    warning: "#8C7847"
    error: "#CB5252"
```

## Typography

Geometric sans-serif **Plus Jakarta Sans** drives display headings, card titles, and pill buttons with crisp, modern proportions. **Inter** supports descriptions, status badges, and footer metadata with high legibility at small sizes.

```yaml
typography:
  display-lg:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 48px
    fontWeight: 700
    lineHeight: 56px
    letterSpacing: -1px
  display-lg-mobile:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 32px
    fontWeight: 700
    lineHeight: 38px
    letterSpacing: -0.5px
  headline-lg:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 28px
    fontWeight: 600
    lineHeight: 34px
    letterSpacing: -0.5px
  headline-md:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 22px
    fontWeight: 600
    lineHeight: 28px
    letterSpacing: -0.25px
  title-md:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: -0.15px
  body-lg:
    fontFamily: "Inter"
    fontSize: 16px
    fontWeight: 400
    lineHeight: 24px
    letterSpacing: 0px
  body-md:
    fontFamily: "Inter"
    fontSize: 15px
    fontWeight: 400
    lineHeight: 22px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 14px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: 0px
  label-md:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 18px
    letterSpacing: 0px
  label-sm:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0.1px
```

## Layout & Spacing

The portal uses a centered **Fixed-Max-Width Grid** (`max-w-5xl` / `1024px`) on desktop with generous vertical and horizontal breathing room, collapsing cleanly into a single-column stack on mobile viewports. Spacing follows a strict `8px` base rhythm (`4px` micro-step).

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 16px
  gutter-lg: 24px
  gutter-xl: 32px
  section: 48px
  page-margin: 32px
```

## Elevation & Depth

Cards sit on pure white (`#FFFFFF`) over an airy off-white canvas (`#F6F7F6`), separated by crisp `1px` `#ECEFED` borders and whisper-soft ambient shadows (`0 8px 24px -8px rgba(15, 17, 16, 0.05)`). On hover, interactive portal cards lift gently and emit a soft pastel-mint ambient glow (`0 20px 44px -12px rgba(124, 255, 155, 0.35)`).

## Shapes

Generous `24px` (`rounded-xl`) corners define primary portal cards, paired with full-pill (`9999px`) buttons, status badges, and circular icon actions.

```yaml
rounded:
  sm: 8px
  DEFAULT: 12px
  md: 12px
  lg: 16px
  xl: 24px
  full: 9999px
```

## Motion & Micro-interaction

Motion is responsive and weightless. Interactive portal cards lift subtly (`translateY(-4px)`) on hover while their corner diagonal arrow (`↗`) nudges diagonally (`translate(3px, -3px)`). Only `transform`, `opacity`, and `box-shadow` animate, honoring `prefers-reduced-motion`.

```yaml
motion:
  card-hover:
    duration: 220ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
  arrow-nudge:
    duration: 200ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
  button-press:
    duration: 120ms
    delay: 0ms
    timingFunction: ease-out
```

## Voice & Content Strategy

Copy is direct, operational, and concise—written in sentence case for descriptions and title case for portal names and primary actions. Every action button uses a clear verb phrase (`Open Admin`, `Open Captain`). Hardware and network status indicators remain factual and calm (`System Online — Local Wi-Fi`, `Works offline on local Wi-Fi · Powered by ESP32`).

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Typography** → `@components/typography.html` — `typography-display`, `typography-body`, `typography-label`
