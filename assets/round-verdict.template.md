# Round Verdict: <Rxx>

- **Round Result**: `<PASS | FAIL | NO_GAIN | DIAGNOSIS | UNVERIFIED | ABORTED_DRIFT | REJECTED | REGRESSION | BLOCKED | UNACKED | QUARANTINED_LATE>`
- **Next Action**: `<CONTINUE | PIVOT | RUN_BUSINESS_CHECK | STOP_TIER1_STALL | STOP_GOAL_MET | STOP_PLATEAU | STOP_STALL | STOP_BLOCKED | STOP_USER>`
- **Releasable Status**: `<NOT_RELEASABLE | CANDIDATE_ONLY | RELEASABLE>`
- **Dispatch ID / Ack ID**: `<D-Rxx-001> / <ACK-Rxx-001>`
- **Target ID / Route ID**: `<T1> / <route-1>`
- **Candidate Tested**: `<artifact_path / sha256>`
- **Compared Against**: `<worker_base / experimental_best / releasable_best>`
- **Independent Replay Method**: `<command / script / live check>`

## Before vs After Comparison

| Metric | Prior Best | Candidate (`<Rxx>`) | Net Delta | Regression Check |
|---|---:|---:|---:|---|
| `<Tier 1 metric>` | `<val>` | `<val>` | `<delta>` | `<PASS \| FAIL \| NOT_RUN>` |
| `<Tier 2 metric>` | `<val>` | `<val>` | `<delta>` | `<PASS \| FAIL \| NOT_RUN>` |

## Business Evidence Freshness & Version Pointers
- **Business Check**: `<TARGETED | FULL_ACCEPTANCE> <PASS | FAIL | NOT_RUN>` on `<path / sha256 / input_sha256 / scope>`
- **Macro Sanity**: `<N/A | PASS | FAIL>`
- **Business Evidence Refreshed?**: `<Yes (covered changed area + regression anchors) | No (NOT_RUN or unrelated sample)>`
- **`worker_base`**: `<round / path / sha256>`
- **`experimental_best`**: `<round / path / sha256 / source>`
- **`releasable_best`**: `<None | round / path / sha256>`
- **Campaign Counter**: `rounds_without_tier1_gain=<n>/<limit>`
- **Persisted Target Counters**: `rounds_since_business_check=<n>`, `consecutive_no_gain_rounds=<n>`, `route_fail_rounds=<n>`

## Findings & Decision Rationale (Three Plain Facts)
- **What improved**: `<plain-language summary with exact numbers>`
- **Prior wins intact?**: `<yes/no + evidence>`
- **What remains / blocker**: `<remaining items, unrun business/release checks, or exact blocker>`

## Housekeeping & Schedule Status
- **Schedules / Timers Verified**: `<None | Active | All cancelled | CANCEL_FAILED: list exact IDs>`
- **Late Deliveries Quarantined**: `<None | path in quarantine/>`
- **Disk Free / Temp Cleanup**: `<free GiB + cleanup status>`
- **Next Step**: `<Next round brief | Run targeted business check | User decision needed>`
