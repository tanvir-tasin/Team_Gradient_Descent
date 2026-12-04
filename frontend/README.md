# Operator UI

React, Vite and TypeScript, styled with Tailwind CSS and shadcn/ui components. Data comes from the backend API through TanStack Query; the map is Leaflet on an OpenStreetMap basemap; charts are Recharts.

```bash
npm install
npm run dev      # http://127.0.0.1:5173, proxies /api to the backend on :8000
npm run build    # type-checks and builds to dist/
```

In the Compose stack the built files are served by nginx on `http://127.0.0.1:8080`, which also proxies `/api` to the backend so the browser sees one origin.

| Route | Page pattern | Purpose |
|---|---|---|
| `/login` | Form | Sign in |
| `/` | Split pane, with List and Map views | Ranked queue and the decision card |
| `/dma/:id` | Detail | One DMA's card; where a tap lands on a phone |
| `/cases`, `/cases/:id` | List, Detail | Cases, actions and the audit trail |
| `/data` | List | Rejected rows and reports with unresolved locations |
| `/demo` | Settings | Admin only: scenario replay, fault switches, reset |

Response types in `src/api/types.ts` are kept by hand, because the backend returns these payloads as plain dictionaries and its OpenAPI document does not describe their fields.
