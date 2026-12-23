# PatchPilot Findings Schema (v1.0)

Deterministic, evidence-backed maintenance findings produced by `findings.engine.build_findings`.

## Principles

- **Deterministic facts first**: finding ID, category, severity, confidence, evidence, and status are produced by deterministic rules.
- **AI explanations optional**: AI may add explanation text later, but must not override deterministic evidence or mark findings resolved without evidence.
- **Traceable evidence**: every finding includes at least one evidence item.
- **Unknown is explicit**: unknown/unavailable states are represented explicitly (e.g. `UNKNOWN`, low confidence, incomplete inventory findings).

## Finding fields

| Field | Type | Notes |
|---|---|---|
| `schema_version` | string | `"1.0"` |
| `finding_id` | string | Stable deterministic ID (`fp-<sha256-prefix>`) derived from canonical fact key |
| `category` | enum | See categories below |
| `title` | string | Short human-readable title |
| `description` | string | Factual description |
| `affected_component` | string | Package/component/file |
| `ecosystem` | string|null | `python`, `npm`, etc. |
| `installed_version` | string|null | Current/resolved version if known |
| `target_version` | string|null | Suggested target/fixed version if known |
| `severity` | enum | `CRITICAL`, `HIGH`, `MEDIUM`, `LOW`, `INFO` |
| `confidence` | enum | `HIGH`, `MEDIUM`, `LOW` |
| `evidence` | EvidenceItem[] | Traceable evidence items |
| `source_files` | string[] | Relevant repository files |
| `explanation` | string | Explanation; AI may contribute but cannot override evidence |
| `recommended_action` | string | Safe next action |
| `verification_status` | enum | `NOT_RUN`, `RUNNING`, `PASSED`, `FAILED`, `TIMED_OUT`, `BLOCKED`, `UNKNOWN` |
| `first_detected_at` | ISO8601 | First detection timestamp |
| `last_detected_at` | ISO8601 | Last detection timestamp |
| `status` | enum | `OPEN`, `RESOLVED`, `DISMISSED` |
| `advisory_ids` | string[] | External advisory IDs when applicable |
| `tags` | string[] | Lightweight tags |

## Categories

- `OUTDATED_DEPENDENCY`
- `INVALID_CONSTRAINT`
- `MISSING_LOCKFILE`
- `MALFORMED_LOCKFILE`
- `UNSUPPORTED_RUNTIME`
- `MISSING_CONFIG`
- `MALFORMED_CONFIG`
- `BROKEN_TEST_CONFIG`
- `CI_CONFIG_ISSUE`
- `UNSUPPORTED_MANIFEST`
- `INCOMPLETE_INVENTORY`
- `SECURITY_ADVISORY`
- `MAINTENANCE_RISK`

## Evidence item

- `type`: `manifest`, `lockfile`, `registry`, `advisory`, `scan`, etc.
- `source`: file path/URL/source identifier
- `detail`: factual detail
- `line`: optional 1-based line
- `data`: structured payload

## Stability

`finding_id` is derived from a canonical key of stable fact attributes (category, ecosystem, component, source/advisory identity as applicable). Volatile fields like timestamps and transient latest versions do not change the ID.