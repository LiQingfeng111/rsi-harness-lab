from __future__ import annotations

from pathlib import Path

import pytest

from harness_lab.dataset import load_tasks
from harness_lab.evaluator import (
    canonical_code,
    classify_failure,
    evaluate_code,
    extract_code,
)
from harness_lab.harness import BASE_HARNESS, HarnessEdit
from harness_lab.memory import ImprovementMemory, MemoryRecord
from harness_lab.proposer import propose_edit
from harness_lab.runner import task_sampling_seed


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data' / 'HumanEval.jsonl'


@pytest.fixture(scope='module')
def tasks():
    return load_tasks(DATA)


def test_split_counts_and_disjointness(tasks):
    assert len(tasks) == 60
    assert {split: sum(t.split == split for t in tasks) for split in ('evolution', 'validation', 'test')} == {
        'evolution': 30,
        'validation': 10,
        'test': 20,
    }
    assert len({t.task_id for t in tasks}) == 60
    assert all(sum(t.family == family for t in tasks) == 6 for family in {t.family for t in tasks})


def test_all_selected_canonical_solutions_pass(tasks):
    failures = []
    for task in tasks:
        result = evaluate_code(canonical_code(task), task)
        if not result.passed:
            failures.append((task.task_id, result.failure_signature, result.stderr[-300:]))
    assert failures == []


def test_fenced_code_preserves_import_and_generated_helper():
    prompt = 'from typing import List\n\n\ndef target(xs: List[int]) -> int:\n    """Return answer."""\n'
    response = '''Here is the code:\n```python\nimport math\nfrom typing import List\n\ndef helper(x):\n    return math.fabs(x)\n\ndef target(xs: List[int]) -> int:\n    return int(sum(helper(x) for x in xs))\n```'''
    code = extract_code(response, 'target', prompt)
    assert 'from typing import List' in code
    assert 'import math' in code
    assert 'def helper' in code
    assert code.rstrip().endswith('return int(sum(helper(x) for x in xs))')


def test_import_only_task_prefix_is_preserved():
    task = next(t for t in load_tasks(DATA) if t.task_id == 'HumanEval/5')
    response = 'def intersperse(numbers, delimeter):\n    return [numbers[0]] if numbers else []'
    code = extract_code(response, task.entry_point, task.prompt)
    assert code.startswith('from typing import List')
    assert 'def intersperse' in code


def test_body_only_generation_uses_task_scaffold():
    prompt = 'from typing import List\n\n\ndef target(xs: List[int]) -> int:\n    """Return answer."""\n'
    body = '    return sum(xs)'
    code = extract_code(body, 'target', prompt)
    assert 'def target' in code
    assert 'return sum(xs)' in code


def test_failure_classifier():
    assert classify_failure('', '', 'SyntaxError: bad input', False) == ('syntax_or_format', 'syntax')
    assert classify_failure('', '', 'NameError: x is not defined', False) == ('import_error', 'import')
    assert classify_failure('positive and negative values', '', 'AssertionError', False) == ('sign_semantics', 'assertion')
    assert classify_failure('', '', '', True) == ('timeout', 'execution')


def _rejected_record(candidate_id: str) -> MemoryRecord:
    return MemoryRecord(
        round_index=0,
        candidate_id=candidate_id,
        component='prompt',
        parent_version=0,
        candidate_version=1,
        validation_pass=1,
        validation_total=10,
        parent_validation_pass=2,
        regressed_task_ids=['HumanEval/5'],
        accepted=False,
        reason='not better',
        evidence_signatures=['syntax_or_format'],
    )


def test_retained_memory_blocks_rejection_but_reset_does_not():
    memory = ImprovementMemory()
    memory.record(_rejected_record('contract_strict'))
    retained = propose_edit(BASE_HARNESS, {'syntax_or_format': 3}, memory)
    memory.clear()
    reset = propose_edit(BASE_HARNESS, {'syntax_or_format': 3}, memory)
    assert retained.edit.edit_id == 'final_review'
    assert reset.edit.edit_id == 'contract_strict'


def test_memory_record_and_clear():
    memory = ImprovementMemory()
    memory.record(_rejected_record('contract_strict'))
    assert len(memory.summary()) == 1
    assert memory.rejected_ids() == {'contract_strict'}
    memory.clear()
    assert memory.summary() == []


def test_validation_and_final_seeds_are_independent_of_round():
    ids = ['HumanEval/7', 'HumanEval/23']
    assert task_sampling_seed('validation', 0, 0, ids) == task_sampling_seed('validation', 2, 0, ids)
    assert task_sampling_seed('final', 0, 0, ids) == task_sampling_seed('final', 2, 0, ids)
    assert task_sampling_seed('evolution', 0, 0, ids) != task_sampling_seed('evolution', 1, 0, ids)


def test_harness_append_and_duplicate_guard():
    edit = HarnessEdit('x', 'prompt', ('wrong_answer',), 'Check boundaries.')
    state = BASE_HARNESS.extended(edit)
    same = state.extended(edit)
    assert state.version == 1
    assert same.version == 1
    assert state.instructions == ('Check boundaries.',)
    assert same.instructions == state.instructions
