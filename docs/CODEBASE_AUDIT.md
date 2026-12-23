# AegisCI — Phase 0: Forensic Codebase Audit

**Audit Date:** 2026-12-21  
**Repository Root:** `E:\AgeisCI`  
**Scope:** Full read-only forensic inspection of source code, assets, build/lint toolchain, performance, security, and architecture. No application source code was modified during this audit.

---

## Verification Check Summary

| Check | Command | Exit Code | Result |
| --- | --- | --- | --- |
| Lint | `npm run lint` (`oxlint`) | `0` | 0 errors, 0 warnings (25 files, 116 rules, 63 ms) |
| Type Check | `npx tsc --noEmit` | `0` | 0 TypeScript errors |
| Production Build | `npm run build` (`tsc -b && vite build`) | `0` | Built in 3.35 s, **2 Vite warnings** (chunk > 500 kB, ineffective dynamic import) |
| Browser Console (Live QA) | `http://localhost:5173` @ 1440×900 | — | 0 errors, **2 runtime warnings** (`motion.dev` reduced motion, `THREE.Clock` deprecated) |
| Git / Version Control | `Test-Path .git` | — | **Not initialized** (no `.git`, no root `.gitignore`) |

---

## 1. Current Architecture

AegisCI is currently a **frontend-only single-page application (SPA)** built with React 19, TypeScript 7 (preview), Vite 8, Tailwind CSS v4, React Router v7, Framer Motion v15, GSAP v3, Recharts v3, and React Three Fiber v9 (`three` `0.187.0`).

```text
E:\AgeisCI\
├── frontend\                       # Vite + React + TS SPA (only runnable app)
│   ├── index.html                  # Light studio canvas (#c8c9cb), Gilroy title/meta
│   ├── package.json                # Dependencies & scripts (dev, build, lint, preview)
│   ├── public\
│   │   ├── assets\                 # Copied high-res PNG renders (5.09 MB total)
│   │   │   ├── oqo-sphere.png      # 2.03 MB (1600×1000 PNG)
│   │   │   └── oqo-swarm-detail.png# 3.06 MB (1600×1000 PNG)
│   │   ├── fonts\                  # 8 Gilroy font files (~640 KB)
│   │   ├── favicon.svg             # 9.5 KB (unreferenced in index.html)
│   │   └── icons.svg               # 5.0 KB (unreferenced template asset)
│   ├── src\
│   │   ├── main.tsx                # StrictMode root mount
│   │   ├── index.css               # Gilroy @font-face, OQO design tokens, utilities
│   │   ├── App.tsx                 # BrowserRouter + static route definitions
│   │   ├── App.css                 # Unused Vite template CSS (2.9 KB)
│   │   ├── assets\                 # Unused Vite template images (hero.png, react.svg, vite.svg)
│   │   ├── components\
│   │   │   ├── brand\AegisLogo.tsx
│   │   │   ├── layout\{Navbar,Footer}.tsx
│   │   │   ├── three\
│   │   │   │   ├── OqoBeadCapsuleScene.tsx   # Active 3D hero & design system scene
│   │   │   │   └── SecurityGatewayScene.tsx  # Unreferenced legacy 3D scene
│   │   │   └── ui\{Badge,Button,Card,Container,Icon,Section}.tsx
│   │   ├── data\demoData.ts        # Hardcoded KPI, chart, and action arrays
│   │   ├── layouts\AppLayout.tsx   # Console sidebar & header shell
│   │   ├── lib\{motion,utils}.ts   # Framer/GSAP helpers & cn() class merger
│   │   └── pages\
│   │       ├── LandingPage.tsx           # OQO-styled public editorial landing page
│   │       ├── DesignSystemPage.tsx      # Token & component showcase + live 3D capsule
│   │       ├── OverviewPage.tsx          # Dashboard KPIs, area chart, actions table
│   │       ├── AgentLabPage.tsx          # 3 hardcoded verification scenarios
│   │       ├── ContractStudioPage.tsx    # Draft creation & naive prefix path evaluator
│   │       ├── PolicyEnginePage.tsx      # 4 hardcoded toggleable rules
│   │       └── ModulePlaceholder.tsx     # Stub used by 6 console routes
│   └── dist\                       # Built bundle (7.69 MB total)
├── oqo-assets\                     # 21.07 MB design source archive (video, .fig, .blend, fonts)
└── (no backend/, no .git/, no .env, no tests/)
```

