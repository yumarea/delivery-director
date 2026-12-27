#!/usr/bin/env python3
"""Portable behavioral and structural tests for delivery-director."""

import copy
import json
from pathlib import Path
import re
import sys
import tempfile
from typing import Optional
import unittest

SKILL_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import director_gate as dg  # noqa: E402


def make_baseline(tmp_dir: Optional[Path] = None) -> dict:
    """Load the template baseline and bind concrete sample hashes for testing."""
    data = json.loads((SKILL_ROOT / "assets" / "BASELINE.template.json").read_text(encoding="utf-8"))
    data["campaign"] = "sample-campaign"
    data["created_at"] = "2026-12-24T00:00:00Z"
    if tmp_dir is not None:
        inp = tmp_dir / "input.dat"
        inp.write_text("standard-input-v1", encoding="utf-8")
        b0 = tmp_dir / "b0.bin"
        b0.write_text("baseline-v0", encoding="utf-8")
        data["frozen_b0"]["input_path"] = str(inp)
        data["frozen_b0"]["input_sha256"] = dg.sha256_file(inp)
        data["frozen_b0"]["artifact_path"] = str(b0)
        data["frozen_b0"]["sha256"] = dg.sha256_file(b0)
        data["worker_base"]["artifact_path"] = str(b0)
        data["worker_base"]["sha256"] = dg.sha256_file(b0)
        data["experimental_best"]["artifact_path"] = str(b0)
        data["experimental_best"]["sha256"] = dg.sha256_file(b0)
    return data


def deliver(state, target_id, round_id, candidate_path, candidate_sha256):
    route = next(t["active_route"] for t in state["targets"] if t["id"] == target_id)
    d, a = "dispatch-" + round_id, "ack-" + round_id
    h = dg.sha256_text(d)
    base = state["worker_base"]
    dispatch = dg.create_dispatch(state, d, target_id, route, h)
    assert dispatch["status"] == "DISPATCHED"
    ack = dg.record_ack(state, d, a, h, state["frozen_b0"]["input_sha256"],
                        base["artifact_path"], base["sha256"])
    assert ack["ack_status"] == "ACCEPTED"
    delivery = dg.record_delivery(state, d, a, round_id, candidate_path, candidate_sha256)
    assert delivery["delivery_status"] == "ACCEPTED_FOR_REPLAY"
    return dict(dispatch_id=d, ack_id=a)


def verified_round(state, target_id, round_id, candidate_path, candidate_sha256, **kwargs):
    args = (state, target_id, round_id, candidate_path, candidate_sha256)
    ids = deliver(*args)
    check = kwargs.get("business_check")
    if check:
        check.setdefault("version_sha256", candidate_sha256)
        check.setdefault("artifact_path", candidate_path)
        check.setdefault("input_sha256", state["frozen_b0"]["input_sha256"])
    result = dg.apply_round_verdict(*args, **ids, independent_verification=True, **kwargs)
    assert result["applied"]
    return result


