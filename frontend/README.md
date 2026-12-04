# Operator UI

React, Vite and TypeScript, styled with Tailwind CSS and shadcn/ui components. Data comes from the backend API through TanStack Query; the map is Leaflet on an OpenStreetMap basemap; charts are Recharts.

## Design and motion

- **Motion rules** (tokens at the top of `src/index.css`): hover in 150 ms, out 120 ms, press 90 ms, one ease-out curve, no bounce. Buttons step up 1 px on hover and press down; clickable surfaces lift 2 px; links draw an underline. Views enter once when they mount; nothing animates because the page scrolled.
- **GSAP** drives the sign-in entrance, the decision card settling in when another DMA is chosen, and the priority score counting to its value. Everything else is CSS.
- **Feedback:** case actions and fault switches update the screen at once and roll back with a message if the server refuses; results are confirmed with a toast (Sonner).
- **Reduced motion:** with `prefers-reduced-motion` every animation rests in its final state.
- **Fonts** (Geist, Noto Sans Bengali) are bundled, so the app makes no font requests to other sites.

```bash
npm install
npm run dev      # http://127.0.0.1:5173, proxies /api to the backend on :8000
npm run build    # type-checks and builds to dist/
```

In the Compose stack the built files are served by nginx on `http://127.0.0.1:8080`, which also proxies `/api` to the backend so the browser sees one origin.

| Route | Page pattern | Purpose |
|---|---|---|
| `/login` | Form | Sign in |
| `/` | Split pane, with List, Map and Matrix views | Ranked queue with search, filters, sort and rank-change markers, beside the decision card |
| `/overview` | Dashboard | System, role and sensor health, queue by confidence, links to Grafana and alerts |
| `/dma/:id` | Detail | One DMA as a full record: score header, next step, night flow, rank and confidence reasons, evidence tabs, case and alert text; step to the next DMA by rank |
| `/cases`, `/cases/:id` | List, Detail | Cases and their actions; a case shows its progress, the DMA as it stands now, and a filterable, hash-verified history |
| `/data` | List | Rejected rows and reports with unresolved locations |
| `/demo` | Settings | Admin only: scenario replay with its result, fault switches, outage commands, invalid ingest, reset |

Response types in `src/api/types.ts` are kept by hand, because the backend returns these payloads as plain dictionaries and its OpenAPI document does not describe their fields.
