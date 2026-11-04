from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Iterable
import argparse
import hashlib
import json
import os
import time

from .dataset import HumanEvalTask, load_tasks, sha256_file
from .evaluator import evaluate_code, extract_code, result_dict
from .harness import BASE_HARNESS, HarnessState
from .memory import ImprovementMemory, MemoryRecord
from .model import LocalHFPolicy
from .proposer import propose_edit
from .seeding import stable_seed
from .split import build_manifest


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8')


class CaseLog:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.records: list[dict] = []

    def add(self, record: dict) -> None:
        self.records.append(record)
        with self.path.open('a', encoding='utf-8') as f:
            f.write(json.dumps(record, ensure_ascii=False) + '\n')




def task_sampling_seed(phase: str, round_index: int, attempt: int, task_ids: Iterable[str]) -> int:
    """Validation/final seeds are paired across harness versions, not rounds."""
    seed_round = -1 if phase in {'validation', 'final'} else round_index
    return stable_seed(phase, seed_round, attempt, ','.join(task_ids))

def run_tasks(
    policy: LocalHFPolicy,
    tasks: list[HumanEvalTask],
    harness: HarnessState,
    scenario: str,
    phase: str,
    round_index: int,
    case_log: CaseLog,
    attempt: int = 0,
) -> tuple[list[dict], dict]:
    outcomes: list[dict] = []
    started = time.perf_counter()
    for start in range(0, len(tasks), policy.batch_size):
        batch = tasks[start:start + policy.batch_size]
        seed = task_sampling_seed(phase, round_index, attempt, [t.task_id for t in batch])
        generations = policy.generate(harness.system_prompt(), [t.prompt for t in batch], seed)
        for task, gen in zip(batch, generations):
            code = extract_code(gen.text, task.entry_point, task.prompt)
            ev = evaluate_code(code, task)
            record = {
                'scenario': scenario,
                'phase': phase,
                'round': round_index,
                'attempt': attempt,
                'task_id': task.task_id,
                'family': task.family,
                'harness_version': harness.version,
                'harness_fingerprint': harness.fingerprint,
                'harness_edit_ids': list(harness.edit_ids),
                'model': gen.model,
                'input_tokens': gen.input_tokens,
                'output_tokens': gen.output_tokens,
                'model_calls': 1,
                'generation_latency_s': gen.latency_s,
                'response': gen.text,
                'extracted_code': code,
                'evaluation': result_dict(ev),
            }
            outcomes.append(record)
            case_log.add(record)
    elapsed = time.perf_counter() - started
    cost = {
        'wall_s': elapsed,
        'policy_calls': len(outcomes),
        'input_tokens': sum(r['input_tokens'] for r in outcomes),
        'output_tokens': sum(r['output_tokens'] for r in outcomes),
        'generation_latency_s': sum(r['generation_latency_s'] for r in outcomes),
        'evaluator_latency_s': sum(r['evaluation']['runtime_s'] for r in outcomes),
    }
    return outcomes, cost


def pass_count(outcomes: Iterable[dict]) -> int:
    return sum(1 for o in outcomes if o['evaluation']['passed'])


def passed_ids(outcomes: Iterable[dict]) -> set[str]:
    return {o['task_id'] for o in outcomes if o['evaluation']['passed']}


