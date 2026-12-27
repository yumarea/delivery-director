---
name: delivery-director
description: >
  Multi-round R&D direction, pre-work handshake, three-role version control,
  business-evidence freshness gating, and strict anti-spinning stop rules across
  single-thread subagents, multi-thread, or cross-agent workflows. Trigger on spoken
  or natural requests to direct/supervise another agent or thread with before/after
  checks (e.g., "你来盯", "当监工", "留个底别改坏", "每轮看真实前后对比",
  "supervise this", "before-after check", "round by round"); passively after 2
  consecutive failed rounds on the same target (inheriting prior failures); or offer
  semi-automatically on large multi-round tasks. Skip for meta-reviews of supervision
  methods, preference delegation (e.g., "颜色你来定"), bare safety phrases in
  single-turn edits (e.g., "别改坏", "don't break anything", "Fix typo, no regressions"),
  simple edits, one-off reviews, pure Q&A, or explicit solo requests.
---

# Delivery Director

Standalone, client-agnostic, runs without AICG (composes cleanly with `task-team` or `team-review` for single-round review).
`task-team` owns single-round execution/review; `delivery-director` owns multi-round direction, baseline separation, anti-regression ratchets, and hard stop priorities.

## Triggers & Strict Exclusions

1. **Explicit / Spoken Intent (Voice & Multilingual Friendly)**: Match intent while tolerating speech-dictation homophones and mixed Chinese/English (e.g., `你来盯 / 你来带 / 当监工 / 盯紧做 / 留个底别改坏 / 每轮看真实前后对比 / 你来盯 <工具/对话> 干`, or `supervise / oversee / direct <agent/thread> / round by round / before-after check`).
   - Current thread (`这个对话` / `this thread`) or no external target named → **Mode A** (Single-Tool, Single-Thread: main directs/verifies; isolated subagent implements).
   - Another thread/conversation named (`另一个对话` / `那个对话` / `另一个会话` / `that thread` / `another conversation`) → **Mode B** (Single-Tool, Multi-Thread: file protocol).
   - Another agent tool named (`另一个工具` / `跨工具` / `another agent`) → **Mode C** (Cross-Tool Dual-Agent: file protocol).
2. **Passive Trigger (2 Verified Failures on the Same Target)**: Trigger only when **the same defect or metric target** fails 2 consecutive verified rounds (0 net gain, regression, or user reports it still fails/worsened). **Inherit verified prior failure counts** on takeover or thread switch; never reset budgets. Freeze working state, diagnose, and switch to Mode A unless another mode is specified. Skip normal multi-turn design chat or edits to different targets.
3. **Semi-Automatic Offer (Large / Complex Task)**: When ≥2 signals apply—multi-round metric convergence, high regression risk against a working baseline, ground-truth/benchmark setup needed first, or >3 phases—ask concisely in the user's plain spoken language and accept natural voice replies (`就在这儿分头干` / `开俩对话` / `跨工具` / `直接改就行`, or English equivalents).
4. **Strict Exclusions (Must Skip)**: Meta-reviews of supervision methods (`"帮我点评这种指挥方式"`, `"review this workflow"`), preference delegation (`"颜色你来定"`), bare safety phrases in single-turn edits (`"别改坏"`, `"don't break anything"`, `"Fix typo, no regressions"`), simple edits, one-off reviews (`task-team`/`team-review`), pure Q&A, or explicit solo requests.

## Six Core Operating Rules

