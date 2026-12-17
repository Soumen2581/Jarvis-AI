# JARVIS UI & Design System Specification

> Companion to `JARVIS_ARCHITECTURE.md`, `JARVIS_INTEGRATION_PLAN.md`, and `JARVIS_DECISIONS.md`.
> Defines the visual identity, tokens, ReactBits usage, central intelligence core, route architecture, and MacBook Air M4 (16 GB unified memory) performance budget for the DevOS → JARVIS frontend (`apps/web`).

---

## 1. Visual Direction

- **Aesthetic:** Cinematic, local-first personal AI operating environment — obsidian atmospheric depth, thin illuminated borders, disciplined glassmorphism, strategic cyan bloom, and precision typography.
- **Anti-patterns:** No generic SaaS cards, no neon overload on every element, no decorative scanlines, no fabricated metrics, no simulated agent executions.
- **Honesty contract:** Every status badge, health check, telemetry readout, and event feed item reflects live DevOS API/SSE data. Unreachable or disabled services display `offline` or `disabled` honestly. Any illustrative preview on the public landing page is explicitly labeled.

---

## 2. Design Tokens (`apps/web/src/app/globals.css`)

| Token | Hex | Role |
| --- | --- | --- |
| `--jarvis-obsidian` | `#05070B` | Primary canvas background |
| `--jarvis-navy` | `#090E17` | Secondary deep backdrop / shell |
| `--jarvis-panel` | `#0C1420` | Standard glass/surface panel |
| `--jarvis-elevated` | `#111D2B` | Elevated hover / active panel |
| `--jarvis-cyan` | `#53DFFF` | Primary accent, active indicators, focus |
| `--jarvis-blue` | `#2589FF` | Secondary electric blue highlights |
| `--jarvis-violet` | `#9275FF` | Reasoning tier & secondary bloom |
| `--jarvis-text` | `#EAF6FF` | Primary legible foreground |
| `--jarvis-muted` | `#8295A8` | Secondary labels & metadata |

### Typography (`apps/web/src/app/layout.tsx`)

- **Display / Headings:** `Space Grotesk` (`--font-display`)
- **UI / Body:** `Inter` (`--font-sans`)
- **Telemetry / Code / Diagnostics:** `IBM Plex Mono` (`--font-mono`, `tabular-nums`)

---

## 3. ReactBits Integration (`apps/web/src/components/reactbits/`)

Only selected official free TypeScript + Tailwind components are included as customizable source code (no invented APIs, no duplicate WebGL stacks):

- **Backgrounds:** `Aurora` (single lazy WebGL/canvas layer, `dpr={1}`, `mouseInteraction={false}`, paused when tab hidden or `prefers-reduced-motion`).
- **Core Visual:** `SignalOrb` (lazy-loaded inside `JarvisOrb`, enhanced with zero-WebGL GPU-composited SVG/CSS orbital rings).
- **Text:** `BlurText`, `DecryptedText`, `CountUp`.
- **Interaction:** `SpotlightCard`, `TiltedCard`, `Magnet`, `AnimatedContent`.
- **Navigation:** `Dock` (`JarvisDock`).

---

## 4. Central Intelligence Core (`JarvisOrb`)

Layered holographic visual combining:
1. Soft radial bloom tinted to the active assistant state.
2. Three GPU-composited SVG orbital rings (outer degree ticks, middle segmented arc, inner dashed tracker) rotating with CSS `transform` (`will-change: transform`) — zero extra canvas/WebGL contexts.
3. Lazy ReactBits `SignalOrb` energy core with pointer parallax (disabled when compact, hidden, or reduced-motion).
4. GPU-composited `AudioWaveform` (`scaleY` bars) rendered strictly when `listening`, `speaking`, or receiving real `audioLevel > 0.02`.

| State | Label | Core Color | Highlight | Motion |
| --- | --- | --- | --- | --- |
| `offline` | Offline | `#334155` | `#64748B` | Paused |
| `initializing` | Initializing | `#2589FF` | `#53DFFF` | Medium spin |
| `idle` | Standby | `#2589FF` | `#53DFFF` | Slow breathing |
| `listening` | Listening | `#53DFFF` | `#CFFAFE` | Active + waveform |
| `processing` | Processing | `#2589FF` | `#BAE6FD` | Elevated |
| `reasoning` | Reasoning | `#9275FF` | `#DDD6FE` | Fast orbital |
| `executing_tool` | Executing Tool | `#06B6D4` | `#53DFFF` | Fast orbital |
| `speaking` | Speaking | `#53DFFF` | `#9275FF` | Active + waveform |
| `interrupted` | Interrupted | `#F59E0B` | `#FDE68A` | Slow |
| `error` | Error | `#F43F5E` | `#FECDD3` | Slow alert |

---

## 5. Route Architecture

| Route | Purpose |
| --- | --- |
| `/` | Public cinematic landing page (hero, intro sequence, labeled preview, capabilities bento, architecture flow, privacy, final CTA, footer) |
| `/app` | Authenticated JARVIS Command Center (optional first-run boot sequence, central orb, telemetry, services, live SSE events, collapsible contextual rail) |
| `/assistant` | Conversation center (`Command JARVIS...`, streaming, markdown, copy, approvals, persistent history) |
| `/agents` | Agent Center (interactive agent network graph, 7 custom JARVIS agents, live SSE activity, fail-closed tool policy grants, trace inspector, 13 engineering specialists) |
| `/usage` | Model Center & Usage (shared Ollama/OpenJarvis catalog, single-model residency badge, `is_local` pricing badges, tier overrides, complexity classifier preview) |
| `/mcp` | MCP Control Center (centralized OpenJarvis MCP registry, search, 4-level risk filter, expandable JSON schemas) |
| `/voice`, `/memory`, `/projects`, `/tasks`, `/execution`, `/history`, `/git`, `/tests`, `/integrations`, `/proactive`, `/settings` | Preserved DevOS control-plane views inside `Shell` |

---

## 6. Boot Sequence (`JarvisBootSequence`)

- Runs automatically once on first visit to `/app` (stored in `localStorage` under `jarvis.boot.completed`) or explicitly via `/app?boot=1`.
- Executes live checks against DevOS API endpoints (`health`, `agents`, `mcp`) and renders `[OK]`, `[--]`, or `[ERR]` strictly from actual responses.
- Supports **Skip**, **Retry**, expandable **Diagnostics**, and instant minimal rendering under `prefers-reduced-motion`.

---

## 7. Performance Budget (MacBook Air M4, 16 GB Unified Memory)

- **Single shared SSE connection:** `JarvisStreamProvider` in `RootLayout` multiplexes one `EventSource` across all views.
- **Tab-visibility pausing:** `usePageVisible()` pauses `Aurora`, `SignalOrb`, orbital ring rotations, and 30-second health polling whenever `document.visibilityState !== "visible"`.
- **WebGL restraint:** Maximum one ambient `Aurora` (`dpr={1}`) + one active `SignalOrb` per viewport. Orbital rings, light rays, and technical grids are pure CSS/SVG.
- **Compositor-only motion:** Ring rotations and waveform bars animate `transform` and `opacity` only (no layout-thrashing `width`/`height` animations).
- **Reduced motion:** All transitions and animations honor `prefers-reduced-motion: reduce`.
