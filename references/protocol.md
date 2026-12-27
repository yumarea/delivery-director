# Delivery Director Operational Protocol

Load this protocol when starting or resuming a multi-round campaign. Keep `SKILL.md` light and keep authoritative campaign state on disk so any thread or tool can resume cleanly.

## 1. Topology Selection & Seamless Upgrades

All three modes share the exact same file contract and gate rules:

| Mode | Topology | Best For | Handoff & Guardrails |
|---|---|---|---|
| **Mode A** *(Default)* | Single-Tool, Single-Thread (main directs & verifies; isolated subagent implements) | 2–6 round fixes, medium refactors, minimal friction | Dispatch worker in an isolated branch/workspace. On a single shared branch, `worker_base` and `experimental_best` may point to the same artifact; never let the worker judge its own final pass. |
| **Mode B** | Single-Tool, Multi-Thread (director thread + worker thread) | Long campaigns where raw logs/builds bloat director context | Avoid homogeneous blind spots: pair a strong reasoning model as director with a fast implementation model as worker when available. |
| **Mode C** | Cross-Tool Dual-Agent (e.g., Codex directs, Antigravity implements) | Hard problems stalled in one tool; needs heterogeneous checks | Write full instructions to `rounds/Rxx/brief.md` first; send only a short pointer in UI chat to avoid focus-switch, lockscreen, or input-loss issues. |

**Upgrading Mid-Campaign (A → B → C):**
Keep `<campaign-dir>/BASELINE.json` and `SCORECARD.md` unchanged (never clear target counters). Close or explicitly cancel any `in_flight_dispatch`, write the next `rounds/Rxx/brief.md` citing `worker_base`, update `active_mode` in `BASELINE.json`, and point the new thread/tool to `BASELINE.json`, `SCORECARD.md`, and `rounds/Rxx/brief.md`.

## 2. Campaign Directory Contract

Initialize `<campaign-dir>/` inside the project's verification/artifact area (never inside unrelated source trees or public engine repos):

```text
<campaign-dir>/
├── BASELINE.json          # From assets/BASELINE.template.json (schema_version: 2)
├── SCORECARD.md           # From assets/SCORECARD.template.md
├── quarantine/            # Late or unacked deliveries isolated without touching baselines
└── rounds/
    └── R01/
        ├── brief.md       # From assets/round-brief.template.md (director writes)
        ├── ack.md         # From assets/round-ack.template.md (worker writes pre-work)
        ├── delivery.md    # Worker writes: changed files, candidate path, SHA-256, self-check
        └── verdict.md     # From assets/round-verdict.template.md (director writes after replay)
```

## 3. Pre-Work Handshake (`ack.md`), External Brief Hash & Verdict Binding

1. **Unique Dispatch & External Brief Hash:** Every brief gets a unique `dispatch_id`. After saving `rounds/Rxx/brief.md`, the director computes `brief_sha256` externally over the exact final file bytes and records it in `BASELINE.json` (`in_flight_dispatch.brief_sha256`); never embed a self-referential hash inside `brief.md`. Before editing code, the worker hashes the saved `rounds/Rxx/brief.md` bytes and writes `rounds/Rxx/ack.md` echoing `dispatch_id`, `brief_sha256`, bound `input_sha256`, and `worker_base` (`path` + `sha256`).
2. **Identity Mismatch, Immutability & Timeout:** If any fingerprint mismatches, mark `ACK_MISMATCH` and pause the dispatch. Once an ack is accepted—or flagged `NEEDS_REVERIFICATION` on resume—neither `ack_id` nor target `active_route` may be replaced midflight. On ack timeout, verify the prior worker session is inactive before re-dispatching. **An unacked brief never starts a round**, and failed handoffs, polling turns, chat, or duplicate reports never increment R&D round or failure counters.
3. **Conditional Starting-Metric Reproduction:** Ordinary rounds rely on identity verification to avoid paying full test costs twice. Require the worker to reproduce key starting metrics in `ack.md` ONLY on: cross-tool switch, baseline switch, merge conflict, or evidence mismatch.
4. **Single-Use Delivery-to-Verdict Binding:** `delivery.md` binds to the accepted in-flight dispatch (`ACCEPTED_FOR_REPLAY`). `verdict.md` and verdict application bind to that single pending delivered dispatch with exact matching `dispatch_id`, `ack_id`, `target_id`, `round`, candidate `path`, and candidate `sha256`, and consume it once. Missing, stale, replayed, duplicate, unacked, or stopped events are rejected with zero counter or pointer changes.

