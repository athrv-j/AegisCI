# AegisCI — Phase 2: Performance Engineering Report

**Date:** 2026-12-21  
**Scope:** Targeted runtime, WebGL, animation, font, and Vite/Rolldown bundle optimizations while preserving the existing OQO visual identity, deep petrol/teal/cyan palette, Gilroy typography, and 3D particle capsule appearance.

> **Honesty Note on Measurements:** All bundle sizes, chunk counts, triangle estimates, lint/build timings, and asset sizes below are **directly measured**. Live FPS, GPU utilization, and heap memory profiles under CPU-throttled hardware were **not** synthetically invented—no headless profiler/Playwright benchmark harness exists in the repository yet.

---

## 1. Identified Bottlenecks

1. **Always-Running High-Cost WebGL Loop (`OqoBeadCapsuleScene.tsx`):**
   - Original `BEAD_COUNT = 2150` × `sphereGeometry(1, 14, 12)` (`~336` triangles/instance ≈ **722,400 triangles/frame**) with `meshPhysicalMaterial` (`clearcoat: 1.0`).
   - Kept rendering at full frame rate even when the Hero was scrolled out of view or the browser tab was hidden.
   - Re-ran per-instance color comparison and lerp checks on every animation frame even after colors had converged.
   - Computed pointer repulsion math every frame even when the cursor sat outside the capsule envelope.
   - Did not adapt bead density or geometry segments for lower-core/lower-memory/mobile devices.
   - Registered `webglcontextlost`/`webglcontextrestored` listeners without removing them on unmount.
2. **Bundling & Vendor Cache Inefficiency (`vite.config.ts`):**
   - Prior to Phase 1/2, the entire SPA shipped in one `2,019.74 kB` (`590.73 kB` gzip) entry chunk.
   - Even after Phase 1 route lazy loading, app code and large vendor libraries (`three`, `recharts`, `framer-motion`/`gsap`) remained coupled inside route chunks.
3. **Font Loading & Dead CSS (`index.html`, `index.css`):**
   - Hero display font (`Gilroy-Extrabold.ttf`) and body font (`Gilroy-Regular.ttf`) were discovered late via CSS parsing rather than preloaded.
   - Unused `@font-face` `"Gilroy Heavy"` declaration remained in `index.css`.
4. **Uncompressed Raster Assets (`public/assets/`):**
   - `oqo-sphere.png` (`2.03 MB`) and `oqo-swarm-detail.png` (`3.06 MB`) account for **5.09 MB / 7.70 MB (66.1%)** of total `dist/`.

---

## 2. Changes Implemented

### A. Three.js / WebGL Optimization
**File:** `frontend/src/components/three/OqoBeadCapsuleScene.tsx`
- **Adaptive Device Tiering (`getQualityTier`):** Adjusts particle count, geometry tessellation, and max DPR using viewport width, `navigator.hardwareConcurrency`, and `navigator.deviceMemory`:
  - Mobile / low-power (`width < 768` OR `cores <= 4` OR `memory <= 4`): **950 beads**, `10×8` sphere segments (~160 tris/bead → **~152,000 tris**), `maxDpr: 1.25`.
  - Standard desktop: **1,550 beads**, `12×10` segments (~240 tris/bead → **~372,000 tris**), `maxDpr: 1.5`.
  - High-tier desktop (`width >= 1280` AND `cores >= 8` AND `memory >= 8`): **1,900 beads**, `14×12` segments (~336 tris/bead → **~638,400 tris**), `maxDpr: 1.5`.
- **Off-Screen & Hidden-Tab Pausing:** Added `IntersectionObserver` (`threshold: 0.05`) and `visibilitychange` listener switching `<Canvas frameloop={shouldAnimate ? 'always' : 'demand'}>`, eliminating wasted GPU/CPU frames when scrolled past the hero or in a background tab.
- **Color Convergence Short-Circuit (`colorsSettledRef`):** Stops scanning/lerping all `beadCount` instance colors once converged to `targetColors` (re-arms only when `verdict`, `activeFilter`, or `beadCount` changes).
- **Pointer Envelope Short-Circuit:** Skips cursor repulsion math whenever the pointer sits outside the capsule bounding box (`[CAPSULE_LEFT - 1.2, CAPSULE_RIGHT + 1.2] × [±(CAPSULE_HALF_H + 1.2)]`).
- **Precomputed Per-Bead Constants:** Moved `pad`, `innerHalfH`, `leftBound`, and `rightBound` into the `seeds` memo instead of recomputing per frame; reused a single `THREE.Object3D` (`dummy`) with zero object allocations inside `useFrame`.
- **Reduced-Motion Settlement:** Calls `invalidate()` on replay/verdict change and stops updating `instanceMatrix.needsUpdate` once settled under `prefers-reduced-motion`.
- **Listener Cleanup:** Stored WebGL context listener cleanup in `canvasCleanupRef` and invoked it on unmount/re-create.

### B. Vendor Code Splitting
**File:** `frontend/vite.config.ts`
- Added Rolldown `build.rolldownOptions.output.codeSplitting.groups` separating long-cached vendor chunks:
  - `three-vendor` (`three`, `@react-three/*`)
  - `charts-vendor` (`recharts`, `d3-*`)
  - `motion-vendor` (`framer-motion`, `gsap`)