class DeliveryDirectorTests(unittest.TestCase):
    def test_01_templates_frontmatter_and_privacy_clean(self) -> None:
        """Verify schema v2 template, valid frontmatter, and zero personal data."""
        baseline = json.loads((SKILL_ROOT / "assets" / "BASELINE.template.json").read_text(encoding="utf-8"))
        self.assertEqual(dg.validate_baseline_data(baseline), [])

        skill_md = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill_md.startswith("---\n"))
        self.assertIn("\nname: delivery-director\n", skill_md)

        expected_files = [
            SKILL_ROOT / "SKILL.md",
            SKILL_ROOT / "references" / "protocol.md",
            SKILL_ROOT / "assets" / "BASELINE.template.json",
            SKILL_ROOT / "assets" / "SCORECARD.template.md",
            SKILL_ROOT / "assets" / "round-brief.template.md",
            SKILL_ROOT / "assets" / "round-ack.template.md",
            SKILL_ROOT / "assets" / "round-verdict.template.md",
        ]
        forbidden = re.compile(r"(/Users/[A-Za-z0-9._-]+|/home/[A-Za-z0-9._-]+|sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,})")
        for fpath in expected_files:
            self.assertTrue(fpath.exists(), f"Missing {fpath}")
            content = fpath.read_text(encoding="utf-8")
            self.assertIsNone(forbidden.search(content), f"Forbidden leak term in {fpath}")

    def test_02_version_role_isolation_unacked_dispatch_and_polling(self) -> None:
        """Isolated experiment updates experimental_best only; unacked/polling never count."""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            state = make_baseline(tmp)
            orig_worker_base = copy.deepcopy(state["worker_base"])

            combo = tmp / "combo.bin"
            combo.write_text("isolated-combo-150", encoding="utf-8")
            dg.record_isolated_experiment(state, "R03-combo", str(combo), dg.sha256_file(combo))

            self.assertEqual(state["experimental_best"]["round"], "R03-combo")
            self.assertEqual(state["worker_base"], orig_worker_base)
            self.assertIsNone(state["releasable_best"])

            brief_hash = dg.sha256_text("brief-r04")
            dres = dg.create_dispatch(state, "D-R04", "T1", "route-1", brief_hash)
            self.assertEqual(dres["status"], "DISPATCHED")

            # Polling twice must not count as R&D rounds or failures.
            dg.record_poll_or_chat(state, "poll-1")
            dg.record_poll_or_chat(state, "poll-2")
            counters = state["targets"][0]["counters"]
            self.assertEqual(counters["consecutive_no_gain_rounds"], 0)
            self.assertEqual(counters["rounds_since_business_check"], 0)

            # Unacked delivery must be rejected cleanly without changing baselines.
            deliv = dg.record_delivery(state, "D-R04", None, "R04", str(combo), dg.sha256_file(combo))
            self.assertEqual(deliv["delivery_status"], "UNACKED")
            self.assertEqual(state["worker_base"], orig_worker_base)

    def test_03_prework_ack_identity_and_conditional_reproduction(self) -> None:
        """Reject mismatched ack identities and enforce conditional starting-metric repro."""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            state = make_baseline(tmp)
            brief_hash = dg.sha256_text("brief-r01")

            # Routine round: reproduction not required.
            dg.create_dispatch(state, "D-R01", "T1", "route-1", brief_hash, require_repro=False)
            bad_ack = dg.record_ack(
                state,
                "D-R01",
                "ACK-1",
                brief_hash,
                "wrong-input-hash",
                state["worker_base"]["artifact_path"],
                state["worker_base"]["sha256"],
            )
            self.assertEqual(bad_ack["ack_status"], "ACK_MISMATCH")
            self.assertIn("input_sha256", bad_ack["mismatches"])
            self.assertEqual(state["in_flight_dispatch"]["status"], "ACK_MISMATCH")

            good_ack = dg.record_ack(
                state,
                "D-R01",
                "ACK-2",
                brief_hash,
                state["frozen_b0"]["input_sha256"],
                state["worker_base"]["artifact_path"],
                state["worker_base"]["sha256"],
            )
            self.assertEqual(good_ack["ack_status"], "ACCEPTED")
            dg.close_or_cancel_dispatch(state)

            # Cross-tool round: require_repro=True rejects missing starting metrics.
            dg.create_dispatch(state, "D-R02", "T1", "route-1", brief_hash, require_repro=True)
            missing_repro = dg.record_ack(
                state,
                "D-R02",
                "ACK-3",
                brief_hash,
                state["frozen_b0"]["input_sha256"],
                state["worker_base"]["artifact_path"],
                state["worker_base"]["sha256"],
                reproduced_metrics=None,
            )
            self.assertEqual(missing_repro["ack_status"], "ACK_MISMATCH")
            self.assertIn("missing_reproduced_starting_metrics", missing_repro["mismatches"])

            ok_repro = dg.record_ack(
                state,
                "D-R02",
                "ACK-4",
                brief_hash,
                state["frozen_b0"]["input_sha256"],
                state["worker_base"]["artifact_path"],
                state["worker_base"]["sha256"],
                reproduced_metrics={"missing_count": 50},
            )
            self.assertEqual(ok_repro["ack_status"], "ACCEPTED")

    def test_04_high_proxy_vs_unrun_tier1_business_check(self) -> None:
        """99% proxy gain with NOT_RUN Tier 1 must never declare goal met or plateau."""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            state = make_baseline(tmp)
            state["targets"][0]["tier1_spec"]["acceptable_tolerance"] = 0.02
            cand = tmp / "cand.bin"
            cand.write_text("proxy-99-percent", encoding="utf-8")

            verdict = verified_round(
                state,
                target_id="T1",
                round_id="R01",
                candidate_path=str(cand),
                candidate_sha256=dg.sha256_file(cand),
                improved_primary=True,
                regression_detected=False,
                business_check=None,
                mandatory_all_passed=False,
                within_tolerance=False,
            )
            self.assertEqual(verdict["next_action"], "RUN_BUSINESS_CHECK")
            self.assertNotIn(verdict["next_action"], ("STOP_GOAL_MET", "STOP_PLATEAU"))
            self.assertIsNone(state["releasable_best"])

    def test_05_inherited_counters_and_cross_route_three_before_pivot(self) -> None:
        """Inherit 2 prior failures, pivot once, then STOP_STALL on 3rd cross-route fail."""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            state = make_baseline(tmp)
            # Add an independent second target to verify isolation on single-target stall.
            t2 = copy.deepcopy(state["targets"][0])
            t2["id"] = "T2"
            t2["name"] = "independent-target"
            t2["last_business_evidence"]["result_status"] = "PASS"
            state["targets"].append(t2)

            state["targets"][0]["last_business_evidence"]["result_status"] = "PASS"
            state["targets"][0]["counters"]["inherited_prior_failures"] = 2
            state["targets"][0]["counters"]["consecutive_no_gain_rounds"] = 2
            state["targets"][0]["counters"]["route_fail_rounds"] = 2

            bpath = tmp / "BASELINE.json"
            bpath.write_text(json.dumps(state), encoding="utf-8")
            resumed = dg.resume_from_disk(bpath)["state"]

            # 2 inherited same-route failures -> PIVOT once (cross-route limit is 3).
            self.assertEqual(dg.evaluate_target_decision(resumed, "T1"), "PIVOT")
            dg.pivot_route(resumed, "T1", "route-2")
            self.assertEqual(resumed["targets"][0]["counters"]["consecutive_no_gain_rounds"], 2)
            self.assertEqual(resumed["targets"][0]["counters"]["route_fail_rounds"], 0)

            # 1 failed round on route-2 => consecutive_no_gain_rounds=3, route_fail_rounds=1 -> STOP_STALL.
            cand = tmp / "r3.bin"
            cand.write_text("r3-fail", encoding="utf-8")
            verdict = verified_round(
                resumed,
                target_id="T1",
                round_id="R03",
                candidate_path=str(cand),
                candidate_sha256=dg.sha256_file(cand),
                improved_primary=False,
                regression_detected=False,
            )
            self.assertEqual(verdict["next_action"], "STOP_STALL")
            # Independent target T2 remains unaffected and continues.
            self.assertEqual(dg.evaluate_target_decision(resumed, "T2"), "CONTINUE")

    def test_06_business_evidence_freshness_and_irrelevant_sample_rejection(self) -> None:
        """Alternating proxy + diagnosis triggers check; unrelated samples do not refresh."""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            state = make_baseline(tmp)
            state["safety_limits"]["max_rounds_without_tier1_gain"] = 4
            state["targets"][0]["last_business_evidence"]["result_status"] = "PASS"
            state["targets"][0]["last_business_evidence"]["input_sha256"] = state["frozen_b0"]["input_sha256"]
            cand = tmp / "r1.bin"
            cand.write_text("proxy-tweak", encoding="utf-8")

            # Round 1: proxy improvement without business check.
            v1 = verified_round(
                state, "T1", "R01", str(cand), dg.sha256_file(cand), improved_primary=True, regression_detected=False
            )
            self.assertEqual(v1["counters"]["rounds_since_business_check"], 1)
            self.assertEqual(v1["next_action"], "CONTINUE")

            # Round 2: diagnosis-only turn still pushes rounds_since_business_check to 2 -> RUN_BUSINESS_CHECK.
            v2 = verified_round(
                state,
                "T1",
                "R02",
                str(cand),
                dg.sha256_file(cand),
                improved_primary=False,
                regression_detected=False,
                is_diagnosis_only=True,
            )
            self.assertEqual(v2["counters"]["rounds_since_business_check"], 2)
            self.assertEqual(v2["next_action"], "RUN_BUSINESS_CHECK")

            # Checking an unrelated sample must NOT refresh freshness.
            v3 = verified_round(
                state,
                "T1",
                "R03",
                str(cand),
                dg.sha256_file(cand),
                improved_primary=True,
                regression_detected=False,
                business_check={
                    "ran": True,
                    "covered_changed_area": False,
                    "covered_regression_anchors": True,
                    "result_status": "PASS",
                    "covered_scope": ["unrelated-module"],
                },
            )
            self.assertEqual(v3["counters"]["rounds_since_business_check"], 3)
            self.assertEqual(v3["next_action"], "RUN_BUSINESS_CHECK")

            # Checking both changed area + regression anchors refreshes freshness to 0.
            v4 = verified_round(
                state,
                "T1",
                "R04",
                str(cand),
                dg.sha256_file(cand),
                improved_primary=True,
                regression_detected=False,
                business_check={
                    "ran": True,
                    "covered_changed_area": True,
                    "covered_regression_anchors": True,
                    "result_status": "PASS",
                    "result_summary": "Target + anchors passed",
                    "covered_scope": ["changed-area", "anchors"],
                },
            )
            self.assertEqual(v4["counters"]["rounds_since_business_check"], 0)
            self.assertEqual(v4["next_action"], "CONTINUE")

    def test_07_user_stop_failed_timer_cancel_and_late_delivery_quarantine(self) -> None:
        """STOP_USER blocks dispatches, reports unclosed timers, and quarantines late output."""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            state = make_baseline(tmp)
            state["schedules"] = [{"id": "sched-1"}, {"id": "sched-2"}]
            brief_hash = dg.sha256_text("brief-r01")
            dg.create_dispatch(state, "D-R01", "T1", "route-1", brief_hash)
            dg.record_ack(
                state,
                "D-R01",
                "ACK-1",
                brief_hash,
                state["frozen_b0"]["input_sha256"],
                state["worker_base"]["artifact_path"],
                state["worker_base"]["sha256"],
            )

            snap_b0 = copy.deepcopy(state["frozen_b0"])
            snap_wb = copy.deepcopy(state["worker_base"])
            snap_eb = copy.deepcopy(state["experimental_best"])

            stop_res = dg.request_user_stop(state, cancel_fn=lambda sid: sid == "sched-1")
            self.assertEqual(stop_res["next_action"], "STOP_USER")
            self.assertEqual(stop_res["cancelled_schedules"], ["sched-1"])
            self.assertEqual(stop_res["unclosed_schedules"], ["sched-2"])
            self.assertEqual(dg.evaluate_target_decision(state, "T1"), "STOP_USER")

            # New dispatch must be blocked.
            blocked = dg.create_dispatch(state, "D-R02", "T1", "route-1", brief_hash)
            self.assertEqual(blocked["status"], "BLOCKED_USER_STOP")

            # Late delivery must be quarantined and must not mutate baselines.
            late = tmp / "late.bin"
            late.write_text("late-worker-output", encoding="utf-8")
            qres = dg.record_delivery(state, "D-R01", "ACK-1", "R01", str(late), dg.sha256_file(late))
            self.assertEqual(qres["delivery_status"], "QUARANTINED_LATE")
            self.assertEqual(len(state["quarantined_deliveries"]), 1)
            self.assertEqual(state["frozen_b0"], snap_b0)
            self.assertEqual(state["worker_base"], snap_wb)
            self.assertEqual(state["experimental_best"], snap_eb)
            self.assertIsNone(state["releasable_best"])

    def test_08_plateau_guardrails_and_releasable_promotion(self) -> None:
        """Enforce tolerance + mandatory criteria for STOP_PLATEAU and full Tier 1 for release."""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            state = make_baseline(tmp)
            target = state["targets"][0]
            target["last_business_evidence"]["result_status"] = "PASS"
            target["counters"]["consecutive_no_gain_rounds"] = 2

            # Negative A: undefined tolerance refuses STOP_PLATEAU.
            target["tier1_spec"]["acceptable_tolerance"] = None
            target["within_tolerance"] = True
            target["mandatory_all_passed"] = True
            self.assertNotEqual(dg.evaluate_target_decision(state, "T1"), "STOP_PLATEAU")

            # Negative B: unmet mandatory criterion refuses STOP_PLATEAU.
            target["tier1_spec"]["acceptable_tolerance"] = 0.01
            target["mandatory_all_passed"] = False
            self.assertNotEqual(dg.evaluate_target_decision(state, "T1"), "STOP_PLATEAU")

            # Positive: tolerance defined + within tolerance + mandatory passed + 2 tail rounds -> STOP_PLATEAU.
            target["mandatory_all_passed"] = True
            self.assertEqual(dg.evaluate_target_decision(state, "T1"), "STOP_PLATEAU")
            blocked = dg.create_dispatch(state, "D-PLATEAU", "T1", "route-1", dg.sha256_text("plateau"))
            self.assertEqual(blocked["status"], "BLOCKED_STOP_PLATEAU")

            # Integrated release promotion requires mandatory_all_passed + Tier 1 PASS + no regression.
            target["counters"]["consecutive_no_gain_rounds"] = 0
            rel = tmp / "release.bin"
            rel.write_text("integrated-release", encoding="utf-8")
            v_rel = verified_round(
                state,
                "T1",
                "R05",
                str(rel),
                dg.sha256_file(rel),
                improved_primary=True,
                regression_detected=False,
                business_check={
                    "ran": True,
                    "covered_changed_area": True,
                    "covered_regression_anchors": True,
                    "result_status": "PASS",
                    "covered_scope": ["full"],
                    "check_level": "FULL_ACCEPTANCE",
                },
                mandatory_all_passed=True,
                within_tolerance=True,
                integrated_for_release=True,
                goal_met=True,
                update_worker_base=True,
            )
            self.assertEqual(v_rel["releasable_status"], "RELEASABLE")
            self.assertEqual(v_rel["next_action"], "STOP_GOAL_MET")
            self.assertEqual(state["releasable_best"]["round"], "R05")

    def test_09_trigger_classifier_positive_and_negative_exclusions(self) -> None:
        """Verify Mode A/B/C, passive, semi-auto triggers and strict exclusions."""
        # Positive triggers
        self.assertEqual(dg.classify_trigger("你来盯另一个工具继续修")["decision"], "EXPLICIT_MODE_C")
        self.assertEqual(
            dg.classify_trigger("direct another agent to fix this round by round")["decision"],
            "EXPLICIT_MODE_C",
        )
        self.assertEqual(dg.classify_trigger("你盯着这个对话继续推")["decision"], "EXPLICIT_MODE_A")
        self.assertEqual(dg.classify_trigger("supervise that thread")["decision"], "EXPLICIT_MODE_B")
        self.assertEqual(
            dg.classify_trigger("你来盯这个性能优化，每轮给我看真实前后对比")["decision"],
            "EXPLICIT_MODE_A",
        )
        self.assertEqual(
            dg.classify_trigger("supervise this with before-after check and no regressions")["decision"],
            "EXPLICIT_MODE_A",
        )
        self.assertEqual(
            dg.classify_trigger("还是不行", {"same_target_verified_failures": 2})["decision"],
            "PASSIVE_MODE_A",
        )
        self.assertEqual(
            dg.classify_trigger("做个大重构", {"multi_round_metric": True, "high_regression_risk": True})["decision"],
            "SEMI_AUTO_OFFER",
        )

        # Negative exclusions (must SKIP)
        for phrase in (
            "帮我点评这种指挥方式",
            "review this delivery-director workflow",
            "把这个按钮颜色改一下，别改坏",
            "fix this typo and don't break anything",
            "我自己来改",
            "work solo on this",
            "帮我做一次代码评审",
        ):
            self.assertEqual(dg.classify_trigger(phrase)["decision"], "SKIP", f"Should skip: {phrase}")

        self.assertEqual(
            dg.classify_trigger("改另一个模块", {"same_target_verified_failures": 2, "different_targets": True})["decision"],
            "SKIP",
        )

    def test_10_resume_from_disk_flags_unclosed_inflight_dispatch(self) -> None:
        """Resuming after thread switch keeps counters and flags partial in-flight work."""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            state = make_baseline(tmp)
            state["targets"][0]["counters"]["consecutive_no_gain_rounds"] = 2
            dg.create_dispatch(state, "D-R03", "T1", "route-1", dg.sha256_text("b3"))

            bpath = tmp / "BASELINE.json"
            bpath.write_text(json.dumps(state, indent=2), encoding="utf-8")

            resumed = dg.resume_from_disk(bpath)
            self.assertTrue(resumed["needs_reverification"])
            self.assertEqual(resumed["in_flight_dispatch"]["status"], "NEEDS_REVERIFICATION")
            self.assertEqual(resumed["state"]["targets"][0]["counters"]["consecutive_no_gain_rounds"], 2)


if __name__ == "__main__":
    unittest.main()
