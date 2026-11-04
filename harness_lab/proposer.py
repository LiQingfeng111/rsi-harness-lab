from __future__ import annotations

from dataclasses import dataclass
from .harness import HarnessEdit, HarnessState
from .memory import ImprovementMemory


CANDIDATES: tuple[HarnessEdit, ...] = (
    HarnessEdit('contract_strict', 'prompt', ('syntax_or_format', 'missing_entrypoint'),
        'Return exactly one complete function definition and no prose or markdown.'),
    HarnessEdit('edge_empty', 'prompt', ('empty_or_boundary', 'wrong_answer'),
        'Explicitly handle empty inputs, zero, duplicate values, and boundary sizes.'),
    HarnessEdit('simple_loop', 'recovery', ('runtime_error', 'wrong_answer'),
        'Prefer a direct, simple loop or standard-library built-in; revise overly complex drafts.'),
    HarnessEdit('example_trace', 'recovery', ('wrong_answer',),
        'Quietly trace at least one stated example and one boundary case before finalizing.'),
    HarnessEdit('signed_semantics', 'context', ('sign_semantics',),
        'Do not discard zero, negative, duplicate, or boundary values unless the specification requires it.'),
    HarnessEdit('recursion_base', 'recovery', ('recursion_or_state', 'runtime_error'),
        'For recursive or stateful solutions, define the base case before the recursive/update step.'),
    HarnessEdit('imports_allowed', 'context', ('import_error',),
        'Relevant Python standard-library imports are allowed when the solution needs them.'),
    HarnessEdit('return_check', 'recovery', ('wrong_return_type', 'wrong_answer'),
        'Before returning, verify the value type and collection shape match the docstring exactly.'),
    HarnessEdit('final_review', 'recovery', ('wrong_answer', 'runtime_error', 'syntax_or_format'),
        'Perform a final syntax, signature, and return-value review before emitting the answer.'),
    HarnessEdit('no_overfit_literals', 'context', ('wrong_answer',),
        'Implement the general rule; never special-case the displayed examples or hard-code answers.'),
)


def candidate_by_id(edit_id: str) -> HarnessEdit:
    return next(c for c in CANDIDATES if c.edit_id == edit_id)


@dataclass
class Proposal:
    edit: HarnessEdit
    reason: str
    proposal_calls: int = 0
    proposal_tokens: int = 0
    proposal_latency_s: float = 0.0


def propose_edit(
    harness: HarnessState,
    failure_signature_counts: dict[str, int],
    memory: ImprovementMemory,
    max_instructions: int = 4,
) -> Proposal:
    """Deterministic, inspectable controller over a frozen candidate library.

    This is a harness-edit proposer, not a code solver. Its zero model-call cost is
    recorded explicitly; validation probing remains separately accounted.
    """
    if len(harness.instructions) >= max_instructions:
        raise RuntimeError('instruction budget exhausted')

    ranked_signatures = sorted(failure_signature_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    blocked = memory.rejected_ids()
    available = [
        c for c in CANDIDATES
        if c.edit_id not in harness.edit_ids and c.edit_id not in blocked
    ]
    if not available:
        raise RuntimeError('no untried candidate remains')
    for signature, _count in ranked_signatures:
        for candidate in available:
            if signature in candidate.target_signatures:
                return Proposal(candidate, f'dominant failure signature: {signature}')
    candidate = available[0]
    return Proposal(candidate, f'fallback after signatures: {sorted(failure_signature_counts)}')