## 4. Three Version Roles, Scope Lock, Business Freshness & Anti-Regression

1. **Three Version Roles (+ Immutable `frozen_b0`):**
   - `frozen_b0`: Immutable starting baseline (`B0`) and bound standard input (`input_sha256`).
   - `worker_base`: Explicitly acknowledged starting version the worker builds upon.
   - `experimental_best`: Best verified experimental or isolated-combination candidate. **Isolated combinations update `experimental_best` only; they NEVER rewrite `worker_base` or `releasable_best`.**
   - `releasable_best`: Nullable (`null` until the current exact integrated build passes explicit full Tier 1 acceptance, independent verification, all mandatory criteria, declared `macro_sanity_spec`, and zero regression/blocker across all required targets on that same build).
2. **Scope Lock & Measurement Tooling Exemption:**
   - When `scope_locked` is `true` (default), adding new business targets to `targets[]` requires explicit owner approval.
   - Explicitly tagged `TIER1_MEASUREMENT` work (e.g., an evaluation or reconciliation harness needed to turn an `UNKNOWN`/`NOT_RUN` Tier 1 metric into a measurable check) is exempt from side-quest blocking. When `T1` is `PAUSED_BLOCKED`, orthogonal required targets may continue.
3. **Early End-to-End Slice, Optional `macro_sanity_spec` & Tier-1 Stagnation Budget:**
   - Reach an early measurable end-to-end slice first before micro-optimizations. When quantitative aggregates apply, declare `tier1_spec.macro_sanity_spec`; once declared, every Tier 1 business check must verify `macro_sanity_passed: true` (failure blocks `STOP_GOAL_MET`, `STOP_PLATEAU`, `releasable_best`, and resetting `rounds_without_tier1_gain`). Non-quantitative tasks leave `macro_sanity_spec: null`.
   - Each round verifies the current change plus exposed prior wins. Never default check status to `PASS`; `NOT_RUN` means unknown, never zero.
   - Distinguish **targeted checks** (`TARGETED`: refreshes freshness when covering both changed area and regression anchors under independent verification) from **full acceptance** (`FULL_ACCEPTANCE`: required for `STOP_GOAL_MET` and `releasable_best`). Prior-build `PASS` evidence never qualifies a new build for goal/release. On success write `status: COMPLETED`, `mandatory_all_passed: true`, `goal_met: true` and `regression_detected: false` per required target. In each target's `last_business_evidence` include the same `input_sha256`, `artifact_path`, `version_sha256`, `check_level: FULL_ACCEPTANCE`, `result_status: PASS`, and explicit true flags for `covered_changed_area`, `covered_regression_anchors`, `independent_verification` and `integrated_for_release`. Reopen the saved records and confirm the same decision before reporting success.
   - **Campaign Tier-1 Stagnation Budget (`rounds_without_tier1_gain`, default cap `3`):** Proxy-only gains, `UNVERIFIED`, repeated diagnoses, accepted-dispatch cancellations, and `ABORT_DRIFT` increment `rounds_without_tier1_gain`. Only independently verified Tier 1 net gain (covering changed area + regression anchors + passing any declared `macro_sanity_spec`) resets it. Hitting the cap fires `STOP_TIER1_STALL` for a human check-in (never interrupting actively improving Tier 1 runs; Mode B/C thread refresh is recommended on stall or context bloat).
   - After **2 effective R&D rounds** without refreshing relevant Tier 1 evidence (trial cadence, not a universal standard), the next step MUST run a targeted real business check **before** pivoting routes. Missing plateau tolerance prevents `STOP_PLATEAU` but never triggers an endless `RUN_BUSINESS_CHECK` loop when evidence is fresh.
   - A single focused diagnosis must lead to a concrete decision on the next turn; repeated diagnoses cannot extend budgets.
4. **Anti-Regression & `task-team` Composition:** Negative-test regression checks against known broken artifacts when recovering from prior drops. When a round needs multi-angle evidence checking or fresh non-authoring audit before promoting `releasable_best`, invoke `task-team` (when installed; otherwise fall back to `team-review` or a fresh read-only review).

