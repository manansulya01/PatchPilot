# ADR 0001: Repository access and permissions

- Status: Accepted for the MVP direction
- Date: 2026-12-01

## Context

PatchPilot needs repository metadata and source files to identify maintenance work. It must not require broad account access or execute code simply to understand a repository.

## Decision

1. Start with GitHub as the first hosted integration.
2. Prefer a GitHub App installation over collecting personal access tokens.
3. Request read-only repository metadata and contents permissions for inventory.
4. Request write permissions for contents and pull requests only when the repair workflow is implemented and the user explicitly enables it.
5. Never expose installation tokens to browser code, model prompts, logs, or repository content.
6. Keep repository selection and installation scope visible to the user.
7. Treat all repository files, issue text, workflow files, and package metadata as untrusted input.

## Consequences

- Read-only inventory can ship before automated repairs.
- Write access is not needed for the first repository connection milestone.
- The product can add PR creation later without granting merge permission.
- Token storage, rotation, installation lifecycle, and audit logging must be designed before a public GitHub integration ships.

## Not decided

This ADR does not select an OAuth provider, database, or production secret manager.
