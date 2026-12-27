#!/usr/bin/env python3
"""Portable reference state machine and trigger classifier for delivery-director."""

import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any, Callable, Dict, List, Optional


VALID_MODES = ("A", "B", "C")
VALID_CAMPAIGN_STATUSES = ("ACTIVE", "STOPPED_BY_USER")
VALID_TARGET_STATUSES = (
    "ACTIVE",
    "PAUSED_TIER1_STALL",
    "PAUSED_STALL",
    "PAUSED_BLOCKED",
    "COMPLETED",
    "PLATEAU_STOPPED",
    "STOPPED_BY_USER",
)
VALID_BUSINESS_RESULTS = ("NOT_RUN", "PASS", "FAIL")
VALID_CHECK_LEVELS = ("TARGETED", "FULL_ACCEPTANCE")
VALID_DISPATCH_PURPOSES = ("PRIMARY", "TIER1_MEASUREMENT")
DEFAULT_MAX_ROUNDS_WITHOUT_TIER1_GAIN = 3
ACTIVE_DISPATCH_STATUSES = (
    "DISPATCHED",
    "ACCEPTED",
    "ACK_MISMATCH",
    "DELIVERED",
    "NEEDS_REVERIFICATION",
)


def sha256_text(text: str) -> str:
    """Return the hex SHA-256 digest of a UTF-8 string."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    """Return the hex SHA-256 digest of a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_baseline_data(data: Dict[str, Any]) -> List[str]:
    """Validate schema_version 2 baseline structure and return any error strings."""
    errors: List[str] = []
    if data.get("schema_version") != 2:
        errors.append("schema_version must equal 2")
    if data.get("active_mode") not in VALID_MODES:
        errors.append(f"active_mode must be one of {VALID_MODES}")
    if data.get("campaign_status") not in VALID_CAMPAIGN_STATUSES:
        errors.append(f"campaign_status must be one of {VALID_CAMPAIGN_STATUSES}")
    if "scope_locked" in data and type(data.get("scope_locked")) is not bool:
        errors.append("scope_locked must be a boolean")

    campaign_counters = data.get("campaign_counters")
    if campaign_counters is not None:
        if not isinstance(campaign_counters, dict):
            errors.append("campaign_counters must be an object")
        else:
            t1_stall = campaign_counters.get("rounds_without_tier1_gain", 0)
            if type(t1_stall) is not int or t1_stall < 0:
                errors.append("campaign_counters.rounds_without_tier1_gain must be a non-negative int")

    frozen = data.get("frozen_b0")
    if not isinstance(frozen, dict):
        errors.append("frozen_b0 must be an object")
    else:
        for key in ("version", "artifact_path", "sha256", "input_path", "input_sha256"):
            if not frozen.get(key):
                errors.append(f"frozen_b0.{key} is required")

    worker_base = data.get("worker_base")
    if not isinstance(worker_base, dict):
        errors.append("worker_base must be an object")
    else:
        for key in ("round", "artifact_path", "sha256"):
            if not worker_base.get(key):
                errors.append(f"worker_base.{key} is required")
        if "acknowledged_dispatch_id" not in worker_base:
            errors.append("worker_base.acknowledged_dispatch_id key is required")

    exp_best = data.get("experimental_best")
    if not isinstance(exp_best, dict):
        errors.append("experimental_best must be an object")
    else:
        for key in ("round", "artifact_path", "sha256", "source"):
            if not exp_best.get(key):
                errors.append(f"experimental_best.{key} is required")

    rel_best = data.get("releasable_best")
    if rel_best is not None:
        if not isinstance(rel_best, dict):
            errors.append("releasable_best must be null or an object")
        else:
            for key in ("round", "artifact_path", "sha256"):
                if not rel_best.get(key):
                    errors.append(f"releasable_best.{key} is required")

    targets = data.get("targets")
    if not isinstance(targets, list) or not targets:
        errors.append("targets must be a nonempty list")
    else:
        seen_ids = set()
        for idx, target in enumerate(targets):
            if not isinstance(target, dict):
                errors.append(f"targets[{idx}] must be an object")
                continue
            tid = target.get("id")
            if not tid or tid in seen_ids:
                errors.append(f"targets[{idx}].id must be nonempty and unique")
            seen_ids.add(tid)
            if target.get("status") not in VALID_TARGET_STATUSES:
                errors.append(f"targets[{idx}].status invalid")
            if not isinstance(target.get("mandatory_criteria"), list):
                errors.append(f"targets[{idx}].mandatory_criteria must be a list")
            tier1 = target.get("tier1_spec")
            if not isinstance(tier1, dict) or not tier1.get("sample_scope") or not tier1.get("denominator"):
                errors.append(f"targets[{idx}].tier1_spec requires sample_scope and denominator")
            evidence = target.get("last_business_evidence")
            if not isinstance(evidence, dict) or evidence.get("result_status") not in VALID_BUSINESS_RESULTS:
                errors.append(
                    f"targets[{idx}].last_business_evidence.result_status must be one of {VALID_BUSINESS_RESULTS}"
                )
            elif evidence.get("check_level") is not None and evidence.get("check_level") not in VALID_CHECK_LEVELS:
                errors.append(
                    f"targets[{idx}].last_business_evidence.check_level must be one of {VALID_CHECK_LEVELS}"
                )
            if (isinstance(evidence, dict) and evidence.get("check_level") == "FULL_ACCEPTANCE"
                    and evidence.get("result_status") == "PASS" and isinstance(frozen, dict)
                    and evidence.get("input_sha256") != frozen.get("input_sha256")):
                errors.append(f"targets[{idx}].last_business_evidence.input_sha256 must match frozen_b0")
            counters = target.get("counters")
            if not isinstance(counters, dict):
                errors.append(f"targets[{idx}].counters must be an object")
            else:
                for ckey in (
                    "rounds_since_business_check",
                    "consecutive_no_gain_rounds",
                    "route_fail_rounds",
                    "inherited_prior_failures",
                    "pending_diagnosis_rounds",
                ):
                    if not isinstance(counters.get(ckey), int) or counters.get(ckey) < 0:
                        errors.append(f"targets[{idx}].counters.{ckey} must be a non-negative int")

    limits = data.get("safety_limits")
    if not isinstance(limits, dict):
        errors.append("safety_limits must be an object")
    else:
        for lkey in (
            "min_free_disk_gib",
            "max_rounds_without_business_check",
            "same_route_fail_limit",
            "cross_route_no_gain_limit",
            "plateau_no_gain_rounds",
        ):
            val = limits.get(lkey)
            if not isinstance(val, int) or val <= 0:
                errors.append(f"safety_limits.{lkey} must be a positive int")
        if "max_rounds_without_tier1_gain" in limits:
            t1_lim = limits.get("max_rounds_without_tier1_gain")
            if type(t1_lim) is not int or t1_lim <= 0:
                errors.append("safety_limits.max_rounds_without_tier1_gain must be a positive int")

    return errors