**Routing Map (`frontend/src/App.tsx`):**
- `/` → `LandingPage`
- `/design-system` → `DesignSystemPage`
- `/app` → `AppLayout`
  - `/app` (index) → `OverviewPage`
  - `/app/contracts` → `ContractStudioPage`
  - `/app/agent-lab` → `AgentLabPage`
  - `/app/policies` → `PolicyEnginePage`
  - `/app/provenance`, `/app/drift`, `/app/digital-twin`, `/app/audit`, `/app/github`, `/app/settings` → `ModulePlaceholder`
- `*` → `<Navigate to="/" replace />`

---

## 2. Existing Functional Features

- **Public Landing Page (`/`)**:
  - Top hairline bar with brand wordmark, console link, and fullscreen navigation drawer (`menuOpen` state).
  - Hero featuring an interactive 3D glossy bead swarm (`OqoBeadCapsuleScene`) that morphs from a sphere into a horizontal pill capsule, pointer repulsion, verdict tint switching (`ALLOW`, `DENY`, `ESCALATE`), chevron verdict cycling, and intro replay.
  - Scroll-linked GSAP + ScrollTrigger parallax animations for `oqo-sphere.png` (Section 01) and `oqo-swarm-detail.png` (Section 02).
  - Interactive Live Decision Dossier (Section 03) synced to hero verdict state.
  - Expandable 5-layer System Architecture accordion (Section 04).
  - 6-module hairline grid linking directly into `/app/*` routes (Section 05).
- **Design System (`/design-system`)**: Token swatches, Gilroy type scale, buttons, badges, icon tones, and an interactive `OqoBeadCapsuleScene` preview.
- **Console (`/app`)**:
  - Responsive sidebar drawer (`AppLayout`).
  - `OverviewPage`: KPI summary cards, 24h Recharts `AreaChart`, client-side status filter (`all`, `verified`, `blocked`, `review`).
  - `AgentLabPage`: Scenario switcher showing 5 simulated check layers and verdict badge.
  - `ContractStudioPage`: In-memory contract list, new draft creation, and dry-run path evaluation.
  - `PolicyEnginePage`: Client-side enable/disable toggle for 4 static policy rules.

---

## 3. Critical Bugs

### C-01 — Naive & Bypassable Path Matching Logic
- **File Path:** `frontend/src/pages/ContractStudioPage.tsx:52-63`
- **Problem:** `evaluatePath` strips `/**` and `*` and calls `path.startsWith(...)`:
  ```ts
  const matchesPrefix = (pattern: string) =>
    path.startsWith(pattern.replace('/**', '').replace('*', ''))
  ```