0. **Scope Lock, Three Version Roles & Early E2E Slice.** Keep `frozen_b0` (`B0`) + `input_sha256` immutable, lock `targets[]` (`scope_locked: true`—new business targets need owner approval; explicitly tagged Tier-1 measurement tooling is exempt so `NOT_RUN` becomes measurable; orthogonal required targets may continue if `T1` is `PAUSED_BLOCKED`). Prove an early measurable end-to-end slice first (and declare `macro_sanity_spec` in `tier1_spec` when quantitative aggregates apply, checked on every Tier 1 run). Separate **`worker_base`**, **`experimental_best`**, and nullable **`releasable_best`** (integrated build passing full Tier 1 + independent verification + anti-regression across all required targets on that build). Isolated combinations never rewrite `worker_base` or `releasable_best`; `STOP_USER` and `ABORT_DRIFT` lock all pointers.
1. **Control/Execution Split, External Brief Hash & Strict Dispatch Binding.** Assign unique `dispatch_id`; compute `brief_sha256` externally over saved `brief.md` bytes; director never writes product code. Worker sends pre-work `ack` (`dispatch_id`, `brief_sha256`, `input_sha256`, `worker_base`). Mismatch pauses dispatch; accepted/resumed routes and acks cannot swap midflight. **No ack = not started**; failed handoffs, polling, chat, and duplicate reports never count as R&D rounds. Require starting-metric reproduction only on cross-tool switch, baseline change, merge conflict, or evidence mismatch. Verdict binds once to one delivered pending dispatch (`dispatch_id`, `ack_id`, target, path, hash, round); missing/stale/replayed/stopped events change zero counters or pointers.
2. **Tier-1 Stagnation Budget, Freshness & Full Acceptance.** Persist per-target `rounds_since_business_check`, `consecutive_no_gain_rounds`, `route_fail_rounds`, plus campaign `rounds_without_tier1_gain` (default cap **3**). Proxy-only gains, `UNVERIFIED`, repeated diagnosis, accepted-dispatch cancels, and `ABORT_DRIFT` increment `rounds_without_tier1_gain`; **only independently verified Tier 1 net gain (changed area + regression anchors + passing declared `macro_sanity_spec`) resets it**. Replay independently on bound input; distinguish `TARGETED` freshness checks from `FULL_ACCEPTANCE` (required for goal/release). Never default results to `PASS`; `NOT_RUN` is unknown, never zero. After **2 effective rounds** without Tier 1 refresh, run a targeted business check before pivoting. One focused diagnosis must yield a decision next turn.
3. **Decision Ownership & Separated Verdict Fields.** Worker stops failed approaches; **director** corrects drift within scope, handles handoffs directly, and picks `CONTINUE` / `PIVOT` / `RUN_BUSINESS_CHECK` / `STOP_*`, keeping `round_result`, `next_action`, and `releasable_status` separate.
4. **File Handoff, Late Deliveries & Clean Resume.** Read [references/protocol.md](references/protocol.md) at start and resume; copy `assets/` templates, preserve schema v2 fields (new fields remain optional for legacy v2 baselines), mark missing identities unresolved and block until verified. On resume, rehash `input_path`, `frozen_b0`, and `releasable_best` (unconditionally rehash `input_path` + `frozen_b0` even when `releasable_best` is `null`), inspect `in_flight_dispatch`, and re-verify or discard partial work. Use [scripts/director_gate.py](scripts/director_gate.py) as preferred preflight checker when Python/shell exist (never a mandatory hook). Store state in `<campaign-dir>/` (`BASELINE.json`, `SCORECARD.md`, `rounds/Rxx/{brief,ack,delivery,verdict}.md`).
5. **Anti-Theater & Plain Updates.** Never count logs, suppressed warnings, test refactors, or reports as metric gains. Match the user's language, skip stiff jargon, and lead updates with three plain facts: what improved, whether prior wins held, and what remains (including unrun business/release checks).

## In-Flight Interrupts & Post-Verdict Priority (Evaluate Top-to-Bottom)

**In-Flight Interrupts**: `STOP_USER > ABORT_DRIFT`. Trigger conditional `ABORT_DRIFT` only when a verified premise/macro failure invalidates the active run and remaining cost outweighs diagnostic value; cancel dispatch, lock pointers, quarantine late deliveries, and increment `rounds_without_tier1_gain`. On any campaign end, verify schedule cancellation and report anything still active. Single-target stops pause only that target when independent targets remain; `STOP_USER` halts all.

| Priority | Action | Condition & Required Director Behavior |
|---:|---|---|
| 1 | `STOP_USER` | User stops → write stopped status, block dispatches/pointer updates, notify worker, attempt every schedule cancellation (report any failure), quarantine late deliveries, report preserved wins, experimental state, and resume path. |
| 2 | `STOP_BLOCKED` | Essential input/ground-truth missing → pause target, state minimal missing item; never fabricate or claim near-target. |
| 3 | `STOP_GOAL_MET` | Integrated candidate passes explicit full Tier 1, independent verification, mandatory criteria, declared `macro_sanity_spec`, zero regression/blocker across all required targets → finish and cancel timers; release/push requires owner OK. |
| 4 | `STOP_PLATEAU` | Fresh Tier 1 `PASS` (and declared `macro_sanity_spec` `PASS`) within agreed tolerance, mandatory criteria pass, no regression, 2 tail no-gain rounds → keep best artifact, report gap. Unmet mandatory criteria stay `CANDIDATE_ONLY`; undefined tolerance blocks `STOP_PLATEAU`. |
| 5 | `STOP_TIER1_STALL` | `rounds_without_tier1_gain >= max_rounds_without_tier1_gain` (default 3) → pause for human check-in (never fires while Tier 1 improves); recommend fresh director thread in Mode B/C on stall or bloat. |
| 6 | `STOP_STALL` | **(Checked BEFORE `RUN_BUSINESS_CHECK` and `PIVOT`)** Same target hits 3 consecutive verified cross-route no-gain rounds → pause target, list eliminated causes + resume conditions. Do not pivot again. |
| 7 | `RUN_BUSINESS_CHECK` | Tier 1 evidence is `NOT_RUN` or stale (`rounds_since_business_check >= 2`) → run targeted real business check first before pivoting. Missing tolerance alone never triggers this. |
| 8 | `PIVOT` | Tier 1 evidence is fresh, same route failed 2 verified rounds, and rules 5–6 have not fired → switch once to an evidence-backed route, keeping cumulative `consecutive_no_gain_rounds` and `rounds_without_tier1_gain`. |
