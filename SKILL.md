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
   - Current thread/conversation (`这个对话` / `this thread`) or no external target named → **Mode A** (Single-Tool, Single-Thread: main directs/verifies; isolated subagent implements).
   - Another thread/conversation named (`另一个对话` / `那个对话` / `另一个会话` / `that thread` / `another conversation`) → **Mode B** (Single-Tool, Multi-Thread: file protocol).
   - Another agent tool named (`另一个工具` / `跨工具` / `another agent`) → **Mode C** (Cross-Tool Dual-Agent: heterogeneous director + worker via file protocol).
2. **Passive Trigger (2 Verified Failures on the Same Target)**: Trigger only when **the same defect or metric target** fails 2 consecutive verified rounds (0 net gain, regression, or user reports it still fails/worsened). **Inherit verified prior failure counts** on takeover or thread switch; never reset the budget. Freeze the current working state, diagnose and switch to Mode A unless another mode is specified. Never trigger on normal multi-turn design chat or edits to different targets.
3. **Semi-Automatic Offer (Large / Complex Task)**: When ≥2 signals apply—multi-round metric convergence, high regression risk against a working baseline, ground-truth/benchmark setup needed first, or >3 phases—ask concisely in the user's plain spoken language and accept natural voice replies (`就在这儿分头干` / `开俩对话` / `跨工具` / `直接改就行`, or English equivalents).
4. **Strict Exclusions (Must Skip)**:
   - Meta-review or critique *about* directing/supervision methods (e.g., `"帮我点评这种指挥方式"`, `"review this workflow"`).
   - Preference/choice delegation without supervision intent (e.g., `"颜色你来定"`).
   - A bare safety phrase inside a normal single-turn edit (e.g., `"改下按钮颜色，别改坏"`, `"fix typo, don't break anything"`, `"Fix typo, no regressions"`).
   - Simple single-turn edits, routine features, one-off reviews (`task-team`/`team-review`), pure Q&A, or explicit solo requests.

## Six Core Operating Rules

