# Scorecard: <Campaign Name>

- **Frozen Baseline (`B0`)**: `<version / path / sha256>`
- **Worker Base (`worker_base`)**: `<round / path / sha256 / acknowledged_dispatch_id>`
- **Experimental Best (`experimental_best`)**: `<round / path / sha256 / source>`
- **Releasable Best (`releasable_best`)**: `None` *(populates only after integrated build passes full Tier 1 + anti-regression)*
- **Bound Input**: `<input_path / sha256>`
- **Campaign Tier-1 Stagnation**: `rounds_without_tier1_gain=0 / 3`
- **Scope Lock**: `scope_locked=true` *(new targets require owner approval; Tier-1 measurement tooling exempt)*

> **Rules:** Never count diagnostic logs, suppressed warnings, test refactors, or reports as Tier 1/Tier 2 gains. `NOT_RUN` means unknown, never measured zero. Never declare `STOP_GOAL_MET` or `STOP_PLATEAU` from Tier 2 proxy metrics alone. When quantitative aggregates apply and `macro_sanity_spec` is declared, verify it on every Tier 1 check.

## Tier 1 — Final Business Acceptance (Must Pass to Release)

| Goal | Sample / Scope | Denominator | Mandatory Criteria | Acceptable Tolerance | Last Verified Version | Last Result | Status |
|---|---|---|---|---|---|---|---|
| `<T1: Primary outcome>` | `<exact scope>` | `<count / unit>` | `<pass criteria>` | `<tolerance or None>` | `<sha256 or None>` | `<result or NOT_RUN>` | `<NOT_RUN \| PASS \| FAIL>` |

## Tier 2 — Intermediate / Proxy Metrics (Progress Tracking Only)

| Metric | Target | B0 | R01 | R02 | Notes |
|---|---:|---:|---:|---:|---|
| `<e.g. Missing item count>` | `0` | `<val>` | `<val>` | `<val>` | |
| `<e.g. Unintended regressions vs Bn>` | `0` | `0` | `0` | `0` | |
