from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import hashlib
import json


@dataclass(frozen=True)
class HumanEvalTask:
    task_id: str
    prompt: str
    canonical_solution: str
    test: str
    entry_point: str
    family: str
    split: str


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def load_raw(path: Path) -> list[dict]:
    records = []
    with path.open('r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    expected = {'task_id', 'prompt', 'canonical_solution', 'test', 'entry_point'}
    for record in records:
        missing = expected - record.keys()
        if missing:
            raise ValueError(f"Task {record.get('task_id')} missing fields: {sorted(missing)}")
    return records


def family_assignments() -> dict[str, list[int]]:
    """Fixed, family-aware selection from HumanEval.

    Ten semantic families contribute six tasks each. Within each family, the
    sorted positions map to three evolution, one validation and two held-out
    tasks, yielding a 30/10/20 split before any model run.
    """
    return {
        'string_scan_basics': [7, 23, 27, 28, 51, 64],
        'sequence_filter_stats': [5, 9, 22, 30, 34, 35],
        'string_transform_parse': [10, 11, 15, 16, 38, 50],
        'sorting_selection_dedup': [20, 26, 33, 37, 70, 88],
        'divisibility_primes': [13, 24, 25, 31, 59, 82],
        'recurrence_dp': [46, 55, 63, 84, 129, 148],
        'arithmetic_geometry_basic': [2, 4, 21, 45, 71, 157],
        'parentheses_balance': [1, 6, 56, 61, 119, 132],
        'list_pair_sum_zero': [40, 42, 43, 109, 133, 137],
        'numeric_conversion_encoding': [44, 79, 89, 93, 131, 162],
    }


def split_for_position(index: int) -> str:
    if index < 0 or index >= 6:
        raise ValueError(index)
    return ('evolution', 'evolution', 'evolution', 'validation', 'test', 'test')[index]


def load_tasks(path: Path) -> list[HumanEvalTask]:
    raw = {int(r['task_id'].split('/')[1]): r for r in load_raw(path)}
    selected: list[HumanEvalTask] = []
    seen: set[int] = set()
    for family, ids in family_assignments().items():
        for pos, task_num in enumerate(sorted(ids)):
            if task_num in seen:
                raise ValueError(f'duplicate task id HumanEval/{task_num}')
            if task_num not in raw:
                raise ValueError(f'missing task HumanEval/{task_num}')
            seen.add(task_num)
            r = raw[task_num]
            selected.append(HumanEvalTask(
                task_id=r['task_id'],
                prompt=r['prompt'],
                canonical_solution=r['canonical_solution'],
                test=r['test'],
                entry_point=r['entry_point'],
                family=family,
                split=split_for_position(pos),
            ))
    order = {'evolution': 0, 'validation': 1, 'test': 2}
    selected.sort(key=lambda t: (order[t.split], t.family, int(t.task_id.split('/')[1])))
    return selected


def by_split(tasks: list[HumanEvalTask], split: str) -> list[HumanEvalTask]:
    return [t for t in tasks if t.split == split]
