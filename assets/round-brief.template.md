# Round Brief: <Rxx>

- **Dispatch ID**: `<D-Rxx-001>`
- **Target ID**: `<T1>`
- **Route ID**: `<route-1>`
- **Dispatch Purpose**: `<PRIMARY | TIER1_MEASUREMENT>`
- **Mode**: `<A: Isolated Subagent | B: Worker Thread | C: Cross-Tool>`
- **Expected Worker Base (`worker_base`)**: `<artifact_path / sha256>`
- **Bound Input**: `<input_path / sha256>`
- **Reproduce Starting Metrics Required?**: `<No | Yes (only on cross-tool switch / baseline change / merge conflict / evidence mismatch)>`

## 0. Mandatory Pre-Work Acknowledgement (`rounds/<Rxx>/ack.md`)
The director computes `brief_sha256` externally over the final saved bytes of `rounds/<Rxx>/brief.md` and records it in `BASELINE.json` (`in_flight_dispatch.brief_sha256`); never embed a self-referential hash inside `brief.md`. Before editing any code, compute the SHA-256 of the saved `rounds/<Rxx>/brief.md` bytes and write `ack.md` matching `Dispatch ID`, `Brief SHA-256`, `Input SHA-256`, and `worker_base` (`path` + `sha256`). If anything mismatches, STOP and report `ACK_MISMATCH` without coding. **Unacked work does not count as started.**

## 1. Objective & Expected Delta
- Target defect or metric to improve: `<specific item>`
- Measurable delta required to pass: `<e.g. reduce missing count from X to Y>`

## 2. Targeted Check Scope & Non-Regression Floor
- **Changed Area + Exposed Regression Anchors**: `<explicit items that must be checked>`
- **Non-Regression Floor**: `<previously verified wins from worker_base / releasable_best that must keep 0 regression>`

## 3. Out of Scope / Do Not Touch
- Do NOT overwrite `frozen_b0`, fabricate `releasable_best`, or modify `<bound input / unrelated modules>`.
- Do NOT expand scope into unrelated bugs or rewrite test checks to inflate pass counts.

## 4. Required Delivery (`rounds/<Rxx>/delivery.md`)
Return a concise report citing both **`Dispatch ID`** and **`Ack ID`**, containing:
1. Changed files / patch summary
2. Candidate artifact path and `SHA-256`
3. Self-check command and observed raw output
4. Disposable temp files cleaned + current free disk space

## 5. Worker Stop Rule
- If the current approach fails twice or hits a missing ground-truth blocker, stop the failed approach and report the exact blocker in `delivery.md`. **The director decides whether to pivot routes or pause the target.**
