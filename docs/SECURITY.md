# Security

## Measures in place

| Area | Measure |
|---|---|
| Authentication | OAuth2 password flow; JWT (HS256) access tokens; Argon2 password hashes |
| Authorisation | Every route under `/api/v1` except sign-in needs a token. Roles: coordinator, crew lead, analyst, admin. The role is read from the database on each request. |
| Sign-in | Rate limited (10 per minute per address). A wrong password and an unknown user get the same answer, and both run a password hash so the timing is similar. |
| Secrets | Generated into `.env` on first run; `.env` is git-ignored; nothing secret is in the code or the image |
| Input | Organizer JSON schemas with format checking; unknown fields refused on request bodies; upload size and row limits; request bodies over 6 MB refused before being read |
| Database access | ORM and bound parameters only. The one statement that sets a password is built with the driver's quoting. |
| Network | Database and intelligence service are not published. API, Prometheus and Grafana bind to loopback. |
| Containers | Non-root user, read-only root filesystem, all capabilities dropped, `no-new-privileges`, health checks, pinned image tags |
| Browser | The UI is served from the same origin as the API, with a Content-Security-Policy that allows scripts only from that origin and images only from it and OpenStreetMap's tile server. The token is kept in session storage and cleared on sign-out or when the tab closes. |
| Response headers | `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Cache-Control: no-store` |
| Privacy | See [RESPONSIBLE_DESIGN.md](RESPONSIBLE_DESIGN.md): report text never logged, rejected rows redacted, phone and e-mail masking |
| Audit | Case events are append-only and hash-chained; a verify endpoint detects edits |
| Demo controls | Replay, reset and fault switches need the admin role and `DEMO_MODE=true` |
| Reporting access | Grafana's database user can read only the `reporting` views |
| Exports | CSV cells that could run as spreadsheet formulas are neutralised |
| Supply chain | Exact version pins; dependency audit and static check in CI; Dependabot configured |

## Scan results (2026-12-04)

| Scan | Scope | Result |
|---|---|---|
| pip-audit | Runtime Python dependencies | No known vulnerabilities |
| Trivy | Python packages in the built image | 0 high or critical |
| Trivy | Debian packages in the built image | 54 high or critical in base-image system libraries, mostly util-linux; 1 had a fix (`libzstd1`), now applied by upgrading packages at build. The rest have no fix published. |
| gitleaks | Whole git history | No secrets found |
| bandit | Application code | Nothing at medium severity or above. Low-severity notes: a false positive on the word "bearer", and `assert` used for type narrowing. |

The base-image findings are in libraries the application does not call directly. A slimmer or distroless base would remove most of them and is the next step for a real deployment.

## Known gaps

- **No TLS.** The stack is meant for a single machine and binds to loopback. Any real deployment needs TLS in front.
- **Token-only authorisation during a database outage.** With the database down, the api accepts a signed, unexpired token on its own claims so the read-only queue stays usable. A role revoked during an outage does not take effect until the database returns. Tokens last 8 hours in the Compose setup (60 minutes by default) to cover a demo session; a real deployment should shorten that.
- **The intelligence service has no authentication.** It is reachable only on the private Compose network and holds no data. It should require a service credential if it ever leaves that network.
- **`/metrics` and health endpoints are open.** They are bound to loopback here and should sit behind the same access control as the API anywhere else.
- **Rate limiting is in memory.** It is per process and resets on restart.
- **No account management.** The four demo users are seeded from the environment. There is no password change, lockout or multi-factor sign-in.
- **The token is readable by scripts on the page.** Session storage was chosen over a cookie for simplicity; the Content-Security-Policy is what limits the risk. A real deployment should move to an http-only cookie.
- **Map tiles come from OpenStreetMap's public servers.** The browser contacts them directly, which needs internet and reveals the viewer's address to that service.
- **Interactive API docs load assets from a public CDN.** Acceptable for a demo, not for an isolated network.