def _get_target(state: Dict[str, Any], target_id: str) -> Dict[str, Any]:
    """Return the target dict matching target_id or raise KeyError."""
    for target in state.get("targets", []):
        if target.get("id") == target_id:
            return target
    raise KeyError(f"Unknown target_id: {target_id}")


def _get_campaign_counters(state: Dict[str, Any]) -> Dict[str, int]:
    """Return mutable campaign_counters, initializing safe defaults for legacy v2 baselines."""
    counters = state.setdefault("campaign_counters", {"rounds_without_tier1_gain": 0})
    counters.setdefault("rounds_without_tier1_gain", 0)
    return counters


def _get_tier1_stall_limit(state: Dict[str, Any]) -> int:
    """Return campaign Tier-1 stagnation cap, defaulting to 3 for legacy v2 baselines."""
    return state["safety_limits"].get(
        "max_rounds_without_tier1_gain",
        DEFAULT_MAX_ROUNDS_WITHOUT_TIER1_GAIN,
    )


def add_target(
    state: Dict[str, Any],
    target_obj: Dict[str, Any],
    user_approved: bool = False,
) -> Dict[str, Any]:
    """Add a new target only when scope is unlocked or explicit owner approval is provided."""
    if state.get("scope_locked", True) is True and not user_approved:
        return {"status": "BLOCKED_SCOPE_LOCKED", "added": False}
    if not isinstance(target_obj, dict) or not target_obj.get("id"):
        return {"status": "REJECTED_INVALID_TARGET", "added": False}
    tid = target_obj["id"]
    if any(t.get("id") == tid for t in state.get("targets", [])):
        return {"status": "REJECTED_DUPLICATE_TARGET", "added": False}

    probe = copy.deepcopy(state)
    probe["targets"].append(copy.deepcopy(target_obj))
    errors = validate_baseline_data(probe)
    if errors:
        return {"status": "REJECTED_INVALID_TARGET", "added": False, "errors": errors}

    state["targets"].append(copy.deepcopy(target_obj))
    return {"status": "ADDED", "added": True, "target_id": tid}


def _valid_digest(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-fA-F]{64}", value) is not None


def create_dispatch(
    state: Dict[str, Any],
    dispatch_id: str,
    target_id: str,
    route_id: str,
    brief_sha256: str,
    require_repro: bool = False,
    dispatch_purpose: str = "PRIMARY",
) -> Dict[str, Any]:
    """Create a tracked dispatch while blocking stopped campaigns or active collisions."""
    if state.get("campaign_status") == "STOPPED_BY_USER":
        return {"status": "BLOCKED_USER_STOP", "dispatch": None}

    if dispatch_purpose not in VALID_DISPATCH_PURPOSES:
        return {"status": "REJECTED_INVALID_PURPOSE", "dispatch": None}

    if not all(_valid_digest(d) for d in (
        state["frozen_b0"]["sha256"], state["frozen_b0"]["input_sha256"], state["worker_base"]["sha256"]
    )):
        return {"status": "BLOCKED_UNBOUND_BASELINE", "dispatch": None}

    if not dispatch_id or not route_id or not _valid_digest(brief_sha256):
        return {"status": "REJECTED_INVALID_DISPATCH", "dispatch": None}

    inflight = state.get("in_flight_dispatch")
    if inflight and inflight.get("status") in ACTIVE_DISPATCH_STATUSES:
        return {"status": "BLOCKED_IN_FLIGHT_EXISTS", "dispatch": inflight}

    if (
        dispatch_id in state.get("consumed_dispatch_ids", [])
        or dispatch_id in state.get("issued_dispatch_ids", [])
    ):
        return {"status": "REJECTED_DUPLICATE_DISPATCH", "dispatch": None}

    target = _get_target(state, target_id)
    decision = evaluate_target_decision(state, target_id)
    if decision.startswith("STOP_"):
        return {"status": f"BLOCKED_{decision}", "dispatch": None}

    if target.get("status") != "ACTIVE":
        return {"status": "BLOCKED_TARGET_NOT_ACTIVE", "dispatch": None}

    if target.get("active_route") and route_id != target.get("active_route"):
        return {"status": "REJECTED_ROUTE_MISMATCH", "dispatch": None}

    dispatch = {
        "dispatch_id": dispatch_id,
        "target_id": target_id,
        "route_id": route_id,
        "purpose": dispatch_purpose,
        "brief_sha256": brief_sha256,
        "expected_input_sha256": state["frozen_b0"]["input_sha256"],
        "expected_base_path": state["worker_base"]["artifact_path"],
        "expected_base_sha256": state["worker_base"]["sha256"],
        "require_repro": bool(require_repro),
        "status": "DISPATCHED",
        "ack_id": None,
        "pending_delivery": None,
    }
    state["in_flight_dispatch"] = dispatch
    state.setdefault("issued_dispatch_ids", []).append(dispatch_id)
    return {"status": "DISPATCHED", "dispatch": dispatch}


def record_ack(
    state: Dict[str, Any],
    dispatch_id: str,
    ack_id: str,
    brief_sha256: str,
    input_sha256: str,
    base_path: str,
    base_sha256: str,
    reproduced_metrics: Optional[Any] = None,
) -> Dict[str, Any]:
    """Verify pre-work acknowledgement against bound task, input, and worker_base."""
    if state.get("campaign_status") == "STOPPED_BY_USER":
        return {"ack_status": "REJECTED_USER_STOP", "mismatches": ["campaign_stopped"]}

    inflight = state.get("in_flight_dispatch")
    if not inflight or not dispatch_id or inflight.get("dispatch_id") != dispatch_id:
        return {"ack_status": "ACK_MISMATCH", "mismatches": ["unknown_dispatch_id"]}

    inflight_status = inflight.get("status")
    if inflight_status == "NEEDS_REVERIFICATION":
        return {"ack_status": "REJECTED_NEEDS_REVERIFICATION", "mismatches": ["needs_reverification"]}
    if inflight_status in ("ACCEPTED", "DELIVERED") or inflight.get("ack_id") is not None:
        return {"ack_status": "REJECTED_ALREADY_ACCEPTED", "mismatches": ["ack_already_accepted"]}
    if inflight_status not in ("DISPATCHED", "ACK_MISMATCH"):
        return {"ack_status": "REJECTED_STALE_DISPATCH", "mismatches": ["dispatch_not_open"]}

    if not ack_id or not isinstance(ack_id, str) or not ack_id.strip():
        return {"ack_status": "ACK_MISMATCH", "mismatches": ["missing_ack_id"]}

    if ack_id in state.get("consumed_ack_ids", []) or ack_id in state.get("accepted_ack_ids", []):
        return {"ack_status": "REJECTED_DUPLICATE_ACK", "mismatches": ["duplicate_ack_id"]}

    mismatches: List[str] = []
    if brief_sha256 != inflight.get("brief_sha256"):
        mismatches.append("brief_sha256")
    if input_sha256 != inflight.get("expected_input_sha256"):
        mismatches.append("input_sha256")
    if base_path != inflight.get("expected_base_path") or base_sha256 != inflight.get("expected_base_sha256"):
        mismatches.append("worker_base")
    if inflight.get("require_repro") and not reproduced_metrics:
        mismatches.append("missing_reproduced_starting_metrics")

    if mismatches:
        inflight["status"] = "ACK_MISMATCH"
        return {"ack_status": "ACK_MISMATCH", "mismatches": mismatches}

    inflight["status"] = "ACCEPTED"
    inflight["ack_id"] = ack_id
    state.setdefault("accepted_ack_ids", []).append(ack_id)
    state["worker_base"]["acknowledged_dispatch_id"] = dispatch_id
    return {"ack_status": "ACCEPTED", "mismatches": []}


