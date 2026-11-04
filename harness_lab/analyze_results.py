from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Iterable


ARMS = ("fixed", "fixed_retry", "evolving_retained", "evolving_reset")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    if total == 0:
        return 0.0, 0.0
    p = successes / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * total)) / total) / denom
    return max(0.0, centre - margin), min(1.0, centre + margin)


def exact_mcnemar_p(left_only: int, right_only: int) -> float:
    discordant = left_only + right_only
    if discordant == 0:
        return 1.0
    tail = sum(math.comb(discordant, k) for k in range(min(left_only, right_only) + 1))
    return min(1.0, 2.0 * tail / (2 ** discordant))


def write_csv(path: Path, rows: list[dict], fieldnames: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = list(rows[0].keys()) if rows else []
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def import_task_metadata(data_path: Path) -> dict[str, dict]:
    metadata = {}
    with data_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            metadata[row["task_id"]] = row
    return metadata


def outcome_passed(record: dict) -> bool:
    return bool(record.get("any_pass", record.get("evaluation", {}).get("passed", False)))


def compute_costs(cases: list[dict], cost_events: list[dict]) -> tuple[list[dict], dict]:
    rows = []
    grouped = defaultdict(lambda: {
        "policy_calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "generation_latency_s": 0.0,
        "evaluator_latency_s": 0.0,
        "wall_s": 0.0,
        "events": 0,
    })
    for event in cost_events:
        key = (event["scenario"], event["category"])
        row = grouped[key]
        row["events"] += 1
        for field in ("policy_calls", "input_tokens", "output_tokens", "generation_latency_s", "evaluator_latency_s", "wall_s"):
            row[field] += event.get(field, 0) or 0
    for (scenario, category), values in sorted(grouped.items()):
        rows.append({"scenario": scenario, "category": category, **values})

    totals = {}
    for scenario in ARMS:
        procedure_calls = sum(
            row["policy_calls"] for row in rows
            if row["scenario"] == scenario and row["category"] != "final_execution"
        )
        final_calls = sum(
            row["policy_calls"] for row in rows
            if row["scenario"] == scenario and row["category"] == "final_execution"
        )
        actual_case_calls = sum(r["model_calls"] for r in cases if r["scenario"] == scenario)
        total_calls = sum(row["policy_calls"] for row in rows if row["scenario"] == scenario)
        scenario_rows = [row for row in rows if row["scenario"] == scenario]
        totals[scenario] = {
            "procedure_policy_calls": procedure_calls,
            "final_policy_calls": final_calls,
            "total_policy_calls": total_calls,
            "case_log_model_calls": actual_case_calls,
            "development_policy_calls": sum(row["policy_calls"] for row in scenario_rows if row["category"] == "development_execution"),
            "proposal_policy_calls": sum(row["policy_calls"] for row in scenario_rows if row["category"] == "proposal"),
            "validation_probe_policy_calls": sum(row["policy_calls"] for row in scenario_rows if row["category"] == "validation_probe"),
            "selection_policy_calls": sum(row["policy_calls"] for row in scenario_rows if row["category"] == "selection"),
            "input_tokens": sum(row["input_tokens"] for row in scenario_rows),
            "output_tokens": sum(row["output_tokens"] for row in scenario_rows),
            "wall_s": sum(row["wall_s"] for row in scenario_rows),
            "proposal_wall_s": sum(row["wall_s"] for row in scenario_rows if row["category"] == "proposal"),
            "validation_probe_wall_s": sum(row["wall_s"] for row in scenario_rows if row["category"] == "validation_probe"),
            "selection_wall_s": sum(row["wall_s"] for row in scenario_rows if row["category"] == "selection"),
            "final_execution_wall_s": sum(row["wall_s"] for row in scenario_rows if row["category"] == "final_execution"),
            "generation_latency_s": sum(row["generation_latency_s"] for row in scenario_rows),
            "evaluator_latency_s": sum(row["evaluator_latency_s"] for row in scenario_rows),
        }
    return rows, totals


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", default="results/raw/main_run_v1")
    parser.add_argument("--data", default="data/HumanEval.jsonl")
    parser.add_argument("--out", default="results/analysis")
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]
    run = (root / args.run).resolve()
    data_path = (root / args.data).resolve()
    out = (root / args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    required = ["cases.jsonl", "rounds.json", "harnesses.json", "memory_active_snapshots.json", "costs.json", "final_summary.json", "final_cases.json", "split_manifest.json", "run_config.json"]
    missing = [name for name in required if not (run / name).exists()]
    if missing:
        raise SystemExit(f"run is incomplete; missing: {missing}")

    cases = read_jsonl(run / "cases.jsonl")
    rounds = read_json(run / "rounds.json")
    harnesses = read_json(run / "harnesses.json")
    memory = read_json(run / "memory_active_snapshots.json")
    cost_events = read_json(run / "costs.json")
    final_summary = read_json(run / "final_summary.json")
    final_cases = read_json(run / "final_cases.json")
    split_manifest = read_json(run / "split_manifest.json")
    run_config = read_json(run / "run_config.json")
    task_metadata = import_task_metadata(data_path)

    overall = []
    per_family = []
    paired_rows = []
    final_by_arm = {}
    for arm in ARMS:
        records = final_cases.get(arm, [])
        final_by_arm[arm] = {r["task_id"]: r for r in records}
        passes = sum(outcome_passed(r) for r in records)
        total = len(records)
        lo, hi = wilson_interval(passes, total)
        attempt_records = [r for r in cases if r["scenario"] == arm and r["phase"] == "final"]
        attempt_passes = sum(bool(r["evaluation"]["passed"]) for r in attempt_records)
        procedure_calls = sum(
            event.get("policy_calls", 0) or 0
            for event in cost_events
            if event["scenario"] == arm and event["category"] != "final_execution"
        )
        final_calls = sum(
            event.get("policy_calls", 0) or 0
            for event in cost_events
            if event["scenario"] == arm and event["category"] == "final_execution"
        )
        overall.append({
            "scenario": arm,
            "passed": passes,
            "total": total,
            "any_attempt_pass_rate": passes / total if total else 0.0,
            "wilson_95_low": lo,
            "wilson_95_high": hi,
            "attempt_records": len(attempt_records),
            "attempt_successes": attempt_passes,
            "attempt_success_rate": attempt_passes / len(attempt_records) if attempt_records else 0.0,
            "procedure_policy_calls": procedure_calls,
            "final_policy_calls": final_calls,
        })
        for family in sorted({r["family"] for r in records}):
            fam_records = [r for r in records if r["family"] == family]
            fam_pass = sum(outcome_passed(r) for r in fam_records)
            per_family.append({
                "scenario": arm,
                "family": family,
                "passed": fam_pass,
                "total": len(fam_records),
                "pass_rate": fam_pass / len(fam_records),
            })

    task_ids = sorted(set().union(*(set(v) for v in final_by_arm.values())))
    for task_id in task_ids:
        base = final_by_arm["fixed"][task_id]
        row = {"task_id": task_id, "family": base["family"]}
        for arm in ARMS:
            row[f"{arm}_passed"] = outcome_passed(final_by_arm[arm][task_id])
        row["retained_vs_reset"] = (
            "retained_only" if row["evolving_retained_passed"] and not row["evolving_reset_passed"] else
            "reset_only" if row["evolving_reset_passed"] and not row["evolving_retained_passed"] else
            "both" if row["evolving_retained_passed"] else "neither"
        )
        paired_rows.append(row)

    comparisons = {}
    comparison_pairs = [
        ("fixed", "evolving_retained"),
        ("evolving_reset", "evolving_retained"),
        ("fixed", "fixed_retry"),
        ("evolving_retained", "fixed_retry"),
    ]
    for left, right in comparison_pairs:
        left_only = sum(
            outcome_passed(final_by_arm[left][task_id]) and not outcome_passed(final_by_arm[right][task_id])
            for task_id in task_ids
        )
        right_only = sum(
            outcome_passed(final_by_arm[right][task_id]) and not outcome_passed(final_by_arm[left][task_id])
            for task_id in task_ids
        )
        comparisons[f"{left}_vs_{right}"] = {
            "left_only": left_only,
            "right_only": right_only,
            "discordant": left_only + right_only,
            "exact_mcnemar_two_sided_p": exact_mcnemar_p(left_only, right_only),
        }

    round_rows = []
    proposal_counts = defaultdict(Counter)
    for record in rounds:
        scenario = record["scenario"]
        proposal_id = record["proposal"]["edit_id"]
        proposal_counts[scenario][proposal_id] += 1
        family_failures = defaultdict(int)
        for row in cases:
            if row["scenario"] == scenario and row["phase"] == "evolution" and row["round"] == record["round"] and not row["evaluation"]["passed"]:
                family_failures[row["family"]] += 1
        round_rows.append({
            "scenario": scenario,
            "round": record["round"],
            "parent_version": record["parent_harness"]["version"],
            "parent_edits": "|".join(record["parent_harness"]["edit_ids"]),
            "proposal_id": proposal_id,
            "component": record["proposal"]["component"],
            "proposal_reason": record["proposal"]["reason"],
            "evolution_pass": record["evolution_pass"],
            "evolution_total": record["evolution_total"],
            "validation_parent_pass": record["validation_parent_pass"],
            "validation_candidate_pass": record["validation_candidate_pass"],
            "validation_total": record["validation_total"],
            "accepted": record["accepted"],
            "regressed_task_ids": "|".join(record["regressed_task_ids"]),
            "active_memory_records": record["active_memory_records"],
            "failure_evidence": json.dumps(record["evolution_failures"], sort_keys=True),
            "families_with_failures": json.dumps(dict(sorted(family_failures.items())), sort_keys=True),
        })

    cost_rows, cost_totals = compute_costs(cases, cost_events)

    write_csv(out / "overall.csv", overall)
    write_csv(out / "per_family.csv", per_family)
    write_csv(out / "paired_final.csv", paired_rows)
    write_csv(out / "per_round.csv", round_rows)
    write_csv(out / "costs.csv", cost_rows)

    # Select two concrete traces: one family transfer/improvement candidate and one
    # regression or hardest residual failure. Prefer cases where arms disagree.
    selected: list[tuple[str, str]] = []
    selected_task_ids: set[str] = set()

    def add_trace(label: str, predicate) -> None:
        if len(selected) >= 2:
            return
        for row in paired_rows:
            if row["task_id"] in selected_task_ids:
                continue
            if predicate(row):
                selected.append((label, row["task_id"]))
                selected_task_ids.add(row["task_id"])
                return

    add_trace("retained_transfer", lambda row: row["retained_vs_reset"] == "retained_only")
    add_trace("evolving_regression", lambda row: row["fixed_passed"] and not row["evolving_retained_passed"])
    add_trace("reset_specific_failure", lambda row: row["evolving_reset_passed"] and not row["evolving_retained_passed"])
    add_trace("common_failure", lambda row: not any(row[f"{arm}_passed"] for arm in ARMS))
    add_trace("arm_disagreement", lambda row: len({row[f"{arm}_passed"] for arm in ARMS}) > 1)
    add_trace("remaining_failure", lambda row: not row["evolving_retained_passed"])

    traces = []
    for label, task_id in selected[:2]:
        meta = task_metadata[task_id]
        trace = {
            "label": label,
            "task_id": task_id,
            "family": final_by_arm["fixed"][task_id]["family"],
            "entry_point": meta["entry_point"],
            "prompt": meta["prompt"],
            "test": meta["test"],
            "arms": {},
        }
        for arm in ARMS:
            record = final_by_arm[arm][task_id]
            trace["arms"][arm] = {
                "passed": outcome_passed(record),
                "harness_version": record["harness_version"],
                "harness_edit_ids": record["harness_edit_ids"],
                "response": record["response"],
                "extracted_code": record["extracted_code"],
                "evaluation": record["evaluation"],
                "attempts_used": record.get("attempts_used", 1),
            }
            if arm == "fixed_retry":
                attempts = [
                    case for case in cases
                    if case["scenario"] == arm and case["phase"] == "final" and case["task_id"] == task_id
                ]
                trace["arms"][arm]["attempts"] = [{
                    "attempt": case["attempt"],
                    "passed": bool(case["evaluation"]["passed"]),
                    "failure_signature": case["evaluation"]["failure_signature"],
                } for case in attempts]
        traces.append(trace)

    summary = {
        "run": str(run),
        "run_config": run_config,
        "split_counts": split_manifest["counts"],
        "overall": overall,
        "comparisons": comparisons,
        "proposal_repetitions": {k: dict(v) for k, v in proposal_counts.items()},
        "cost_totals": cost_totals,
        "rounds": round_rows,
        "final_paired": paired_rows,
        "failure_traces": traces,
        "limitations": [
            "One deterministic model run with 20 held-out tasks; intervals are descriptive, not causal uncertainty over tasks/prompts.",
            "The proposer is a deterministic controller over ten predeclared edits, not an LLM harness designer.",
            "The matched-total-budget retry arm reports any-attempt success across 7-8 attempts per task; attempt-level pass rate is also included.",
            "HumanEval family labels were assigned by the experimenter, not supplied by the dataset.",
        ],
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = ["# Failure traces", ""]
    for trace in traces:
        lines += [
            f"## {trace['label']}: `{trace['task_id']}` ({trace['family']})",
            "",
            "### Task prompt",
            "```python",
            trace["prompt"].rstrip(),
            "```",
            "### Test contract",
            "```python",
            trace["test"].rstrip(),
            "```",
        ]
        for arm in ARMS:
            item = trace["arms"][arm]
            lines += [
                f"### {arm}",
                f"- passed: `{item['passed']}`",
                f"- harness version: `{item['harness_version']}`",
                f"- edit ids: `{item['harness_edit_ids']}`",
                f"- evaluator signature: `{item['evaluation']['failure_signature']}`",
                f"- attempts used: `{item['attempts_used']}`",
                "```python",
                item["extracted_code"].rstrip(),
                "```",
            ]
            if not item["passed"]:
                stderr = (item["evaluation"].get("stderr") or "").strip()
                stdout = (item["evaluation"].get("stdout") or "").strip()
                if stdout:
                    lines += ["stdout:", "```text", stdout[-1500:], "```"]
                if stderr:
                    lines += ["stderr:", "```text", stderr[-2500:], "```"]
        lines.append("")
    (out / "failure_traces.md").write_text("\n".join(lines), encoding="utf-8")

    print(json.dumps({
        "out": str(out),
        "overall": overall,
        "comparisons": comparisons,
        "proposal_repetitions": summary["proposal_repetitions"],
        "cost_totals": cost_totals,
        "selected_traces": selected,
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