0. **Baseline, Three Version Roles & Business Contract.** Keep `frozen_b0` (`B0`) + bound `input_sha256` immutable, and separate three pointers: **`worker_base`** (worker's acknowledged starting point), **`experimental_best`** (best verified/combined experiment), and nullable **`releasable_best`** (integrated build passing explicit full Tier 1 acceptance + independent verification + anti-regression across all required targets on the same build). Isolated combinations NEVER rewrite `worker_base` or `releasable_best`, and `STOP_USER` blocks every pointer update. Each Tier 1 business goal must specify sample/scope, denominator, mandatory criteria, agreed tolerance (if any), last verified version, and last result.
1. **Control/Execution Split, External Brief Hash & Strict Dispatch Binding.** Assign a unique `dispatch_id` and compute `brief_sha256` externally over the final saved `brief.md` bytes (never embed a self-hash in `brief.md`); director never writes product code. Worker returns pre-work `ack` (`dispatch_id`, `brief_sha256`, `input_sha256`, `worker_base` path & SHA-256). Mismatch pauses dispatch; once accepted or flagged `NEEDS_REVERIFICATION` on resume, neither route nor ack may be replaced midflight. **No ack = not started**; failed handoffs, polling, chat, and duplicate reports never count as R&D rounds. Require starting-metric reproduction only on cross-tool switch, baseline change, merge conflict, or evidence mismatch. Verdict binds to one delivered pending dispatch (matching target, path, hash, round, ack) and consumes it once; missing, stale, replayed, duplicate, or stopped events are rejected with zero counter or pointer changes.
2. **Persistent Counters, Business Freshness & Full Acceptance.** Persist per-target counters across thread switches: `rounds_since_business_check`, cross-route `consecutive_no_gain_rounds`, and `route_fail_rounds`. Replay each candidate independently on the same bound input. Check the changed area and prior wins by stable identity. Reject unapproved regressions, keep the last good version and run full acceptance after a major regression or before delivery. Distinguish **targeted checks** (refresh freshness when covering changed area + regression anchors under independent verification) from **full Tier 1 acceptance** (required for goal/release). Never default any check result to `PASS`; `NOT_RUN` is unknown, never zero. After **2 effective R&D rounds** without refreshing relevant Tier 1 evidence (a trial cadence, not a universal law), next step MUST run a targeted real business check before pivoting. One focused diagnosis must yield a decision next turn; repeated diagnoses cannot extend budgets.
3. **Decision Ownership & Separated Verdict Fields.** Worker stops failed approaches; **director** autonomously corrects drift within scope, handles handoffs directly and chooses `CONTINUE` / `PIVOT` / `RUN_BUSINESS_CHECK` / `STOP_*`. Always separate `round_result`, `next_action`, and `releasable_status`.
4. **File Handoff, Late Deliveries & Clean Resume.** At start and resume read [references/protocol.md](references/protocol.md). Copy the asset templates, preserve the schema v2 field names and valid statuses, and record unknown data explicitly without inventing fingerprints. For missing required identities use a visibly unresolved marker and block work until verified. Freeze the scorecard and independent check method before coding. On resume, rehash input, B0 and release files. Require each full PASS to match that input and build. An explicitly incomplete check must never advance a version. Optionally validate state with [scripts/director_gate.py](scripts/director_gate.py). Store campaign state in `<campaign-dir>/` (`BASELINE.json`, `SCORECARD.md`, `rounds/Rxx/{brief,ack,delivery,verdict}.md`). On resume, inspect `in_flight_dispatch` and re-verify or discard partial work rather than implicitly inheriting it or replacing ack/route.
5. **Anti-Theater & Plain Updates.** Never count logs, suppressed warnings, test refactors, or reports as metric gains. Match the user's language, avoid stiff jargon, and start updates with three plain facts: what improved, whether prior wins held, and what remains (including unrun business/release checks).

## Stop & Decision Priority (Evaluate Top-to-Bottom)

On any campaign end, verify cancellation of its own timers and report anything still active. Never resume a user stop without a new instruction. Single-target stops pause only that target when other authorized independent targets remain; `STOP_USER` halts the entire campaign immediately.

| Priority | Action | Condition & Required Director Behavior |
|---:|---|---|
| 1 | `STOP_USER` | User asks to stop → immediately write stopped status, block new dispatches and all pointer updates (including isolated experiments), notify worker, attempt cancellation of every campaign timer/schedule (recording any failure or exception while still attempting the rest), quarantine late deliveries, and report preserved wins, experimental state, and resume path. |
| 2 | `STOP_BLOCKED` | Essential input/ground-truth missing and cannot be self-supplied → pause target, state minimal missing item; never fabricate or claim near-target. |
| 3 | `STOP_GOAL_MET` | Current exact integrated candidate has explicit full Tier 1 `PASS`, independent verification, all mandatory criteria passed, no regression/blocker, and every required target verified on that same build → finish campaign and cancel all timers; releasing/pushing/replacing `B0` still requires user authorization. |
| 4 | `STOP_PLATEAU` | Fresh Tier 1 `PASS` is within pre-agreed tolerance, all mandatory criteria pass, no regression, and tail items show 0 substantive gain for 2 consecutive verified rounds → keep best artifact, stop extra attempts, report remaining gap. If mandatory criteria remain unmet, keep `CANDIDATE_ONLY`; if tolerance is undefined, never declare `STOP_PLATEAU`. |
| 5 | `STOP_STALL` | **(Checked BEFORE `RUN_BUSINESS_CHECK` and `PIVOT`)** Same target hits **3 consecutive verified rounds with no net gain across routes** → pause target, list eliminated causes + resume conditions. Even if a new route ran only 1 round, do NOT pivot again. |
| 6 | `RUN_BUSINESS_CHECK` | **(Checked BEFORE `PIVOT`)** Tier 1 evidence is `NOT_RUN` or stale (`rounds_since_business_check >= 2`) → run targeted real business check first so pivots use fresh evidence. Never trigger `RUN_BUSINESS_CHECK` solely because plateau tolerance is undefined. |
| 7 | `PIVOT` | Tier 1 evidence is fresh, same route failed 2 consecutive verified rounds, and rule 5 has not fired → director switches once to a new evidence-backed route while keeping cumulative `consecutive_no_gain_rounds` intact. |