def close_or_cancel_dispatch(
    state: Dict[str, Any],
    reason: str = "CANCELLED",
    count_against_budget: bool = True,
) -> None:
    """Clear an unclosed or mismatched dispatch; charge accepted cancels to Tier-1 stall budget."""
    inflight = state.get("in_flight_dispatch")
    if inflight:
        started = inflight.get("status") in ("ACCEPTED", "DELIVERED") or (
            inflight.get("status") == "NEEDS_REVERIFICATION" and inflight.get("ack_id") is not None
        )
        if started:
            did = inflight.get("dispatch_id")
            if did and did not in state.get("consumed_dispatch_ids", []):
                state.setdefault("consumed_dispatch_ids", []).append(did)
            aid = inflight.get("ack_id")
            if aid and aid not in state.get("consumed_ack_ids", []):
                state.setdefault("consumed_ack_ids", []).append(aid)
            if count_against_budget:
                _get_campaign_counters(state)["rounds_without_tier1_gain"] += 1
        inflight["status"] = reason
    state["in_flight_dispatch"] = None


def abort_drift(
    state: Dict[str, Any],
    reason: str,
    cancel_fn: Optional[Callable[[str], bool]] = None,
) -> Dict[str, Any]:
    """Interrupt a drifting in-flight dispatch with STOP_USER-grade quarantine and budget charge."""
    inflight = state.get("in_flight_dispatch")
    if not inflight or inflight.get("status") not in ACTIVE_DISPATCH_STATUSES:
        return {
            "status": "NO_ACTIVE_DISPATCH",
            "aborted": False,
            "cancelled_schedules": [],
            "unclosed_schedules": [],
            "cancel_errors": {},
        }

    target_id = inflight.get("target_id")
    did = inflight.get("dispatch_id")
    aid = inflight.get("ack_id")
    inflight["status"] = "ABORTED_DRIFT"
    inflight["abort_reason"] = reason
    if did and did not in state.get("consumed_dispatch_ids", []):
        state.setdefault("consumed_dispatch_ids", []).append(did)
    if aid and aid not in state.get("consumed_ack_ids", []):
        state.setdefault("consumed_ack_ids", []).append(aid)
    state["in_flight_dispatch"] = None

    campaign_counters = _get_campaign_counters(state)
    campaign_counters["rounds_without_tier1_gain"] += 1

    sched_res = (
        _cancel_schedules(state, cancel_fn)
        if cancel_fn is not None
        else {"cancelled_schedules": [], "unclosed_schedules": [], "cancel_errors": {}}
    )
    next_action = evaluate_target_decision(state, target_id) if target_id else "CONTINUE"
    if target_id and next_action == "STOP_TIER1_STALL":
        _get_target(state, target_id)["status"] = "PAUSED_TIER1_STALL"

    return {
        "status": "ABORTED_DRIFT",
        "aborted": True,
        "reason": reason,
        "next_action": next_action,
        "campaign_counters": dict(campaign_counters),
        **sched_res,
    }


def record_poll_or_chat(state: Dict[str, Any], note: str) -> Dict[str, Any]:
    """Record polling or chat without incrementing R&D round or failure counters."""
    events = state.setdefault("observation_log", [])
    events.append(note)
    return {"recorded": True, "note": note}


def record_isolated_experiment(
    state: Dict[str, Any],
    round_id: str,
    artifact_path: str,
    artifact_sha256: str,
    source: str = "isolated_combination",
) -> Dict[str, Any]:
    """Update experimental_best only; never rewrite worker_base or releasable_best."""
    if state.get("campaign_status") == "STOPPED_BY_USER":
        return {
            "status": "BLOCKED_USER_STOP",
            "updated": False,
            "experimental_best": copy.deepcopy(state["experimental_best"]),
        }
    if not round_id or not artifact_path or not _valid_digest(artifact_sha256):
        return {
            "status": "REJECTED_INVALID_EXPERIMENT",
            "updated": False,
            "experimental_best": copy.deepcopy(state["experimental_best"]),
        }

    state["experimental_best"] = {
        "round": round_id,
        "artifact_path": artifact_path,
        "sha256": artifact_sha256,
        "source": source,
    }
    return {"status": "RECORDED", "updated": True, **dict(state["experimental_best"])}