### C. Font Preloading & Dead CSS Cleanup
**Files:** `frontend/index.html`, `frontend/src/index.css`
- Preloaded `/fonts/Gilroy-Extrabold.ttf` and `/fonts/Gilroy-Regular.ttf` (`crossorigin`).
- Removed unused `@font-face { font-family: "Gilroy Heavy" }`.

---

## 3. Before / After Measurements

### Bundle & Chunk Sizes (Measured via `vite build`)

| Artifact | Phase 0 Baseline | Phase 1 (Lazy Routes) | Phase 2 (Vendor Split) | Notes |
| --- | ---: | ---: | ---: | --- |
| Main Entry (`index-*.js`) | `2,019.74 kB` (`590.73 kB` gz) | `269.70 kB` (`86.31 kB` gz) | **`253.11 kB` (`81.13 kB` gz)** | **−87.5%** vs Phase 0 |
| `LandingPage-*.js` | *(inlined)* | `150.45 kB` (`55.27 kB` gz) | **`32.07 kB` (`8.95 kB` gz)** | App code decoupled from motion vendor |
| `OverviewPage-*.js` | *(inlined)* | `417.11 kB` (`117.38 kB` gz) | **`7.78 kB` (`2.53 kB` gz)** | App code decoupled from charts vendor |
| `OqoBeadCapsuleScene-*.js` | *(inlined)* | `976.26 kB` (`262.95 kB` gz) | **`7.18 kB` (`3.45 kB` gz)** | Scene code decoupled from Three vendor |
| `motion-vendor-*.js` | *(inlined)* | *(inlined)* | `263.62 kB` (`96.43 kB` gz) | Cached separately across deploys |
| `charts-vendor-*.js` | *(inlined)* | *(inlined)* | `413.34 kB` (`116.42 kB` gz) | Only loaded on `/app` Overview |
| `three-vendor-*.js` | *(inlined)* | *(inlined)* | `983.85 kB` (`265.27 kB` gz) | Only loaded on `/` & `/design-system` |
| `index-*.css` | `56.37 kB` | `55.46 kB` | **`55.32 kB` (`10.34 kB` gz)** | Unused `@font-face` removed |
| Total `dist/` Size | `7.69 MB` | `7.70 MB` | `7.70 MB` | Dominated by 5.09 MB PNGs |

### Estimated WebGL Triangle Workload per Active Frame

| Tier | Bead Count | Segments | Est. Triangles / Frame | Delta vs Phase 0 (`2,150 @ 14×12`) |
| --- | ---: | :---: | ---: | ---: |
| Mobile / Low-Power | `950` | `10×8` | **~152,000** | **−79.0%** |
| Standard Desktop | `1,550` | `12×10` | **~372,000** | **−48.5%** |
| High-Tier Desktop | `1,900` | `14×12` | **~638,400** | **−11.6%** |
| Off-Screen / Hidden Tab | *(paused)* | — | **0 active frames** | **−100% idle GPU** |

### Verification Checks (Phase 2)
- `npm run lint` (`oxlint`): **0 errors, 0 warnings** (27 files, 116 rules, 65 ms)
- `npx tsc --noEmit`: **0 errors**
- `npm run build`: **Succeeded in 2.39 s** (`BUILD_EXIT=0`; only expected Vite >500 kB notice on `three-vendor-*.js`).

---

## 4. Remaining Limitations

1. **Image Assets Not Yet Re-encoded:** `oqo-sphere.png` (`2.03 MB`) and `oqo-swarm-detail.png` (`3.06 MB`) remain uncompressed PNGs because no image encoder (`sharp`, `ffmpeg`, `Pillow`) is installed in the local environment. Converting them to WebP/AVIF is the single largest remaining payload reduction (~3.8–4.4 MB potential savings).
2. **Animation Library Overlap:** Both `framer-motion` and `gsap` remain bundled in `motion-vendor` (`263.62 kB`). Consolidating LandingPage scroll parallax onto Framer Motion would trim `motion-vendor` further if desired.
3. **`three-vendor` Size:** `983.85 kB` (`265.27 kB` gz) is inherent to `three` + `@react-three/fiber` + `@react-three/drei`, though now cleanly isolated and cached separately.
4. **No Automated Browser Profiler / E2E Harness:** Hardware-specific FPS, CPU throttling (4×/6×), and heap snapshots should be recorded once Playwright / Lighthouse CI is added.
5. **Third-Party Warning:** `THREE.Clock` deprecation warning originates inside `@react-three/fiber` v9 paired with `three@0.187.0`.

---

## 5. Recommended Future Improvements

1. Convert `public/assets/oqo-sphere.png` and `oqo-swarm-detail.png` to WebP/AVIF with `<picture>` fallbacks (keeping PNG originals in `oqo-assets/`).
2. Add a Playwright + Lighthouse CI script to continuously record LCP, CLS, TBT, JS parse time, and WebGL frame pacing on desktop and throttled mobile profiles.
3. Evaluate replacing `gsap` + `ScrollTrigger` with Framer Motion `useScroll` / `useTransform` on `LandingPage` to eliminate duplicate animation engines.
4. Optionally replace `meshPhysicalMaterial` (`clearcoat: 1.0`) with a tuned `meshStandardMaterial` + custom Fresnel sheen on the `low` tier for even better mobile battery efficiency.
5. Clean up remaining unused template files (`src/App.css`, `src/assets/*`, `public/icons.svg`, legacy `SecurityGatewayScene.tsx`).

---

*End of Phase 2 Performance Engineering Report. Stopped as requested before backend or redesign work.*