## 5. User Stop, Conditional `ABORT_DRIFT`, Schedule Verification, Late Deliveries & Clean Resume

1. **Ordered `STOP_USER` Shutdown:**
   - First persist `campaign_status: "STOPPED_BY_USER"` in `BASELINE.json` and block all new dispatches and all pointer updates (including `experimental_best` / isolated experiments).
   - Notify active workers to halt.
   - Attempt cancellation of **each** campaign schedule/timer individually (`CANCELLED` vs `CANCEL_FAILED`), catching and recording any exception per schedule ID so remaining schedules are still attempted, and explicitly list every unclosed schedule ID to the user.
   - Report three plain facts: preserved wins, current experimental state, and where to resume later.
2. **Conditional In-Flight `ABORT_DRIFT`:**
   - Interrupt an in-flight round (`ABORT_DRIFT`) only when a verified premise or macro failure invalidates the run AND remaining cost outweighs diagnostic value (prefer letting short, nearly done runs finish and discard cleanly when diagnostic value is higher).
   - When triggered, apply `STOP_USER`-grade containment: mark the dispatch `ABORTED_DRIFT` and consume its IDs, verify cancellation of active schedules if requested, lock all version pointers, quarantine any late deliveries from that dispatch, and increment `rounds_without_tier1_gain`.
3. **Late-Delivery Quarantine:** Any delivery arriving after `STOP_USER`, or for an aborted/closed/consumed/unacked `dispatch_id`, is routed to `quarantine/` (`QUARANTINED_LATE` / `UNACKED`) and MUST NOT modify `frozen_b0`, `worker_base`, `experimental_best`, or `releasable_best`.
4. **Thread Switch & Resume Protocol:**
   - Use project-root-relative or absolute paths. On resume independently rehash the bound `input_path` and `frozen_b0` **unconditionally** (even when `releasable_best` is `null`), plus `releasable_best` when present. Mismatches block resumption/promotion. Load state strictly from disk (`BASELINE.json`, `SCORECARD.md`, latest `verdict.md`). Never reset inherited target counters (`rounds_since_business_check`, `consecutive_no_gain_rounds`, `route_fail_rounds`) or `campaign_counters.rounds_without_tier1_gain`.
   - Inspect `in_flight_dispatch`: if unclosed or partial work exists, flag `NEEDS_REVERIFICATION` (blocking ack replacement, route pivot, delivery, and verdict) and explicitly discard or independently re-verify it before starting a new dispatch.

5. **Resource limits and retention:** Before a large build, check free space against the configured floor. Remove only disposable outputs known to belong to this campaign. Preserve inputs, fallback versions, evidence and unrelated work. Pause a blocked build if space remains insufficient. On any campaign end verify cancellation of its own schedules.
6. **Reference helper inputs:** The director verifies files on disk before calling the helper. Supply independent observations as booleans. Omit `business_check` only for an independently measured R&D outcome without a business run. Explicit incomplete checks remain unverified and cannot create a measured loss. A matching `PASS` or `FAIL` needs both changed-area and regression coverage. Include `artifact_path`, `version_sha256` and `input_sha256` for replayed evidence. All three fields are required for full acceptance. Save returned state after each transition. The helper does not persist files or send commands. Run `evaluate` from the project root. Both `evaluate` and `resume_from_disk` rehash local `input_path` and `frozen_b0` unconditionally (plus `releasable_best` when present).

## 6. Reference State Machine & AICG Boundary

- **Optional Portable Reference Checker:** [scripts/director_gate.py](../scripts/director_gate.py) implements the schema v2 validator, pre-work ack checks, version-role isolation, counter persistence, 8-level stop priority, late-delivery quarantine, and trigger classifier using Python 3 standard library only (verified by [tests/test_delivery_director.py](../tests/test_delivery_director.py)). Standalone usage never requires running it as a mandatory hook.
- **AICG Capability Ownership:** `delivery-director` owns multi-round delivery control, baseline separation, business-evidence gating, anti-regression ratcheting, and stop governance—cleanly separated from `team-orchestrator` / `task-team` (single-round orchestration/review) and `professional-testing` (schema-v2 test execution/reporting).