def record_delivery(
    state: Dict[str, Any],
    dispatch_id: str,
    ack_id: Optional[str],
    round_id: str,
    artifact_path: str,
    artifact_sha256: str,
) -> Dict[str, Any]:
    """Validate delivery against campaign status and accepted ack; bind pending delivery or quarantine."""
    if not dispatch_id or not round_id or not artifact_path or not _valid_digest(artifact_sha256):
        return {"delivery_status": "REJECTED_INVALID_DELIVERY", "entry": None}

    if state.get("campaign_status") == "STOPPED_BY_USER":
        entry = {
            "round": round_id,
            "dispatch_id": dispatch_id,
            "ack_id": ack_id,
            "artifact_path": artifact_path,
            "sha256": artifact_sha256,
            "reason": "STOPPED_BY_USER",
        }
        state.setdefault("quarantined_deliveries", []).append(entry)
        return {"delivery_status": "QUARANTINED_LATE", "entry": entry}

    inflight = state.get("in_flight_dispatch")
    if not inflight or inflight.get("dispatch_id") != dispatch_id:
        if dispatch_id in state.get("consumed_dispatch_ids", []):
            entry = {
                "round": round_id,
                "dispatch_id": dispatch_id,
                "ack_id": ack_id,
                "artifact_path": artifact_path,
                "sha256": artifact_sha256,
                "reason": "REPLAYED_OR_CONSUMED_DISPATCH",
            }
            state.setdefault("quarantined_deliveries", []).append(entry)
            return {"delivery_status": "QUARANTINED_LATE", "entry": entry}
        if ack_id:
            entry = {
                "round": round_id,
                "dispatch_id": dispatch_id,
                "ack_id": ack_id,
                "artifact_path": artifact_path,
                "sha256": artifact_sha256,
                "reason": "STALE_OR_CLOSED_DISPATCH",
            }
            state.setdefault("quarantined_deliveries", []).append(entry)
            return {"delivery_status": "QUARANTINED_LATE", "entry": entry}
        return {"delivery_status": "UNACKED", "entry": None}

    inflight_status = inflight.get("status")
    if inflight_status == "NEEDS_REVERIFICATION":
        return {"delivery_status": "REJECTED_NEEDS_REVERIFICATION", "entry": None}
    if inflight_status == "DELIVERED":
        return {"delivery_status": "REJECTED_DUPLICATE_DELIVERY", "entry": None}
    if inflight_status == "CANCELLED_BY_USER":
        entry = {
            "round": round_id,
            "dispatch_id": dispatch_id,
            "ack_id": ack_id,
            "artifact_path": artifact_path,
            "sha256": artifact_sha256,
            "reason": "CANCELLED_BY_USER",
        }
        state.setdefault("quarantined_deliveries", []).append(entry)
        return {"delivery_status": "QUARANTINED_LATE", "entry": entry}
    if inflight_status != "ACCEPTED" or not ack_id or inflight.get("ack_id") != ack_id:
        return {"delivery_status": "UNACKED", "entry": None}

    pending = {
        "dispatch_id": dispatch_id,
        "ack_id": ack_id,
        "target_id": inflight["target_id"],
        "round": round_id,
        "artifact_path": artifact_path,
        "sha256": artifact_sha256,
    }
    inflight["status"] = "DELIVERED"
    inflight["pending_delivery"] = pending

    return {
        "delivery_status": "ACCEPTED_FOR_REPLAY",
        "round": round_id,
        "dispatch_id": dispatch_id,
        "ack_id": ack_id,
        "target_id": inflight["target_id"],
        "artifact_path": artifact_path,
        "sha256": artifact_sha256,
    }


def _is_business_evidence_stale(state: Dict[str, Any], target: Dict[str, Any]) -> bool:
    """Return True when Tier 1 business evidence is NOT_RUN or past freshness cadence."""
    evidence = target.get("last_business_evidence") or {}
    counters = target["counters"]
    limits = state["safety_limits"]
    return (
        evidence.get("result_status") not in ("PASS", "FAIL")
        or (("input_sha256" in evidence or evidence.get("check_level") == "FULL_ACCEPTANCE")
            and evidence.get("input_sha256") != state["frozen_b0"]["input_sha256"])
        or counters["rounds_since_business_check"] >= limits["max_rounds_without_business_check"]
    )


def _target_has_full_tier1_pass(
    state: Dict[str, Any],
    target: Dict[str, Any],
    expected_path: Optional[str] = None,
    expected_sha256: Optional[str] = None,
    require_goal_met: bool = False,
) -> bool:
    """Verify target has explicit, independently verified full Tier 1 PASS on an integrated build."""
    if target.get("external_blocker"):
        return False
    if target.get("mandatory_all_passed") is not True:
        return False
    if target.get("regression_detected") is not False:
        return False
    if require_goal_met and target.get("goal_met") is not True:
        return False

    ev = target.get("last_business_evidence") or {}
    if ev.get("input_sha256") != state["frozen_b0"]["input_sha256"] or _is_business_evidence_stale(state, target):
        return False
    if target.get("status") not in ("ACTIVE", "COMPLETED"):
        return False
    if ev.get("result_status") != "PASS":
        return False
    if ev.get("check_level") != "FULL_ACCEPTANCE":
        return False
    if ev.get("independent_verification") is not True:
        return False
    if ev.get("covered_changed_area") is not True or ev.get("covered_regression_anchors") is not True:
        return False
    if ev.get("integrated_for_release") is not True:
        return False
    if target["tier1_spec"].get("macro_sanity_spec") is not None and ev.get("macro_sanity_passed") is not True:
        return False

    ev_path = ev.get("artifact_path")
    ev_sha = ev.get("version_sha256")
    if not all(_valid_digest(d) for d in (ev_sha, ev.get("input_sha256"), state["frozen_b0"]["sha256"])):
        return False
    if not ev_path:
        return False
    if expected_path is not None and ev_path != expected_path:
        return False
    if expected_sha256 is not None and ev_sha != expected_sha256:
        return False
    return True


def _all_required_targets_ready(
    state: Dict[str, Any],
    expected_path: str,
    expected_sha256: str,
    require_goal_met: bool = False,
) -> bool:
    """Return True iff every required target has full Tier 1 PASS on the exact same build."""
    required_targets = [t for t in state.get("targets", []) if t.get("required", True)]
    if not required_targets:
        return False
    return all(
        _target_has_full_tier1_pass(
            state, t,
            expected_path=expected_path,
            expected_sha256=expected_sha256,
            require_goal_met=require_goal_met,
        )
        for t in required_targets
    )


