# Authentication Security

Status: IMPLEMENTED + TESTED (2026-12-23). Migration keeps API clients working.

## Transport

- **Primary (browser):** httpOnly `patchpilot_session` cookie, `SameSite=Strict`,
  `Secure` whenever the request is HTTPS (or `PATCHPILOT_SECURE_COOKIES=true`),
  `Path=/`, bounded by the session TTL. JavaScript cannot read the session.
- **CSRF:** double-submit `patchpilot_csrf` cookie (readable by design) plus an
  `X-CSRF-Token` header required for cookie-authenticated
  POST/PUT/PATCH/DELETE. Comparison is constant-time. Exempt: login,
  register, GitHub OAuth callback (pre-session) and the GitHub webhook
  (HMAC-signed).
- **API clients:** `Authorization: Bearer <token>` remains supported and is
  exempt from CSRF (not cookie-authenticated). Tokens are still returned in
  the login/register JSON for non-browser clients.

## Session lifecycle

- Sessions are stored hashed (SHA-256), expire by TTL (default 7 days,
  configurable 1–720 h), and are revoked on logout / logout-all.
- Logout clears both cookies and revokes the presented token server-side.
- Expired/revoked cookies fail closed with 401 everywhere.

## Migration path

- The SPA no longer reads or writes `localStorage`; it deletes any legacy
  `patchpilot_token` entry on load and signs in again to obtain a cookie.
- Existing bearer tokens remain valid until expiry for API clients, and
  `logout-all` revokes them. Nothing is silently broken for API users.
- If a legacy token is still stored in a browser, it is discarded (not sent),
  which is a safe downgrade: the user re-authenticates.

## Deployment notes

- Same-origin deployment is the supported SPA mode (`SameSite=Strict`).
  Cross-origin SPA deployments would need `SameSite=None; Secure` plus a
  CSRF redesign; not supported without that work (documented).
- Behind a TLS proxy, ensure `X-Forwarded-Proto: https` is set by the proxy so
  cookies are marked Secure (trust only your own proxy).
- CORS remains opt-in via `PATCHPILOT_CORS_ORIGINS`.

## Residual risks

- CSRF double-submit is robust only if no XSS exists; strict CSP
  (`script-src 'self'`) remains the primary XSS defense.
- Cookie fixation is not possible (server generates the token after auth).
- Rate-limited login/registration remain the brute-force controls.

## Tests

`tests/test_auth_transport.py`: HttpOnly/sameSite attributes, non-HttpOnly
CSRF cookie, CSRF enforcement (missing/mismatched/matching), Bearer exemption,
logout clearing + server-side revocation, expired session 401, Secure flag
behind HTTPS proxy, tenant isolation with cookie auth.