def failure_counts(outcomes: Iterable[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for o in outcomes:
        if not o['evaluation']['passed']:
            sig = o['evaluation']['failure_signature']
            counts[sig] = counts.get(sig, 0) + 1
    return dict(sorted(counts.items()))


def harness_payload(h: HarnessState) -> dict:
    return {
        'version': h.version,
        'fingerprint': h.fingerprint,
        'edit_ids': list(h.edit_ids),
        'instructions': list(h.instructions),
        'system_prompt': h.system_prompt(),
    }


def add_cost(costs: list[dict], scenario: str, round_index: int, category: str, cost: dict) -> None:
    costs.append({'scenario': scenario, 'round': round_index, 'category': category, **cost})


def run_evolving_arm(
    policy: LocalHFPolicy,
    evolution: list[HumanEvalTask],
    validation: list[HumanEvalTask],
    scenario: str,
    rounds: int,
    case_log: CaseLog,
    costs: list[dict],
    rng_log: list[dict],
    harness_log: list[dict],
    memory_log: list[dict],
) -> tuple[HarnessState, list[dict]]:
    harness = BASE_HARNESS
    memory = ImprovementMemory()
    round_records: list[dict] = []

    base_val, base_cost = run_tasks(policy, validation, harness, scenario, 'validation', -1, case_log)
    add_cost(costs, scenario, -1, 'validation_probe', base_cost)
    current_val = base_val
    harness_log.append({'scenario': scenario, 'round': -1, **harness_payload(harness)})

    for ridx in range(rounds):
        if scenario == 'evolving_reset':
            memory.clear()

        evo, dev_cost = run_tasks(policy, evolution, harness, scenario, 'evolution', ridx, case_log)
        add_cost(costs, scenario, ridx, 'development_execution', dev_cost)
        sigs = failure_counts(evo)

        prop_started = time.perf_counter()
        proposal = propose_edit(harness, sigs, memory)
        prop_latency = time.perf_counter() - prop_started
        add_cost(costs, scenario, ridx, 'proposal', {
            'wall_s': prop_latency,
            'policy_calls': proposal.proposal_calls,
            'input_tokens': proposal.proposal_tokens,
            'output_tokens': 0,
            'generation_latency_s': proposal.proposal_latency_s,
            'evaluator_latency_s': 0.0,
        })

        candidate = harness.extended(proposal.edit)
        candidate_val, cand_cost = run_tasks(policy, validation, candidate, scenario, 'validation', ridx, case_log)
        add_cost(costs, scenario, ridx, 'validation_probe', cand_cost)

        parent_pass = pass_count(current_val)
        candidate_pass = pass_count(candidate_val)
        parent_ok = passed_ids(current_val)
        candidate_ok = passed_ids(candidate_val)
        regressions = sorted(parent_ok - candidate_ok)
        accepted = candidate_pass > parent_pass
        reason = (
            f'validation improved {parent_pass}/{len(validation)} -> {candidate_pass}/{len(validation)}'
            if accepted else
            f'not strictly better: {parent_pass}/{len(validation)} -> {candidate_pass}/{len(validation)}'
        )

        selection_started = time.perf_counter()
        memory.record(MemoryRecord(
            round_index=ridx,
            candidate_id=proposal.edit.edit_id,
            component=proposal.edit.component,
            parent_version=harness.version,
            candidate_version=candidate.version,
            validation_pass=candidate_pass,
            validation_total=len(validation),
            parent_validation_pass=parent_pass,
            regressed_task_ids=regressions,
            accepted=accepted,
            reason=reason,
            evidence_signatures=sorted(sigs),
        ))
        selection_latency = time.perf_counter() - selection_started
        add_cost(costs, scenario, ridx, 'selection', {
            'wall_s': selection_latency,
            'policy_calls': 0,
            'input_tokens': 0,
            'output_tokens': 0,
            'generation_latency_s': 0.0,
            'evaluator_latency_s': 0.0,
        })

        record = {
            'scenario': scenario,
            'round': ridx,
            'parent_harness': harness_payload(harness),
            'evolution_pass': pass_count(evo),
            'evolution_total': len(evo),
            'evolution_failures': sigs,
            'proposal': {
                'edit_id': proposal.edit.edit_id,
                'component': proposal.edit.component,
                'text': proposal.edit.text,
                'reason': proposal.reason,
                'target_signatures': list(proposal.edit.target_signatures),
                'proposal_calls': proposal.proposal_calls,
                'proposal_tokens': proposal.proposal_tokens,
                'proposal_latency_s': proposal.proposal_latency_s,
            },
            'candidate_harness': harness_payload(candidate),
            'validation_parent_pass': parent_pass,
            'validation_candidate_pass': candidate_pass,
            'validation_total': len(validation),
            'regressed_task_ids': regressions,
            'accepted': accepted,
            'reason': reason,
            'active_memory_records': len(memory.records),
        }
        round_records.append(record)
        rng_log.append(record)
        harness_log.append({'scenario': scenario, 'round': ridx, 'accepted': accepted, **harness_payload(candidate if accepted else harness)})

        if accepted:
            harness = candidate
            current_val = candidate_val
        memory_log.append({'scenario': scenario, 'round': ridx, 'active_memory': memory.summary()})

    return harness, round_records


def run_fixed_retry(
    policy: LocalHFPolicy,
    test_tasks: list[HumanEvalTask],
    total_budget: int,
    case_log: CaseLog,
    costs: list[dict],
) -> list[dict]:
    base = total_budget // len(test_tasks)
    extra = total_budget % len(test_tasks)
    attempts_by_task = {t.task_id: base + (1 if i < extra else 0) for i, t in enumerate(test_tasks)}
    max_attempts = max(attempts_by_task.values())
    all_attempts: dict[str, list[dict]] = {t.task_id: [] for t in test_tasks}
    for attempt in range(max_attempts):
        eligible = [t for t in test_tasks if attempts_by_task[t.task_id] > attempt]
        outcomes, cost = run_tasks(policy, eligible, BASE_HARNESS, 'fixed_retry', 'final', 0, case_log, attempt=attempt)
        add_cost(costs, 'fixed_retry', 0, 'final_execution', cost)
        for outcome in outcomes:
            all_attempts[outcome['task_id']].append(outcome)
    selected = []
    for task in test_tasks:
        attempts = all_attempts[task.task_id]
        winner = next((a for a in attempts if a['evaluation']['passed']), attempts[0])
        selected.append({**winner, 'attempts_used': len(attempts), 'any_pass': any(a['evaluation']['passed'] for a in attempts)})
    return selected


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    ap = argparse.ArgumentParser()
    ap.add_argument(
        '--model-path',
        default=os.environ.get('RSI_MODEL_PATH', str(root / 'models' / 'local-policy')),
    )
    ap.add_argument('--data', default=str(Path(__file__).resolve().parents[1] / 'data' / 'HumanEval.jsonl'))
    ap.add_argument('--out', default=str(Path(__file__).resolve().parents[1] / 'results' / 'raw' / 'main_run'))
    ap.add_argument('--rounds', type=int, default=3)
    ap.add_argument('--max-new-tokens', type=int, default=192)
    ap.add_argument('--batch-size', type=int, default=4)
    args = ap.parse_args()

    out = Path(args.out)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'output directory is not empty: {out}')
    out.mkdir(parents=True, exist_ok=True)

    data_path = Path(args.data)
    tasks = load_tasks(data_path)
    evolution = [t for t in tasks if t.split == 'evolution']
    validation = [t for t in tasks if t.split == 'validation']
    test = [t for t in tasks if t.split == 'test']
    manifest = build_manifest(data_path)
    write_json(out / 'split_manifest.json', manifest)

    config = {
        'model_path': args.model_path,
        'model_name': Path(args.model_path).name,
        'data_sha256': sha256_file(data_path),
        'rounds': args.rounds,
        'max_new_tokens': args.max_new_tokens,
        'batch_size': args.batch_size,
        'counts': {'evolution': len(evolution), 'validation': len(validation), 'test': len(test)},
        'decoding': {'do_sample': True, 'temperature': 0.2, 'top_p': 0.95, 'repetition_penalty': 1.05},
        'frozen': ['policy weights', 'evaluator', 'test set', 'candidate edit library', 'scoring rule'],
    }
    write_json(out / 'run_config.json', config)

    policy = LocalHFPolicy(Path(args.model_path), max_new_tokens=args.max_new_tokens, batch_size=args.batch_size)
    case_log = CaseLog(out / 'cases.jsonl')
    costs: list[dict] = []
    rounds_log: list[dict] = []
    harnesses: list[dict] = []
    memory_log: list[dict] = []
    finals: dict[str, list[dict]] = {}

    final_harnesses: dict[str, HarnessState] = {}
    for scenario in ('evolving_retained', 'evolving_reset'):
        harness, records = run_evolving_arm(
            policy, evolution, validation, scenario, args.rounds,
            case_log, costs, rounds_log, harnesses, memory_log,
        )
        final_harnesses[scenario] = harness

    # The two evolving arms receive identical development budgets. Match the
    # retry arm to one evolving arm's complete policy-call budget.
    evolving_cost = sum(c['policy_calls'] for c in costs if c['scenario'] == 'evolving_retained')
    expected_before_final = 3 * (len(evolution) + len(validation)) + len(validation)
    retry_total_budget = expected_before_final + len(test)
    if evolving_cost != expected_before_final:
        raise RuntimeError(f'unexpected evolving budget: {evolving_cost} != {expected_before_final}')

    fixed, fixed_cost = run_tasks(policy, test, BASE_HARNESS, 'fixed', 'final', 0, case_log)
    add_cost(costs, 'fixed', 0, 'final_execution', fixed_cost)
    finals['fixed'] = fixed

    finals['fixed_retry'] = run_fixed_retry(policy, test, retry_total_budget, case_log, costs)

    for scenario, harness in final_harnesses.items():
        final, cost = run_tasks(policy, test, harness, scenario, 'final', 0, case_log)
        add_cost(costs, scenario, 0, 'final_execution', cost)
        finals[scenario] = final

    summary = {}
    for scenario, outcomes in finals.items():
        summary[scenario] = {
            'passed': sum(1 for o in outcomes if o.get('any_pass', o['evaluation']['passed'])),
            'total': len(outcomes),
            'pass_rate': sum(1 for o in outcomes if o.get('any_pass', o['evaluation']['passed'])) / len(outcomes),
            'procedure_policy_calls': sum(c['policy_calls'] for c in costs if c['scenario'] == scenario),
            'final_policy_calls': sum(o.get('attempts_used', 1) for o in outcomes),
            'families': {
                family: {
                    'passed': sum(1 for o in outcomes if o['family'] == family and o.get('any_pass', o['evaluation']['passed'])),
                    'total': sum(1 for o in outcomes if o['family'] == family),
                }
                for family in sorted({o['family'] for o in outcomes})
            },
        }
    write_json(out / 'rounds.json', rounds_log)
    write_json(out / 'harnesses.json', harnesses)
    write_json(out / 'memory_active_snapshots.json', memory_log)
    write_json(out / 'costs.json', costs)
    write_json(out / 'final_summary.json', summary)
    write_json(out / 'final_cases.json', finals)
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