def evaluate_target_decision(state: Dict[str, Any], target_id: str) -> str:
    """Evaluate the 8-level top-down stop and action priority for a target."""
    if state.get("campaign_status") == "STOPPED_BY_USER":
        return "STOP_USER"

    target = _get_target(state, target_id)
    if target.get("status") == "PAUSED_TIER1_STALL":
        return "STOP_TIER1_STALL"
    if target.get("status") == "PAUSED_STALL":
        return "STOP_STALL"
    if target.get("status") == "PAUSED_BLOCKED":
        return "STOP_BLOCKED"
    counters = target["counters"]
    limits = state["safety_limits"]
    evidence = target.get("last_business_evidence") or {}
    tolerance = target["tier1_spec"].get("acceptable_tolerance")

    if target.get("external_blocker"):
        return "STOP_BLOCKED"

    # Priority 3: STOP_GOAL_MET requires explicit full Tier 1 PASS + independent verification
    # + mandatory pass + no regression/blocker across all required targets on the same build.
    release = state.get("releasable_best") or {}
    ev_path = evidence.get("artifact_path")
    ev_sha = evidence.get("version_sha256")
    if (
        ev_path
        and ev_sha
        and release.get("artifact_path") == ev_path and release.get("sha256") == ev_sha
        and _target_has_full_tier1_pass(state, target, expected_path=ev_path, expected_sha256=ev_sha, require_goal_met=True)
        and _all_required_targets_ready(state, expected_path=ev_path, expected_sha256=ev_sha, require_goal_met=True)
    ):
        return "STOP_GOAL_MET"

    if target.get("status") == "COMPLETED":
        return "RUN_BUSINESS_CHECK"

    # Priority 4: STOP_PLATEAU requires fresh Tier 1 PASS (never NOT_RUN/FAIL/stale),
    # defined tolerance, within_tolerance, mandatory_all_passed, macro sanity (if declared), and plateau tail rounds.
    macro_required = target["tier1_spec"].get("macro_sanity_spec") is not None
    if (
        evidence.get("result_status") == "PASS"
        and not _is_business_evidence_stale(state, target)
        and tolerance is not None
        and target.get("within_tolerance") is True
        and target.get("mandatory_all_passed") is True
        and target.get("regression_detected") is not True
        and (not macro_required or evidence.get("macro_sanity_passed") is True)
        and counters["consecutive_no_gain_rounds"] >= limits["plateau_no_gain_rounds"]
    ):
        return "STOP_PLATEAU"

    # Priority 5: Campaign Tier-1 stagnation cap stops proxy/unverified spinning for human check-in.
    if _get_campaign_counters(state)["rounds_without_tier1_gain"] >= _get_tier1_stall_limit(state):
        return "STOP_TIER1_STALL"

    # Priority 6: Cross-route stall limit is strictly checked BEFORE business check & pivot.
    if counters["consecutive_no_gain_rounds"] >= limits["cross_route_no_gain_limit"]:
        return "STOP_STALL"

    # Priority 7: Keep fresh business evidence BEFORE pivoting when stale or NOT_RUN.
    # Missing acceptable_tolerance never triggers RUN_BUSINESS_CHECK by itself.
    if _is_business_evidence_stale(state, target):
        return "RUN_BUSINESS_CHECK"

    # Priority 8: Single-route pivot only when Tier 1 evidence is fresh and stall has not fired.
    if counters["route_fail_rounds"] >= limits["same_route_fail_limit"]:
        return "PIVOT"

    return "CONTINUE"


def pivot_route(state: Dict[str, Any], target_id: str, new_route: str) -> Dict[str, Any]:
    """Switch active_route for a target while preserving cross-route and business counters."""
    target = _get_target(state, target_id)
    if state.get("campaign_status") == "STOPPED_BY_USER":
        return {
            "status": "BLOCKED_USER_STOP",
            "pivoted": False,
            "active_route": target.get("active_route"),
            "counters": dict(target["counters"]),
        }
    if target.get("status") != "ACTIVE":
        return {
            "status": "BLOCKED_TARGET_NOT_ACTIVE",
            "pivoted": False,
            "active_route": target.get("active_route"),
            "counters": dict(target["counters"]),
        }

    inflight = state.get("in_flight_dispatch")
    if inflight and inflight.get("status") in ACTIVE_DISPATCH_STATUSES:
        if inflight.get("status") == "NEEDS_REVERIFICATION":
            return {
                "status": "REJECTED_NEEDS_REVERIFICATION",
                "pivoted": False,
                "active_route": target.get("active_route"),
                "counters": dict(target["counters"]),
            }
        if inflight.get("target_id") == target_id:
            return {
                "status": "REJECTED_IN_FLIGHT_EXISTS",
                "pivoted": False,
                "active_route": target.get("active_route"),
                "counters": dict(target["counters"]),
            }

    if evaluate_target_decision(state, target_id).startswith("STOP_"):
        return {"status": "BLOCKED_STOP_DECISION", "pivoted": False}
    if _is_business_evidence_stale(state, target):
        return {
            "status": "BLOCKED_STALE_BUSINESS_EVIDENCE",
            "pivoted": False,
            "active_route": target.get("active_route"),
            "counters": dict(target["counters"]),
        }

    if not new_route or not isinstance(new_route, str) or not new_route.strip():
        return {
            "status": "REJECTED_INVALID_ROUTE",
            "pivoted": False,
            "active_route": target.get("active_route"),
            "counters": dict(target["counters"]),
        }
    if new_route == target.get("active_route"):
        return {
            "status": "REJECTED_SAME_ROUTE",
            "pivoted": False,
            "active_route": target.get("active_route"),
            "counters": dict(target["counters"]),
        }

    target["active_route"] = new_route
    target["counters"]["route_fail_rounds"] = 0
    return {
        "status": "PIVOTED",
        "pivoted": True,
        "active_route": new_route,
        "counters": dict(target["counters"]),
    }


