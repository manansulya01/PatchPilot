# Security Policy

## Reporting

Report vulnerabilities privately to the repository owner via GitHub private
vulnerability reporting (Security Advisories) on
`manansulya01/PatchPilot`. Do not open public issues with exploit details.
Include reproduction steps, affected version/commit, and impact assessment.

## Supported versions

| Version | Supported |
|---|---|
| 0.5.x (release candidate) | Yes |
| 0.4.x | Security fixes on a best-effort basis |
| < 0.4.0 | No |

## Disclosure

Coordinated disclosure is appreciated: allow a reasonable remediation window
before public disclosure. Confirmed fixes ship on
`product/autonomous-maintenance-engine`; no release is published without
maintainer authorization.

## Hardening baseline (operator checklist)

- Set `PATCHPILOT_TOKEN_ENCRYPTION_KEY` before connecting GitHub accounts.
- Set `PATCHPILOT_ALLOW_REGISTRATION=false` after bootstrap; use
  `PATCHPILOT_BOOTSTRAP_ADMIN_*` for first-admin provisioning.
- Keep `PATCHPILOT_ALLOW_RUNTIME_CONFIG` / live inference off on public
  deployments unless authenticated use is intended.
- Terminate TLS at your proxy (HSTS is emitted on HTTPS).
- Never enable `PATCHPILOT_ALLOW_LOCAL_VERIFICATION` for untrusted repos.
- Rotate GitHub tokens/webhook secrets on personnel changes; revoke unused
  installations.
- Back up the database **and** the encryption key together (either alone is
  insufficient to restore encrypted tokens).

See `docs/SECURITY_VALIDATION.md` for the current test evidence and
`docs/THREAT_MODEL.md` for the model behind these controls.
