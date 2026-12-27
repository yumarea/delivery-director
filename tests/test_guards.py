"""Regression tests for handoff, independent evidence and stop decisions."""

import copy
import json
from pathlib import Path
import tempfile
import unittest

from test_delivery_director import deliver, dg, make_baseline, verified_round


def full_check():
    return dict(ran=True, covered_changed_area=True, covered_regression_anchors=True,
                check_level="FULL_ACCEPTANCE", result_status="PASS", covered_scope=["all"])


class GuardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = make_baseline(Path(temp.name))
        self.args = (self.state, "T1", "R1", "candidate.csv", dg.sha256_text("candidate"))
        self.flags = dict(improved_primary=True, regression_detected=False,
                          integrated_for_release=True, mandatory_all_passed=True, goal_met=True)

    def bound_check(self):
        return dict(full_check(), version_sha256=self.args[4], artifact_path=self.args[3],
                    input_sha256=self.state["frozen_b0"]["input_sha256"])

    def test_unacked_delivery_replay_and_mismatch(self):
        def apply(args, ids):
            return dg.apply_round_verdict(*args, **ids, **self.flags, independent_verification=True,
                                          business_check=self.bound_check())

        before = copy.deepcopy(self.state)
        self.assertFalse(apply(self.args, dict(dispatch_id="d", ack_id="a"))["applied"])
        self.assertEqual(self.state, before)
        ids = deliver(*self.args)
        before = copy.deepcopy(self.state)
        for index, wrong in [(2, "R2"), (3, "other.csv"), (4, dg.sha256_text("other"))]:
            args = list(self.args)
            args[index] = wrong
            self.assertFalse(apply(args, ids)["applied"])
            self.assertEqual(self.state, before)
        self.assertTrue(apply(self.args, ids)["applied"])
        before = copy.deepcopy(self.state)
        self.assertFalse(apply(self.args, ids)["applied"])
        self.assertEqual(self.state, before)

    def test_missing_independent_review_and_stale_identity(self):
        ids = deliver(*self.args)
        before = copy.deepcopy(self.state)
        for independent, check in [(False, self.bound_check()), (True, full_check()),
                                   (True, dict(self.bound_check(), version_sha256="old")),
                                   (True, dict(self.bound_check(), input_sha256="other"))]:
            r = dg.apply_round_verdict(*self.args, **ids, **self.flags,
                                       independent_verification=independent, business_check=check)
            self.assertFalse(r["applied"])
            self.assertEqual(self.state, before)

    def test_targeted_or_prior_check_cannot_clear_another_build(self):
        r = verified_round(*self.args, **self.flags, business_check=dict(full_check(), check_level="TARGETED"))
        self.assertNotEqual(r["releasable_status"], "RELEASABLE")
        self.assertIsNone(self.state["releasable_best"])
        verified_round(self.state, "T1", "R2", "v2", dg.sha256_text("2"),
                       **dict(self.flags, goal_met=False), business_check=full_check())
        self.assertEqual(self.state["releasable_best"]["round"], "R2")
        r = verified_round(self.state, "T1", "R3", "v3", dg.sha256_text("3"), **self.flags)
        self.assertNotEqual(r["next_action"], "STOP_GOAL_MET")
        self.assertEqual(self.state["releasable_best"]["round"], "R2")

    def test_multi_target_requires_same_integrated_artifact(self):
        t2 = copy.deepcopy(self.state["targets"][0])
        t2["id"] = "T2"
        self.state["targets"].append(t2)
        for n, tid, v in [(1, "T1", "a"), (2, "T2", "b"), (3, "T1", "b")]:
            r = verified_round(self.state, tid, str(n), v, dg.sha256_text(v),
                               **self.flags, business_check=full_check())
            self.assertEqual(r["next_action"] == "STOP_GOAL_MET", n == 3)
            self.assertEqual(self.state["releasable_best"] is not None, n == 3)

    def test_incomplete_checks_do_not_invent_a_failure_or_success(self):
        for status in ("NOT_RUN", None):
            args = (copy.deepcopy(self.state), *self.args[1:])
            r = verified_round(*args, **dict(self.flags, improved_primary=False),
                               business_check=dict(full_check(), result_status=status))
            self.assertEqual(r["counters"]["consecutive_no_gain_rounds"], 0)
            self.assertEqual(r["next_action"], "RUN_BUSINESS_CHECK")
            self.assertIsNone(args[0]["releasable_best"])

    def test_regression_blocker_and_diagnosis_do_not_promote(self):
        for flags in [dict(regression_detected=True), dict(external_blocker="missing reference"),
                      dict(is_diagnosis_only=True), dict(business_check=dict(full_check(), result_status="FAIL"))]:
            s = copy.deepcopy(self.state)
            options = dict(self.flags, update_worker_base=True, business_check=full_check())
            options.update(flags)
            r = verified_round(s, *self.args[1:], **options)
            self.assertNotEqual(r["next_action"], "STOP_GOAL_MET")
            self.assertEqual(s["worker_base"]["round"], "B0")
            self.assertEqual(s["experimental_best"]["round"], "B0")
            self.assertIsNone(s["releasable_best"])

    def test_timer_exception_and_late_submission(self):
        ids = deliver(*self.args)
        self.state["schedules"] = [{"id": "offline"}, {"id": "second"}]

        def cancel(name):
            if name == "offline":
                raise OSError("offline")
            return True

        result = dg.request_user_stop(self.state, cancel)
        self.assertEqual(result["unclosed_schedules"], ["offline"])
        self.assertEqual(result["cancelled_schedules"], ["second"])
        before = copy.deepcopy(self.state)
        dg.record_isolated_experiment(self.state, "late", "late.csv", "late")
        dg.pivot_route(self.state, "T1", "another")
        dg.apply_round_verdict(*self.args, **self.flags, **ids, independent_verification=True,
                               business_check=full_check())
        self.assertEqual(self.state, before)

    def test_incomplete_evidence_never_advances_pointers(self):
        for check in (dict(full_check(), result_status="NOT_RUN"),
                      dict(full_check(), result_status="FAIL", covered_regression_anchors=False)):
            s = copy.deepcopy(self.state)
            s["targets"][0]["counters"]["consecutive_no_gain_rounds"] = 1
            result = verified_round(s, *self.args[1:], **self.flags, update_worker_base=True, business_check=check)
            self.assertEqual(result["round_result"], "UNVERIFIED")
            self.assertEqual(result["counters"]["consecutive_no_gain_rounds"], 1)
            for role in ("experimental_best", "releasable_best"):
                self.assertEqual(s[role], self.state[role])
            self.assertEqual(s["worker_base"]["round"], "B0")

    def test_reopen_checks_input_across_targets_and_rehashes_release(self):
        root = Path(self.state["frozen_b0"]["input_path"]).parent
        candidate = root / "candidate.csv"
        candidate.write_text("candidate", encoding="utf-8")
        baseline = root / "BASELINE.json"
        second = copy.deepcopy(self.state["targets"][0])
        second["id"] = "T2"
        self.state["targets"].append(second)
        for target in ("T1", "T2"):
            verified_round(self.state, target, target, candidate.name, dg.sha256_file(candidate),
                           **self.flags, business_check=full_check())
        baseline.write_text(json.dumps(self.state), encoding="utf-8")
        state = dg.resume_from_disk(baseline, root)["state"]
        self.assertEqual(dg.evaluate_target_decision(state, "T1"), "STOP_GOAL_MET")
        for value in ("other", None):
            bad = copy.deepcopy(state)
            ev = bad["targets"][1]["last_business_evidence"]
            if value is None:
                del ev["input_sha256"]
            else:
                ev["input_sha256"] = value
            self.assertTrue(dg.validate_baseline_data(bad))
            self.assertNotEqual(dg.evaluate_target_decision(bad, "T1"), "STOP_GOAL_MET")
        candidate.write_text("changed", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Reverify release"):
            dg.resume_from_disk(baseline, root)

    def test_unresolved_baseline_and_midflight_input_change(self):
        unresolved = make_baseline()
        dispatch = dg.create_dispatch(unresolved, "d", "T1", "route-1", dg.sha256_text("brief"))
        self.assertEqual(dispatch["status"], "BLOCKED_UNBOUND_BASELINE")
        ids = deliver(*self.args)
        self.state["frozen_b0"]["input_sha256"] = dg.sha256_text("changed input")
        result = dg.apply_round_verdict(*self.args, **ids, **self.flags, independent_verification=True,
                                        business_check=self.bound_check())
        self.assertFalse(result["applied"])
        self.assertIsNone(self.state["releasable_best"])

    def test_routing_boundaries(self):
        for text, expected in [("你来盯另一个对话里的开发", "EXPLICIT_MODE_B"),
                               ("你来盯这个对话，别另开对话", "EXPLICIT_MODE_A"),
                               ("你来盯这个对话，不要跨工具", "EXPLICIT_MODE_A"),
                               ("颜色你来定，别改坏", "SKIP"),
                               ("帮我点评一下你来盯另一个工具这种监督方式", "SKIP"),
                               ("颜色你来定", "SKIP"), ("Fix the typo, no regressions", "SKIP")]:
            self.assertEqual(dg.classify_trigger(text)["decision"], expected)

    def test_proxy_only_spinning_triggers_tier1_stall_at_3_and_blocks_dispatch(self):
        cand = Path(self.state["frozen_b0"]["input_path"]).parent / "proxy.bin"
        cand.write_text("proxy-only", encoding="utf-8")
        sha = dg.sha256_file(cand)
        for idx in range(1, 4):
            res = verified_round(self.state, "T1", f"R{idx}", str(cand), sha,
                                 improved_primary=True, regression_detected=False, business_check=None)
            self.assertEqual(res["campaign_counters"]["rounds_without_tier1_gain"], idx)
            self.assertEqual(res["next_action"], "STOP_TIER1_STALL" if idx == 3 else "RUN_BUSINESS_CHECK")
        blocked = dg.create_dispatch(self.state, "D-R4", "T1", "route-1", dg.sha256_text("r4"))
        self.assertEqual(blocked["status"], "BLOCKED_STOP_TIER1_STALL")

    def test_healthy_tier1_progress_never_false_stops(self):
        root = Path(self.state["frozen_b0"]["input_path"]).parent
        for idx in range(1, 6):
            cand = root / f"good-{idx}.bin"
            cand.write_text(f"good-{idx}", encoding="utf-8")
            res = verified_round(
                self.state, "T1", f"R{idx}", str(cand), dg.sha256_file(cand),
                improved_primary=True, regression_detected=False,
                business_check=dict(full_check(), check_level="TARGETED"),
            )
            self.assertEqual(res["campaign_counters"]["rounds_without_tier1_gain"], 0)
            self.assertEqual(res["next_action"], "CONTINUE")

    def test_zero_cost_spinning_unverified_diagnosis_and_cancel_blocked(self):
        cand = Path(self.state["frozen_b0"]["input_path"]).parent / "spin.bin"
        cand.write_text("spin", encoding="utf-8")
        sha = dg.sha256_file(cand)

        r1 = verified_round(self.state, "T1", "R1", str(cand), sha,
                            improved_primary=True, regression_detected=False,
                            business_check=dict(full_check(), result_status="NOT_RUN"))
        self.assertEqual(r1["round_result"], "UNVERIFIED")
        self.assertEqual(r1["counters"]["consecutive_no_gain_rounds"], 0)
        self.assertEqual(r1["campaign_counters"]["rounds_without_tier1_gain"], 1)

        r2 = verified_round(self.state, "T1", "R2", str(cand), sha,
                            improved_primary=False, regression_detected=False, is_diagnosis_only=True)
        self.assertEqual(r2["round_result"], "DIAGNOSIS")
        self.assertEqual(r2["campaign_counters"]["rounds_without_tier1_gain"], 2)

        h = dg.sha256_text("d3")
        self.assertEqual(dg.create_dispatch(self.state, "D3", "T1", "route-1", h)["status"], "DISPATCHED")
        self.assertEqual(
            dg.record_ack(self.state, "D3", "ACK3", h, self.state["frozen_b0"]["input_sha256"],
                          self.state["worker_base"]["artifact_path"], self.state["worker_base"]["sha256"])["ack_status"],
            "ACCEPTED",
        )
        dg.close_or_cancel_dispatch(self.state, reason="CANCELLED")
        self.assertEqual(self.state["campaign_counters"]["rounds_without_tier1_gain"], 3)
        self.assertEqual(dg.evaluate_target_decision(self.state, "T1"), "STOP_TIER1_STALL")

    def test_abort_drift_quarantines_late_delivery_and_locks_pointers(self):
        self.state["schedules"] = [{"id": "s1"}, {"id": "s2"}]
        h = dg.sha256_text("d-abort")
        self.assertEqual(dg.create_dispatch(self.state, "D-ABORT", "T1", "route-1", h)["status"], "DISPATCHED")
        self.assertEqual(
            dg.record_ack(self.state, "D-ABORT", "ACK-ABORT", h, self.state["frozen_b0"]["input_sha256"],
                          self.state["worker_base"]["artifact_path"], self.state["worker_base"]["sha256"])["ack_status"],
            "ACCEPTED",
        )
        snap_wb = copy.deepcopy(self.state["worker_base"])
        snap_eb = copy.deepcopy(self.state["experimental_best"])

        aborted = dg.abort_drift(self.state, "macro_premise_invalid", cancel_fn=lambda sid: sid == "s1")
        self.assertTrue(aborted["aborted"])
        self.assertEqual(aborted["cancelled_schedules"], ["s1"])
        self.assertEqual(aborted["unclosed_schedules"], ["s2"])
        self.assertEqual(aborted["campaign_counters"]["rounds_without_tier1_gain"], 1)
        self.assertIsNone(self.state["in_flight_dispatch"])
        self.assertEqual(self.state["worker_base"], snap_wb)
        self.assertEqual(self.state["experimental_best"], snap_eb)

        late = dg.record_delivery(self.state, "D-ABORT", "ACK-ABORT", "R1", "late.bin", dg.sha256_text("late"))
        self.assertEqual(late["delivery_status"], "QUARANTINED_LATE")
        self.assertEqual(len(self.state["quarantined_deliveries"]), 1)

    def test_scope_lock_and_macro_sanity_spec(self):
        extra = copy.deepcopy(self.state["targets"][0])
        extra["id"] = "T2"
        self.assertEqual(dg.add_target(self.state, extra, user_approved=False)["status"], "BLOCKED_SCOPE_LOCKED")
        self.assertEqual(dg.add_target(self.state, extra, user_approved=True)["status"], "ADDED")

        # Declared macro_sanity_spec blocks promotion & counter reset when macro_sanity_passed is False.
        self.state["targets"][0]["tier1_spec"]["macro_sanity_spec"] = {"metric": "total_volume", "max_gap": 0.05}
        self.state["targets"][0]["tier1_spec"]["acceptable_tolerance"] = 0.02
        cand = Path(self.state["frozen_b0"]["input_path"]).parent / "macro-fail.bin"
        cand.write_text("macro-fail", encoding="utf-8")
        res = verified_round(
            self.state, "T1", "R1", str(cand), dg.sha256_file(cand),
            **self.flags,
            within_tolerance=True,
            business_check=dict(full_check(), macro_sanity_passed=False),
        )
        self.assertEqual(res["round_result"], "FAIL")
        self.assertNotEqual(res["next_action"], "STOP_GOAL_MET")
        self.assertNotEqual(res["next_action"], "STOP_PLATEAU")
        self.assertIsNone(self.state["releasable_best"])
        self.assertEqual(res["campaign_counters"]["rounds_without_tier1_gain"], 1)

    def test_resume_rehashes_frozen_b0_and_input_when_release_is_none(self):
        root = Path(self.state["frozen_b0"]["input_path"]).parent
        bpath = root / "BASELINE.json"
        bpath.write_text(json.dumps(self.state), encoding="utf-8")
        self.assertIsNone(self.state["releasable_best"])
        self.assertFalse(dg.resume_from_disk(bpath, root)["needs_reverification"])

        Path(self.state["frozen_b0"]["input_path"]).write_text("tampered-input", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Reverify input"):
            dg.resume_from_disk(bpath, root)

    def test_legacy_v2_baseline_backward_compatible(self):
        legacy = copy.deepcopy(self.state)
        legacy.pop("scope_locked", None)
        legacy.pop("campaign_counters", None)
        legacy["safety_limits"].pop("max_rounds_without_tier1_gain", None)
        legacy["targets"][0]["tier1_spec"].pop("macro_sanity_spec", None)
        self.assertEqual(dg.validate_baseline_data(legacy), [])
        self.assertEqual(dg.evaluate_target_decision(legacy, "T1"), "RUN_BUSINESS_CHECK")