def apply_round_verdict(
    state: Dict[str, Any],
    target_id: str,
    round_id: str,
    candidate_path: str,
    candidate_sha256: str,
    improved_primary: bool,
    regression_detected: bool,
    dispatch_id: Optional[str] = None,
    ack_id: Optional[str] = None,
    independent_verification: bool = False,
    is_diagnosis_only: bool = False,
    business_check: Optional[Dict[str, Any]] = None,
    external_blocker: Optional[str] = None,
    mandatory_all_passed: bool = False,
    within_tolerance: bool = False,
    integrated_for_release: bool = False,
    goal_met: bool = False,
    update_worker_base: bool = False,
    tier1_improved: Optional[bool] = None,
) -> Dict[str, Any]:
    """Apply an independently replayed round verdict bound to a single delivered dispatch."""
    target = _get_target(state, target_id)

    def _reject(
        status: str,
        next_action: Optional[str] = None,
        mismatches: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        res: Dict[str, Any] = {
            "verdict_status": status,
            "applied": False,
            "round_result": "REJECTED",
            "next_action": next_action or evaluate_target_decision(state, target_id),
            "releasable_status": "NOT_RELEASABLE",
            "counters": dict(target["counters"]),
        }
        if mismatches is not None:
            res["mismatches"] = mismatches
        return res

    if state.get("campaign_status") == "STOPPED_BY_USER":
        return _reject("REJECTED_USER_STOP", next_action="STOP_USER")

    if target.get("status") != "ACTIVE":
        return _reject("REJECTED_TARGET_NOT_ACTIVE")

    missing_fields = [
        name
        for name, val in (
            ("dispatch_id", dispatch_id),
            ("ack_id", ack_id),
            ("round_id", round_id),
            ("candidate_path", candidate_path),
            ("candidate_sha256", candidate_sha256),
        )
        if not val
    ]
    if missing_fields:
        return _reject("REJECTED_MISSING_BINDING", mismatches=missing_fields)

    if dispatch_id in state.get("consumed_dispatch_ids", []) or ack_id in state.get("consumed_ack_ids", []):
        return _reject("REJECTED_REPLAYED_VERDICT")

    inflight = state.get("in_flight_dispatch")
    if not inflight:
        return _reject("REJECTED_NO_PENDING_DELIVERY")

    inflight_status = inflight.get("status")
    if inflight_status == "NEEDS_REVERIFICATION":
        return _reject("REJECTED_NEEDS_REVERIFICATION")
    if inflight_status in ("DISPATCHED", "ACK_MISMATCH"):
        return _reject("REJECTED_UNACKED")
    if inflight_status == "ACCEPTED":
        return _reject("REJECTED_NO_PENDING_DELIVERY")
    if inflight_status != "DELIVERED":
        return _reject("REJECTED_STALE_DISPATCH")

    pending = inflight.get("pending_delivery")
    if not isinstance(pending, dict):
        return _reject("REJECTED_NO_PENDING_DELIVERY")

    mismatches: List[str] = []
    if inflight.get("dispatch_id") != dispatch_id or pending.get("dispatch_id") != dispatch_id:
        mismatches.append("dispatch_id")
    if inflight.get("ack_id") != ack_id or pending.get("ack_id") != ack_id:
        mismatches.append("ack_id")
    if inflight.get("target_id") != target_id or pending.get("target_id") != target_id:
        mismatches.append("target_id")
    if inflight.get("expected_input_sha256") != state["frozen_b0"]["input_sha256"]:
        mismatches.append("input_sha256")
    if (inflight.get("expected_base_sha256") != state["worker_base"]["sha256"]
            or inflight.get("expected_base_path") != state["worker_base"]["artifact_path"]):
        mismatches.append("worker_base")
    if pending.get("round") != round_id:
        mismatches.append("round_id")
    if pending.get("artifact_path") != candidate_path:
        mismatches.append("candidate_path")
    if pending.get("sha256") != candidate_sha256:
        mismatches.append("candidate_sha256")
    if mismatches:
        return _reject("REJECTED_DELIVERY_MISMATCH", mismatches=mismatches)

    if any(type(flag) is not bool for flag in (
        improved_primary, regression_detected, is_diagnosis_only, mandatory_all_passed,
        within_tolerance, integrated_for_release, goal_met, update_worker_base,
    )) or (tier1_improved is not None and type(tier1_improved) is not bool):
        return _reject("REJECTED_INVALID_FLAGS")
    # Leave the pending delivery intact until an independent result is available.
    if independent_verification is not True or (
        isinstance(business_check, dict) and business_check.get("independent_verification", True) is not True
    ):
        return _reject("REJECTED_NEEDS_REVERIFICATION", next_action="RUN_BUSINESS_CHECK")
    if isinstance(business_check, dict):
        for key, expected in (("version_sha256", candidate_sha256), ("artifact_path", candidate_path),
                              ("input_sha256", state["frozen_b0"]["input_sha256"])):
            full = business_check.get("check_level") == "FULL_ACCEPTANCE" or business_check.get("full_acceptance") is True
            if (full or key in business_check) and business_check.get(key) != expected:
                return _reject("REJECTED_EVIDENCE_MISMATCH", mismatches=[key])

    # Consume this delivered dispatch exactly once.
    state.setdefault("consumed_dispatch_ids", []).append(dispatch_id)
    state.setdefault("consumed_ack_ids", []).append(ack_id)
    inflight["status"] = "VERDICT_APPLIED"
    state["in_flight_dispatch"] = None

    counters = target["counters"]
    check_independent = independent_verification is True

    current_candidate_full_pass = False
    business_check_refreshed = False

    # Business evidence refreshes ONLY on explicit PASS/FAIL with changed area + anchors + independent verification.
    # Never default result_status to PASS; NOT_RUN is unknown, never zero.
    if (not is_diagnosis_only and not external_blocker and isinstance(business_check, dict)
            and business_check.get("ran") is True):
        raw_status = business_check.get("result_status")
        covered_changed = business_check.get("covered_changed_area") is True
        covered_anchors = business_check.get("covered_regression_anchors") is True
        check_level = business_check.get("check_level")
        if check_level is None:
            check_level = "FULL_ACCEPTANCE" if business_check.get("full_acceptance") is True else "TARGETED"
        if check_level not in VALID_CHECK_LEVELS:
            check_level = None

        if (
            raw_status in ("PASS", "FAIL")
            and covered_changed
            and covered_anchors
            and check_independent
            and check_level is not None
        ):
            ev_record: Dict[str, Any] = {
                "round": round_id,
                "artifact_path": candidate_path,
                "version_sha256": candidate_sha256,
                "input_sha256": state["frozen_b0"]["input_sha256"],
                "result_status": raw_status,
                "result_summary": business_check.get("result_summary", ""),
                "covered_scope": list(business_check.get("covered_scope", [])),
                "covered_changed_area": True,
                "covered_regression_anchors": True,
                "check_level": check_level,
                "independent_verification": True,
                "integrated_for_release": bool(integrated_for_release),
            }
            if "macro_sanity_passed" in business_check:
                ev_record["macro_sanity_passed"] = business_check.get("macro_sanity_passed") is True
            target["last_business_evidence"] = ev_record
            counters["rounds_since_business_check"] = 0
            business_check_refreshed = True
            if raw_status == "PASS" and check_level == "FULL_ACCEPTANCE":
                current_candidate_full_pass = True
        else:
            counters["rounds_since_business_check"] += 1
    else:
        counters["rounds_since_business_check"] += 1

    macro_required = target["tier1_spec"].get("macro_sanity_spec") is not None
    macro_ok = (not macro_required) or (
        business_check_refreshed and target["last_business_evidence"].get("macro_sanity_passed") is True
    )
    if macro_required and business_check_refreshed and not macro_ok:
        current_candidate_full_pass = False

    macro_sanity_failed = bool(macro_required and business_check_refreshed and not macro_ok)
    business_check_failed = bool(
        (business_check_refreshed and target["last_business_evidence"].get("result_status") == "FAIL")
        or macro_sanity_failed
    )

    if external_blocker:
        round_result = "BLOCKED"
    elif is_diagnosis_only:
        counters["pending_diagnosis_rounds"] += 1
        # A second consecutive diagnosis without action counts against stall budgets.
        if counters["pending_diagnosis_rounds"] > 1:
            counters["consecutive_no_gain_rounds"] += 1
            counters["route_fail_rounds"] += 1
        round_result = "DIAGNOSIS"
    else:
        counters["pending_diagnosis_rounds"] = 0
        if business_check is not None and not business_check_refreshed and not regression_detected:
            round_result = "UNVERIFIED"
        elif (
            improved_primary
            and not regression_detected
            and not external_blocker
            and not business_check_failed
            and check_independent
        ):
            counters["consecutive_no_gain_rounds"] = 0
            counters["route_fail_rounds"] = 0
            state["experimental_best"] = {
                "round": round_id,
                "artifact_path": candidate_path,
                "sha256": candidate_sha256,
                "source": "verified_round",
            }
            if update_worker_base:
                state["worker_base"] = {
                    "round": round_id,
                    "artifact_path": candidate_path,
                    "sha256": candidate_sha256,
                    "acknowledged_dispatch_id": dispatch_id,
                }
            round_result = "PASS"
        elif regression_detected:
            counters["consecutive_no_gain_rounds"] += 1
            counters["route_fail_rounds"] += 1
            round_result = "REGRESSION"
        elif business_check_failed:
            counters["consecutive_no_gain_rounds"] += 1
            counters["route_fail_rounds"] += 1
            round_result = "FAIL"
        else:
            counters["consecutive_no_gain_rounds"] += 1
            counters["route_fail_rounds"] += 1
            round_result = "NO_GAIN"

    if external_blocker:
        target["external_blocker"] = external_blocker
        round_result = "BLOCKED"
    else:
        target.pop("external_blocker", None)

    target["regression_detected"] = bool(regression_detected)
    target["mandatory_all_passed"] = bool(mandatory_all_passed is True and business_check_refreshed)
    target["within_tolerance"] = bool(within_tolerance and business_check_refreshed)
    target["goal_met"] = bool(
        goal_met
        and integrated_for_release
        and current_candidate_full_pass
        and check_independent
        and mandatory_all_passed
        and not regression_detected
        and not external_blocker
    )

    can_release_current = (
        integrated_for_release
        and current_candidate_full_pass
        and check_independent
        and mandatory_all_passed
        and not regression_detected
        and not external_blocker
        and _all_required_targets_ready(
            state,
            expected_path=candidate_path,
            expected_sha256=candidate_sha256,
            require_goal_met=False,
        )
    )
    if can_release_current:
        state["releasable_best"] = {
            "round": round_id,
            "artifact_path": candidate_path,
            "sha256": candidate_sha256,
        }
        releasable_status = "RELEASABLE"
    elif round_result == "UNVERIFIED":
        releasable_status = "NOT_RELEASABLE"
    elif (
        (integrated_for_release and check_independent and not business_check_failed)
        or state["experimental_best"]["round"] != "B0"
    ) and not regression_detected and not external_blocker and not business_check_failed:
        releasable_status = "CANDIDATE_ONLY"
    else:
        releasable_status = "NOT_RELEASABLE"

    campaign_counters = _get_campaign_counters(state)
    tier1_gained = bool(
        business_check_refreshed
        and target["last_business_evidence"].get("result_status") == "PASS"
        and not regression_detected
        and not external_blocker
        and macro_ok
        and (tier1_improved is True or (tier1_improved is None and improved_primary))
    )
    if tier1_gained:
        campaign_counters["rounds_without_tier1_gain"] = 0
    elif not external_blocker:
        campaign_counters["rounds_without_tier1_gain"] += 1

    next_action = evaluate_target_decision(state, target_id)
    if round_result == "UNVERIFIED" and not next_action.startswith("STOP_"):
        next_action = "RUN_BUSINESS_CHECK"

    status_map = {
        "STOP_USER": "STOPPED_BY_USER",
        "STOP_BLOCKED": "PAUSED_BLOCKED",
        "STOP_GOAL_MET": "COMPLETED",
        "STOP_PLATEAU": "PLATEAU_STOPPED",
        "STOP_TIER1_STALL": "PAUSED_TIER1_STALL",
        "STOP_STALL": "PAUSED_STALL",
    }
    if next_action in status_map:
        target["status"] = status_map[next_action]
        if next_action == "STOP_GOAL_MET":
            for req_target in state.get("targets", []):
                if req_target.get("required", True):
                    req_target["status"] = "COMPLETED"

    return {
        "verdict_status": "APPLIED",
        "applied": True,
        "round_result": round_result,
        "next_action": next_action,
        "releasable_status": releasable_status,
        "counters": dict(counters),
        "campaign_counters": dict(campaign_counters),
    }


def _cancel_schedules(
    state: Dict[str, Any],
    cancel_fn: Optional[Callable[[str], bool]] = None,
) -> Dict[str, Any]:
    """Attempt cancellation of every registered schedule and record individual failures."""
    unclosed_schedules: List[str] = []
    cancelled_schedules: List[str] = []
    cancel_errors: Dict[str, str] = {}
    for sched in state.get("schedules", []):
        sid = sched.get("id")
        if not sid:
            continue
        if not cancel_fn:
            ok = False
            err_msg: Optional[str] = "no_cancel_fn"
        else:
            try:
                ok = bool(cancel_fn(sid))
                err_msg = None if ok else "cancel_returned_false"
            except Exception as exc:  # noqa: BLE001
                ok = False
                err_msg = f"{type(exc).__name__}: {exc}"
        sched["status"] = "CANCELLED" if ok else "CANCEL_FAILED"
        if ok:
            sched.pop("cancel_error", None)
            cancelled_schedules.append(sid)
        else:
            sched["cancel_error"] = err_msg
            cancel_errors[sid] = err_msg or "cancel_failed"
            unclosed_schedules.append(sid)
    return {
        "cancelled_schedules": cancelled_schedules,
        "unclosed_schedules": unclosed_schedules,
        "cancel_errors": cancel_errors,
    }


def request_user_stop(
    state: Dict[str, Any],
    cancel_fn: Optional[Callable[[str], bool]] = None,
) -> Dict[str, Any]:
    """Immediately stop the campaign, verify each schedule cancellation, and summarize state."""
    state["campaign_status"] = "STOPPED_BY_USER"
    for target in state.get("targets", []):
        if target.get("status") == "ACTIVE":
            target["status"] = "STOPPED_BY_USER"
    if state.get("in_flight_dispatch"):
        state["in_flight_dispatch"]["status"] = "CANCELLED_BY_USER"

    sched_res = _cancel_schedules(state, cancel_fn)
    return {
        "next_action": "STOP_USER",
        **sched_res,
        "handoff": {
            "preserved_wins": state.get("releasable_best") or state.get("frozen_b0"),
            "experimental_state": state.get("experimental_best"),
            "worker_base": state.get("worker_base"),
            "resume_entry": "BASELINE.json + SCORECARD.md",
        },
    }


def _verify_release_files(
    state: Dict[str, Any],
    project_root: Path,
    allow_template_placeholders: bool = False,
) -> None:
    """Refuse to resume from missing or changed input, B0, or release bytes."""
    if state.get("campaign_status") == "STOPPED_BY_USER":
        return
    frozen = state["frozen_b0"]
    release = state.get("releasable_best")
    checks = [
        ("input", frozen["input_path"], frozen["input_sha256"]),
        ("B0", frozen["artifact_path"], frozen["sha256"]),
    ]
    if release:
        checks.append(("release", release["artifact_path"], release["sha256"]))
    for role, name, digest in checks:
        if allow_template_placeholders and release is None and not _valid_digest(digest):
            continue
        path = project_root / name
        if not path.is_file() or sha256_file(path) != digest:
            raise ValueError(f"Reverify {role}: missing file or SHA-256 mismatch")


def resume_from_disk(baseline_path: Path, project_root: Optional[Path] = None) -> Dict[str, Any]:
    """Reload BASELINE.json, keep inherited counters intact, and flag unclosed dispatches."""
    state = json.loads(baseline_path.read_text(encoding="utf-8"))
    errors = validate_baseline_data(state)
    if state.get("campaign_status") == "STOPPED_BY_USER":
        return {"state": state, "needs_reverification": False, "in_flight_dispatch": state.get("in_flight_dispatch")}
    if errors:
        raise ValueError(f"Invalid BASELINE.json: {'; '.join(errors)}")

    _verify_release_files(state, project_root or Path.cwd())
    inflight = state.get("in_flight_dispatch")
    needs_reverification = False
    if inflight and inflight.get("status") in ACTIVE_DISPATCH_STATUSES:
        inflight["status"] = "NEEDS_REVERIFICATION"
        needs_reverification = True

    return {
        "state": state,
        "needs_reverification": needs_reverification,
        "in_flight_dispatch": inflight,
    }


def classify_trigger(user_text: str, context: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """Classify whether delivery-director should activate and in which mode."""
    ctx = context or {}
    text = user_text.strip()
    lower = text.lower()

    # 1. Explicit solo override or one-off review always skips.
    if re.search(r"(我自己来|我自己改|单独完成|work\s+solo|\bsolo\b)", lower):
        return {"decision": "SKIP", "reason": "explicit_solo"}

    # 2. Meta-reviews / workflow critiques skip unless explicitly directing execution.
    if re.search(
        r"(点评.*(?:指挥|监督|方式)|评价.*方式|review\s+(this\s+)?(delivery-director\s+)?workflow|critique.*supervis)",
        lower,
    ):
        return {"decision": "SKIP", "reason": "meta_review_of_method"}

    if re.search(r"(代码评审|code\s+review|team-review)", lower) and not re.search(
        r"(你来盯|当监工|supervise|oversee|before-after)", lower
    ):
        return {"decision": "SKIP", "reason": "one_off_review"}

    # 3. Explicit / spoken supervision intent (multilingual + dictation tolerant).
    # Avoid false positives on ordinary preference delegation (e.g. "颜色你来定")
    # and bare safety phrases in single-turn edits (e.g. "Fix typo, no regressions").
    # Drop negated destinations before choosing the handoff mode.
    lower = re.sub(
        r"(?:不要|不用|别|无需|禁止|不)(?:再|去)?(?:另开对话|新开对话|跨工具|另一个工具|另一个对话|另一个会话)"
        r"|(?:without|no|not|do not use|don.t use)\s+(?:another thread|another tool|another agent|cross-tool)",
        "", lower,
    )
    dictation_supervision = bool(
        re.search(
            r"((你来顶|你来定).*(另一个工具|跨工具|另一个对话|那个对话|另一个会话|那个会话|"
            r"两个对话|俩对话|每轮|前后.*对比|继续修|继续推|干活|盯着)|"
            r"(另一个工具|跨工具|另一个对话|那个对话|另一个会话|那个会话|两个对话|俩对话).*(你来顶|你来定))",
            lower,
        )
    )
    supervision_intent = dictation_supervision or bool(
        re.search(
            r"(你来盯|你盯着|你来带|当监工|盯紧做|留个底|每轮.*对比|前后真实对比|"
            r"supervise|oversee|round\s+by\s+round|before-after\s+check|"
            r"direct\s+.*(agent|thread|conversation|tool|to\s+fix))",
            lower,
        )
    )
    if supervision_intent:
        if re.search(r"(另一个工具|跨工具|antigravity|another\s+agent|another\s+tool|cross-tool)", lower):
            return {"decision": "EXPLICIT_MODE_C", "reason": "cross_tool_intent"}
        if re.search(
            r"(另一个对话|那个对话|别的对话|另一个会话|那个会话|别的会话|俩对话|两个对话|两个会话|"
            r"双对话|多对话|另开对话|新开对话|codex://threads/|"
            r"that\s+thread|another\s+thread|other\s+thread|two\s+threads|"
            r"that\s+conversation|another\s+conversation|other\s+conversation|two\s+conversations)",
            lower,
        ):
            return {"decision": "EXPLICIT_MODE_B", "reason": "multi_thread_intent"}
        return {"decision": "EXPLICIT_MODE_A", "reason": "single_thread_intent"}

    # 4. Bare safety phrase inside a routine single-turn edit must NOT trigger.
    if re.search(r"(别改坏|别弄坏|don't\s+break\s+anything|no\s+regressions?)", lower):
        return {"decision": "SKIP", "reason": "bare_safety_phrase_in_single_edit"}

    # 5. Passive trigger: >= 2 verified failures on the SAME target.
    if ctx.get("same_target_verified_failures", 0) >= 2 and not ctx.get("different_targets", False):
        return {"decision": "PASSIVE_MODE_A", "reason": "same_target_two_failures"}

    # 6. Semi-automatic offer: >= 2 complexity signals.
    signals = sum(
        1
        for key in ("multi_round_metric", "high_regression_risk", "needs_ground_truth", "multi_phase")
        if ctx.get(key)
    )
    if signals >= 2:
        return {"decision": "SEMI_AUTO_OFFER", "reason": "complex_multi_round_task"}

    return {"decision": "SKIP", "reason": "routine_or_out_of_scope"}


def main() -> int:
    """Provide lightweight CLI validation for BASELINE.json and target decisions."""
    parser = argparse.ArgumentParser(description="Validate and evaluate delivery-director state.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate-baseline", help="Validate a BASELINE.json file.")
    p_val.add_argument("path", type=Path)

    p_eval = sub.add_parser("evaluate", help="Evaluate next action for a target in BASELINE.json.")
    p_eval.add_argument("path", type=Path)
    p_eval.add_argument("--target", default="T1")

    args = parser.parse_args()
    data = json.loads(args.path.read_text(encoding="utf-8"))
    errors = validate_baseline_data(data)
    if errors:
        print(json.dumps({"valid": False, "errors": errors}, indent=2))
        return 1

    if args.command == "validate-baseline":
        print(json.dumps({"valid": True, "schema_version": data["schema_version"]}, indent=2))
        return 0

    try:
        _verify_release_files(data, Path.cwd(), allow_template_placeholders=True)
        action = evaluate_target_decision(data, args.target)
    except (ValueError, OSError, KeyError) as exc:
        print(json.dumps({"valid": False, "errors": [str(exc)]}, indent=2))
        return 1
    print(json.dumps({"valid": True, "target": args.target, "next_action": action}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