- **Why It Matters:**
  - Prefix collision: `'src/webhooks/**'` becomes `'src/webhooks'`, allowing **`src/webhooks-evil/backdoor.ts`**.
  - Traversal bypass: **`src/webhooks/../../.github/workflows/deploy-prod.yml`** starts with `'src/webhooks'` and is evaluated as `ALLOW` (and `forbiddenPaths` is only checked with the same broken prefix match).
  - Glob breakage: `'*.env'` becomes `'.env'`, so **`secrets/prod.env`** or **`src/.env`** never matches `forbiddenPaths`.
  - No normalization for leading `./`, duplicate slashes `//`, Windows backslashes `\`, or case sensitivity.
- **Recommended Fix:** Move real policy evaluation to the backend using a canonicalized POSIX path normalizer (rejecting `..` traversal) and a proper glob matcher (e.g., `picomatch` or `minimatch`).
- **Priority:** P0 (Critical — core security premise is broken even in simulation).

### C-02 — Defeated Dynamic Import & 2.02 MB Main Entry Bundle
- **File Paths:** `frontend/src/App.tsx:2-9`, `frontend/src/pages/LandingPage.tsx:10`, `frontend/src/pages/DesignSystemPage.tsx:12`
- **Problem:** `LandingPage.tsx` uses `React.lazy(() => import('@/components/three/OqoBeadCapsuleScene'))`, **but `DesignSystemPage.tsx` statically imports `OqoBeadCapsuleScene`**, and `App.tsx` statically imports all pages. Vite reports `[INEFFECTIVE_DYNAMIC_IMPORT]`, producing a single `2,019.74 kB` (`590.73 kB` gzip) entry chunk.
- **Why It Matters:** Every visitor downloads Three.js, React Three Fiber, Drei, Recharts, GSAP, and Framer Motion before the first paint—even on lightweight console routes or before the lazy boundary triggers.
- **Recommended Fix:** Lazy-load route pages (`DesignSystemPage`, `OverviewPage`, `AgentLabPage`, `ContractStudioPage`, `PolicyEnginePage`) and lazy-load `OqoBeadCapsuleScene` inside `DesignSystemPage.tsx` as well; configure `build.rolldownOptions.output.codeSplitting` (manual vendor chunks for `three`, `recharts`, `motion`).
- **Priority:** P0 (Critical — biggest measurable bundle defect).

### C-03 — Missing Application-Level Error Boundaries
- **File Paths:** `frontend/src/App.tsx`, `frontend/src/main.tsx`, `frontend/src/pages/*.tsx`
- **Problem:** Only `OqoBeadCapsuleScene.tsx` wraps its `<Canvas>` in a `CanvasErrorBoundary`. There is no React ErrorBoundary around the router, `OverviewPage` (Recharts), or console routes.
- **Why It Matters:** Any runtime exception in a chart, route, or future API payload crashes the entire SPA into a blank screen with no recovery UI.
- **Recommended Fix:** Add a global `AppErrorBoundary` in `App.tsx` and route-level error boundaries around `/app` modules.
- **Priority:** P1 (High).

### C-04 — Unverified / Failing Mobile Menu Interaction Reported in Live QA
- **File Path:** `frontend/src/pages/LandingPage.tsx:249-316`
- **Problem:** Live browser QA (`ea3309f6`, step 32) reported that clicking the top-right `Open menu` button did not visibly display the fullscreen menu overlay in the captured screenshot. Code review shows `setMenuOpen(true)` toggles an `<AnimatePresence>` overlay at `z-[100]` with `initial={{ opacity: 0 }} animate={{ opacity: 1 }}`.
- **Why It Matters:** If the overlay is delayed or failing to paint under reduced-motion/GPU contention or event interception, mobile and keyboard users cannot navigate the landing page.
- **Recommended Fix:** Reproduce manually and with an automated Playwright test; also ensure `AnimatePresence` drawer uses `role="dialog"`, `aria-modal="true"`, `Escape` close handler, focus trapping, and body scroll lock.
- **Priority:** P1 (High).

---

## 4. Medium-Priority Bugs

### M-01 — Visual Theme Split Between Shell/Landing and Console Pages
- **File Paths:** `OverviewPage.tsx`, `AgentLabPage.tsx`, `ContractStudioPage.tsx`, `PolicyEnginePage.tsx`, `ModulePlaceholder.tsx`
- **Problem:** `LandingPage`, `DesignSystemPage`, `AppLayout`, `Navbar`, `Footer`, `Button`, `Badge`, and `Card` use the OQO deep petrol (`#00171a`/`#002125`) + aqua (`#2f94a0`/`#68cad4`) design system, while the 5 console pages still hardcode the legacy dark-navy/blue/violet palette (`bg-[#050b18]`, `bg-[#030712]`, `border-slate-800`, `text-blue-400`, `#3B82F6`, `#7C3AED`).
- **Why It Matters:** Inconsistent product polish and broken visual continuity between sidebar/header chrome and page content.
- **Recommended Fix:** Migrate the 5 console pages to semantic theme tokens (`bg-petrol-900`, `border-white/10`, `text-aqua-300`, shared `Card` primitive).
- **Priority:** P2.

### M-02 — `AgentLabPage` "Re-run Simulation" Button Is a No-Op
- **File Path:** `frontend/src/pages/AgentLabPage.tsx:71, 114-117`
- **Problem:** `ran` is initialized to `true`, and clicking **Re-run Simulation** calls `setRan(true)`.
- **Why It Matters:** Clicking the primary action button produces zero visible state change, misleading users during demos.
- **Recommended Fix:** Reset and replay step-by-step check evaluation (or execute a real backend simulation request once Phase 2+ lands) with an explicit `isRunning` loading state.
- **Priority:** P2.

### M-03 — `OverviewPage` Unsafe Index Lookup, Missing Empty State & Unused Series Data
- **File Path:** `frontend/src/pages/OverviewPage.tsx:22, 46-47, 154-179` and `frontend/src/data/demoData.ts:13-29, 89-114`
- **Problem:**
  1. `const Icon = KPI_ICONS[idx]` crashes if `OVERVIEW_KPIS` has more than 4 entries.
  2. `filteredActions` has no empty-state row when zero items match.
  3. `VERIFICATION_SERIES` includes a `blocked` metric that is never plotted; `OVERVIEW_KPIS[i].tone` is never consumed.
- **Why It Matters:** Fragile rendering contract and incomplete dashboard telemetry representation.
- **Recommended Fix:** Map icons explicitly by KPI key, add an empty-state table row, and plot `blocked` alongside `verified` and `drift`.
- **Priority:** P2.

### M-04 — `OqoBeadCapsuleScene` Bottom Capsule Rim Protrusion & Deprecation Warning
- **File Path:** `frontend/src/components/three/OqoBeadCapsuleScene.tsx:10-12, 185-232, 290-335`
- **Problem:**
  1. Live visual QA confirmed several beads protrude a few pixels below the bottom edge of `.oqo-pill-frame` around 35%–55% width (vertical camera perspective projects `z > 0` spheres outward past the 2D CSS border).
  2. Console logs `THREE.Clock: This module has been deprecated. Please use THREE.Timer instead.` (from R3F v9 + `three@0.187.0`).
  3. No `webglcontextlost` / `webglcontextrestored` event listeners on the WebGL canvas.
  4. `liveColors` uses `// eslint-disable-next-line react-hooks/exhaustive-deps` with empty dependency array `[]`.
- **Why It Matters:** Visual polish defect against the glass pill frame, risk of unrecovered blank canvas on GPU context loss, and noisy console deprecation warnings.
- **Recommended Fix:** Account for perspective foreshortening (`z` offset) when clamping `cyBase` (or reduce `zSpread` and tighten `CAPSULE_HALF_H`), add `webglcontextlost`/`restored` handling with fallback image swap, and track R3F/Three updates for `THREE.Timer`.
- **Priority:** P2.

### M-05 — No Persistence or Editing in `ContractStudioPage` & `PolicyEnginePage`
- **File Paths:** `frontend/src/pages/ContractStudioPage.tsx:66-86`, `frontend/src/pages/PolicyEnginePage.tsx:48-55`
- **Problem:** Draft contracts and policy rule toggles live solely in component `useState`. Creating a draft adds hardcoded dummy text (`acme/new-service`) with no edit form. All changes vanish on reload.
- **Why It Matters:** Interactive workflows cannot survive navigation or page refresh.
- **Recommended Fix:** Back with REST/tRPC API + Neon Postgres (temporary interim: `localStorage` only if explicitly desired for offline demo mode).
- **Priority:** P2.

---

## 5. Minor Issues & Accessibility Findings

| ID | File Path | Issue | Recommended Fix | Priority |
| --- | --- | --- | --- | --- |
| m-01 | `frontend/index.html` | No `<link rel="icon">` despite `public/favicon.svg` existing. | Wire AegisCI SVG favicon in `index.html`. | P3 |
| m-02 | `frontend/src/pages/ContractStudioPage.tsx:184-190` | Dry-run `<input>` has no `<label>` or `aria-label`, no `<form>` Enter submission, no inline empty-input message. | Wrap in `<form>`, add `<label htmlFor>`, validate empty input. | P3 |
| m-03 | `frontend/src/pages/ContractStudioPage.tsx:157-169` | `allowedPaths.map((p) => <li key={p}>)` risks duplicate React keys if paths repeat. | Deduplicate paths or use stable compound keys. | P3 |
| m-04 | `frontend/src/pages/PolicyEnginePage.tsx:99-109` | Toggle button lacks `aria-pressed={rule.enabled}` and contextual `aria-label`. | Add `aria-pressed` and rule-specific `aria-label`. | P3 |
| m-05 | `frontend/src/pages/OverviewPage.tsx:128-138` | Status filter buttons lack `aria-pressed`. | Add `aria-pressed={filter === status}`. | P3 |
| m-06 | `frontend/src/pages/LandingPage.tsx:523-544` | Inactive `#simulation` dossier tabs (`02 DENY`, `03 ESCALATE`) at `text-[#050707]/40` have low contrast over the teal radial wash. | Raise inactive ink opacity to `/65`. | P3 |
| m-07 | `frontend/src/pages/LandingPage.tsx:266-314` | Fullscreen menu drawer lacks `role="dialog"`, `aria-modal="true"`, `Escape` handler, focus trap, and scroll lock. | Add accessible dialog behavior and keyboard handling. | P3 |
| m-08 | `frontend/src/pages/LandingPage.tsx` | Console warns `You have Reduced Motion enabled on your device` from Framer Motion. | Wrap root in `<MotionConfig reducedMotion="user">` cleanly. | P3 |
| m-09 | `frontend/src/components/three/SecurityGatewayScene.tsx:93-94` | Dead/unreferenced file allocates `new THREE.Color(...)` inside `useFrame` every frame and mutates camera directly. | Archive/remove after approval (do not keep dead unmaintained WebGL code in `src/`). | P3 |
| m-10 | `frontend/src/index.css:53-59` | `@font-face` `"Gilroy Heavy"` declared as a separate font family and never referenced. | Fold into `"Gilroy"` or drop unused declaration/file. | P3 |
| m-11 | `frontend/src/App.css`, `frontend/src/assets/*`, `frontend/public/icons.svg`, `frontend/src/lib/motion.ts` (`animateReveal`) | Unused Vite boilerplate files and unreferenced helper function. | Remove unused boilerplate after approval. | P3 |
| m-12 | `frontend/src/data/demoData.ts:5, 29-87` | `timestamp` strings (`'2m ago'`, `'9m ago'`) are hardcoded static text; unused `timestamp` column isn't even rendered in `OverviewPage`. | Render ISO timestamps via `Intl.RelativeTimeFormat` once backed by real data. | P3 |

---

## 6. Performance Bottlenecks

### P-01 — Single 2.02 MB JS Entry Chunk (No Route Splitting)
- **Measured Evidence:** `dist/assets/index-CDPZNwdB.js` = **2,019.74 kB** (`590.73 kB` gzipped).
- **Root Cause:** Static page imports in `App.tsx` + static import of `OqoBeadCapsuleScene.tsx` in `DesignSystemPage.tsx`.
- **Impact:** Slow initial parse/execute on mobile and mid-tier laptops.
- **Fix:** Route-level `React.lazy()` + manual Rollup/Rolldown vendor chunks (`three`, `recharts`, `framer-motion`/`gsap`).

### P-02 — Always-Running 2,150-Sphere `MeshPhysicalMaterial` Loop (~722k Triangles/Frame)
- **File Path:** `frontend/src/components/three/OqoBeadCapsuleScene.tsx:8, 173-259, 263-271`
- **Measured Evidence:**
  - `BEAD_COUNT = 2150` × `sphereGeometry(1, 14, 12)` (`~336` tris/instance) ≈ **722,400 triangles per frame**.
  - `meshPhysicalMaterial` with `clearcoat={1.0}` + `<Environment>` triggers expensive PBR fragment shading per pixel.
  - `useFrame` unconditionally recomputes all **2,150 matrices** and sets `mesh.instanceMatrix.needsUpdate = true` **every single frame**, even when `reducedMotion === true` and `introRef.current >= 1` or when scrolled far below the hero!
- **Impact:** High GPU/CPU usage, battery drain, and browser automation/screenshot timeouts (observed during live QA when Chromium stalled under WebGL load).
- **Fix:**
  1. Pause `useFrame` / set `frameloop="demand"` (or unmount/suspend via `IntersectionObserver`) when the hero is scrolled out of view.
  2. Skip per-frame matrix uploads when `reducedMotion` is active and no color/morph transition is running.
  3. Adapt `BEAD_COUNT` by viewport/device capability (e.g., `900` mobile, `1,400` standard desktop, `2,000` high-tier) and test `sphereGeometry(1, 12, 10)` (reduces triangle count by ~29% with indistinguishable silhouette at small bead radius).

### P-03 — Uncompressed Multi-Megabyte PNG Assets (5.09 MB)
- **File Paths:**
  - `frontend/public/assets/oqo-sphere.png` — **2,126,430 B (2.03 MB)**, 1600×1000 PNG
  - `frontend/public/assets/oqo-swarm-detail.png` — **3,208,660 B (3.06 MB)**, 1600×1000 PNG
- **Impact:** 66% of total `dist/` size (7.69 MB) comes from just two PNG images loaded eagerly without `loading="lazy"`, `decoding="async"`, or WebP/AVIF variants.
- **Fix:** Convert to high-quality WebP/AVIF (typically 75%–88% smaller with alpha preserved), add `loading="lazy"` and `decoding="async"` on below-the-fold `<img>` tags, and keep originals safely archived in `oqo-assets/`.

### P-04 — Multiple Overlapping Animation Runtimes
- **File Path:** `frontend/package.json`
- **Problem:** Both **Framer Motion** (`framer-motion@^15.0.3`) and **GSAP + ScrollTrigger** (`gsap@^3.15.1`) ship simultaneously, plus custom CSS transitions.
- **Impact:** Extra bundle bytes and competing scroll/compositor work.
- **Fix:** Standardize scroll/parallax on one engine (either Framer Motion `useScroll`/`useTransform` or GSAP `ScrollTrigger` kept strictly scoped to `LandingPage` via lazy chunking).

---

## 7. Security Weaknesses

1. **Client-Side-Only Security Decisions:** Every `ALLOW` / `DENY` / `ESCALATE` verdict in `ContractStudioPage`, `AgentLabPage`, `PolicyEnginePage`, `OverviewPage`, and `LandingPage` runs in browser memory and can be trivially bypassed or spoofed in DevTools.
2. **Broken Glob / Traversal Path Evaluator (`ContractStudioPage.tsx:52-63`):** See C-01. Fails open/wrong on prefix collisions, `../` traversal, `./` prefixes, backslashes, and wildcard extensions (`*.env`).
3. **No Authentication, Authorization, or Session Management:** Any visitor can access `/app/*`, toggle policy rules, and create contracts without identity verification.
4. **No Tenant / Workspace Isolation:** Single hardcoded `acme/*` dataset shared globally in client code.
5. **No Cryptographic Provenance or Contract Signing:** "Signed intent contract" and `sha256:9f4e...2a1c` strings are static display labels only—no HMAC, Ed25519, or Sigstore verification exists.
6. **No Input Validation / Sanitization Layer:** No schema validation library (e.g., `zod`) guards user inputs or future API payloads.
7. **No Audit Integrity / Tamper-Evidence:** No append-only audit log, hash chaining, or exportable signed receipts exist.
8. **No Rate Limiting, CSRF/CORS, or Security Headers Config:** No server/edge configuration exists.

---

## 8. Missing Backend & Platform Capabilities

- **Backend API Service:** None (`E:\AgeisCI\backend` does not exist).
- **Database / Neon Postgres Integration:** No Drizzle/Prisma schema, migrations, connection pooling, or `.env` configuration.
- **Authentication & RBAC:** No OAuth/GitHub SSO/session provider, no roles (`owner`, `admin`, `reviewer`, `viewer`).
- **Deterministic Server-Side Policy Engine:** Needs canonical path normalization, real glob matching, SQL/DDL AST inspection, secret/privilege escalation scanners, and drift scoring.
- **GitHub App & Webhook Integration:** No webhook signature verification (`X-Hub-Signature-256`), PR comment tainting, check-run posting, or branch protection enforcement.
- **Audit Explorer, Provenance Tracker, Drift Timeline, Security Digital Twin, Settings:** All 6 routes currently render `<ModulePlaceholder />`.
- **Observability & Error Handling:** No structured logging, API error client, loading skeletons, or retry/backoff behavior.
- **Automated Testing:** Zero unit, integration, or E2E test suites configured.

---

## 9. Project Hygiene & Asset Inventory

| Location | Measured Size | Status & Notes |
| --- | --- | --- |
| `E:\AgeisCI\frontend\node_modules` | **376.08 MB** | Standard dev dependencies; ensure ignored in root `.gitignore`. |
| `E:\AgeisCI\frontend\dist` | **7.69 MB** | Build output (5.09 MB PNGs + 2.02 MB JS + 0.64 MB fonts). Should be ignored in Git. |
| `E:\AgeisCI\oqo-assets` | **21.07 MB** | Source design archive: `laptop.mp4` (9.9 MB), `oqo.fig` (5.8 MB), `blender/17.blend` + `17.blend1` backup (3.5 MB), full Gilroy font pack (18 files incl. unused italics). **Preserve source assets**; exclude heavy binaries from Git or track via Git LFS. |
| `E:\AgeisCI\frontend\src\assets` | ~26 KB | Unused Vite starter assets (`hero.png`, `react.svg`, `vite.svg`). Safe to remove after approval. |
| `E:\AgeisCI\frontend\public\icons.svg` | 5.0 KB | Unused Vite starter SVG. Safe to remove after approval. |
| `E:\AgeisCI\frontend\src\App.css` | 2.9 KB | Unused Vite starter CSS. Safe to remove after approval. |
| `E:\AgeisCI\frontend\src\components\three\SecurityGatewayScene.tsx` | 7.1 KB | Superseded by `OqoBeadCapsuleScene.tsx`; 0 imports. |
| `E:\AgeisCI\.gitignore` / `.git` | Missing | Initialize Git and add a root `.gitignore` before backend work begins. |
| `.env` / `.env.example` | Missing | Needed once backend/Neon Postgres env vars are introduced. |

---

## 10. Dependency Recommendations

**Installed (`frontend/package.json`) — Keep:**
- `react`, `react-dom`, `react-router-dom`, `tailwindcss`, `@tailwindcss/vite`, `clsx`, `tailwind-merge`, `lucide-react`, `recharts`, `three`, `@react-three/fiber`, `@react-three/drei`, `framer-motion` (or `gsap`).

**Review / Consolidate:**
- `gsap` vs `framer-motion`: Keep both only if `ScrollTrigger` scrubbing is strictly needed on `LandingPage`; otherwise consolidate onto Framer Motion to reduce JS weight.
- `three` (`0.187.0`) vs `@react-three/fiber` (`9.8.2`): Monitor compatibility for the `THREE.Clock` deprecation warning.

**Recommended Additions (Phase 1–2):**
- **Validation & Testing:** `zod` (runtime schema validation), `vitest` + `@testing-library/react` (unit/policy tests), `@playwright/test` (visual + interaction E2E smoke tests).
- **Backend Path/Policy Matching (in backend package, not frontend):** `picomatch` or `minimatch` + POSIX canonicalization.
- **Database (when adding backend):** `@neondatabase/serverless`, `drizzle-orm`, `drizzle-kit`.
- **Linting:** Enable `typeAware: true` in `.oxlintrc.json` once `tsrs` is available as noted in `README.md`.

---

## 11. Prioritized Remediation Plan

| Phase | Priority | Tasks | Target Outcome |
| --- | --- | --- | --- |
| **1. Repo Hygiene & Code Splitting** | P0 | Initialize Git + root `.gitignore`; lazy-load all routes + `OqoBeadCapsuleScene` in `DesignSystemPage`; configure Vite vendor chunks; add `AppErrorBoundary`; remove dead Vite boilerplate (`App.css`, `src/assets/*`, `icons.svg`, legacy `SecurityGatewayScene.tsx`) after approval. | Entry chunk drops well below 500 kB; zero ineffective dynamic imports; clean repo baseline. |
| **2. Asset & WebGL Performance** | P1 | Convert `oqo-sphere.png` & `oqo-swarm-detail.png` to WebP/AVIF + add `loading="lazy" decoding="async"`; pause/suspend `OqoBeadCapsuleScene` when off-screen (`IntersectionObserver`); adapt `BEAD_COUNT` by device; fix bottom pill rim protrusion; add `webglcontextlost` fallback. | Major reduction in page payload (~4 MB saved) and GPU/battery load; crisp capsule containment. |
| **3. UI Cohesion, Bugs & Accessibility** | P2 | Align `OverviewPage`, `AgentLabPage`, `ContractStudioPage`, `PolicyEnginePage`, `ModulePlaceholder` to OQO petrol/aqua tokens; fix `AgentLabPage` no-op button, `OverviewPage` empty state/index safety/unused `blocked` series; fix drawer dialog a11y (`Escape`, focus trap, verify open bug); add favicon & form labels; fix `#simulation` inactive contrast. | Consistent, accessible, bug-free frontend across all routes. |
| **4. Backend, Auth & Real Security Engine** | P1–P2 | Stand up backend service + Neon Postgres schema (users, workspaces, contracts, policies, actions, audit receipts); implement real auth/RBAC; replace prefix matcher with canonicalized glob + AST policy engine; add GitHub App webhook verification & signed receipts; add `zod` validation. | Real end-to-end runtime security gateway replacing simulated frontend state. |
| **5. Remaining Console Modules & Testing** | P2–P3 | Build out `provenance`, `drift`, `digital-twin`, `audit`, `github`, and `settings` modules against real APIs; add Vitest unit tests (especially path/policy bypass suite) + Playwright smoke tests covering menu drawer, verdicts, and mobile layouts. | Complete, regression-protected AegisCI platform. |

---

*End of Phase 0 Forensic Codebase Audit. Waiting for approval before making any code changes.*
