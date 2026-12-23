# PatchPilot — Product Vision

## One-line definition

PatchPilot is an autonomous software maintenance platform that continuously finds, explains, repairs, and verifies problems in software repositories—with human approval before changes are merged.

## Product thesis

Software maintenance is still fragmented across dependency alerts, static analysis, issue trackers, CI failures, test suites, code review, and developer work. Existing tools are good at individual steps, but teams still coordinate the investigation and repair loop themselves.

PatchPilot aims to own that loop:

1. Observe a repository and its health signals.
2. Identify a concrete maintenance task.
3. Reproduce or establish evidence for the problem.
4. Propose the smallest reasonable change.
5. Run relevant checks in an isolated environment.
6. Explain the evidence, limitations, and risks.
7. Open a reviewable pull request.
8. Monitor the result for regressions.

The product must distinguish **suggested**, **applied**, **executed**, and **verified**. It must never call a patch verified unless the relevant checks actually ran and their results were captured.

## Initial customer

Start with small software teams and independent developers maintaining Python and JavaScript/TypeScript repositories on GitHub. They have recurring dependency updates, flaky tests, CI failures, and maintenance chores, but cannot justify a dedicated maintenance engineer.

## Initial wedge

Do not begin by promising to fix every bug in every language. Start with a narrow, valuable, measurable workflow:

**Dependency maintenance with regression-aware pull requests.**

- Detect outdated or vulnerable dependencies using repository manifests and lockfiles.
- Determine the smallest compatible update.
- Inspect changelogs and breaking-change notes where available.
- Create a dedicated branch.
- Run the repository's existing test and lint commands in an isolated runner.
- Produce a pull request with the diff, test logs, dependency rationale, and explicit status.
- Never merge automatically in the initial product.

This wedge is easier to validate than open-ended autonomous debugging and creates the execution/evidence foundation needed for later capabilities.

## Product principles

### 1. Evidence before confidence
A model's statement is not execution evidence. Store the exact commands, exit codes, timestamps, environment metadata, and bounded logs for checks that actually ran.

### 2. Safe by default
Untrusted repository code must not run on the web application host. Execution belongs in disposable, resource-limited sandboxes with restricted network access, timeouts, disk limits, and no production secrets.

### 3. Human-controlled changes
The initial product opens branches and pull requests. Repository owners decide whether to merge. Permissions should be least-privilege and revocable.

### 4. Minimal diffs
Prefer the smallest targeted maintenance change. Explain why each changed file is necessary.

### 5. Honest uncertainty
If a test cannot run, a dependency is ambiguous, or the evidence is incomplete, report that plainly. A clean heuristic scan is not proof of correctness or security.

### 6. Bring-your-own execution policy
Teams choose which commands PatchPilot may run. Never infer arbitrary shell commands from model output and execute them without policy checks.

## Product experience

A developer connects a repository and sees a **Repository Health** view:

- Open maintenance findings
- Dependency freshness and vulnerability signals
- Recent CI/test failures
- Suggested maintenance tasks
- PatchPilot activity and approval status

Each task has a **Repair Brief**:

- What was detected
- Why it matters
- Files and dependencies affected
- Proposed patch
- Checks required
- Actual execution evidence
- Risks and unresolved questions
- Pull request link and review status

## Architecture direction

- **Web/API:** Keep the current FastAPI service as the control plane and product UI.
- **Repository connector:** GitHub App or narrowly scoped GitHub Actions integration; begin read-only.
- **Analysis engine:** Deterministic parsers and scanners first; model-assisted diagnosis and patch proposals second.
- **Policy engine:** Allowlisted checks, repository-specific configuration, approval gates, and risk classification.
- **Execution runner:** Separate disposable worker/container; no arbitrary execution on the API host.
- **Evidence store:** Persist task inputs, patch hashes, command metadata, exit codes, bounded logs, and verification status.
- **PR publisher:** Create a branch and pull request only after policy and verification gates pass.

## What PatchPilot is not

- Not merely a chat interface that writes code.
- Not a promise that AI can autonomously repair every software defect.
- Not a security scanner replacement.
- Not a CI replacement.
- Not a system that silently merges model-generated changes.

## Success metrics

Early product metrics should measure useful outcomes rather than AI activity:

- Time from finding to reviewable pull request
- Percentage of proposed repairs accepted by maintainers
- Percentage of runs with reproducible evidence
- Regression rate after accepted repairs
- False-positive rate of maintenance findings
- Developer time saved per repository per month
- Cost per successfully verified maintenance task

## Competitive differentiation

PatchPilot overlaps with dependency bots, code-scanning products, coding agents, and CI systems. Its intended differentiation is the **closed-loop maintenance workflow with explicit evidence**: identify a maintenance issue, repair it, run the repository's checks safely, and deliver a reviewable PR with provenance.

This is a product hypothesis, not a proven moat. It must be validated against customer workflows and existing competitors.
