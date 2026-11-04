from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
import ast
import re
import subprocess
import sys
import tempfile
import time


@dataclass
class EvalResult:
    passed: bool
    failure_signature: str
    stage: str
    runtime_s: float
    exit_code: int | None
    timed_out: bool
    stdout: str
    stderr: str


def task_prefix(task_prompt: str, entry_point: str) -> str:
    """Return imports and completed helpers that precede the target scaffold."""
    match = re.search(rf'(?m)^(?:async\s+)?def\s+{re.escape(entry_point)}\s*\(', task_prompt)
    if not match:
        return ''
    prefix = task_prompt[:match.start()].strip()
    return prefix + '\n\n' if prefix else ''


def _support_prefix(before_entrypoint: str) -> str:
    """Keep generated imports/helper definitions, but discard surrounding prose."""
    if not before_entrypoint.strip():
        return ''
    starts = list(re.finditer(
        r'(?m)^(?:from\s+\S+\s+import\s+.+|import\s+.+|(?:async\s+)?def\s+\w+\s*\(|class\s+\w+)',
        before_entrypoint,
    ))
    if not starts:
        return ''
    candidate = before_entrypoint[starts[0].start():].strip()
    try:
        ast.parse(candidate)
    except SyntaxError:
        imports = re.findall(r'(?m)^(?:from\s+\S+\s+import\s+.+|import\s+.+)\s*$', candidate)
        candidate = '\n'.join(imports).strip()
    return candidate + '\n\n' if candidate else ''


def extract_code(text: str, entry_point: str, task_prompt: str | None = None) -> str:
    """Extract executable code while preserving imports and helper definitions."""
    cleaned = text.strip()
    fenced = re.search(r'```(?:python)?\s*(.*?)```', cleaned, flags=re.S | re.I)
    if fenced:
        cleaned = fenced.group(1).strip()
    target = re.search(rf'(?m)^\s*(?:async\s+)?def\s+{re.escape(entry_point)}\s*\(', cleaned)
    base_prefix = task_prefix(task_prompt, entry_point) if task_prompt else ''
    if target:
        generated_support = _support_prefix(cleaned[:target.start()])
        body = cleaned[target.start():].strip()
        return (base_prefix + generated_support + body).strip() + '\n'
    if task_prompt:
        # Some small models emit only the indented body. Appending it to the
        # supplied scaffold is valid when the scaffold ends after its docstring.
        return (task_prompt.rstrip() + '\n' + cleaned).strip() + '\n'
    return cleaned.strip() + ('\n' if cleaned.strip() else '')


def canonical_code(task) -> str:
    """Assemble the official scaffold and completion for evaluator checks."""
    return (task.prompt.rstrip() + '\n' + task.canonical_solution).strip() + '\n'


def classify_failure(prompt: str, stdout: str, stderr: str, timed_out: bool) -> tuple[str, str]:
    if timed_out:
        return 'timeout', 'execution'
    combined = f'{stdout}\n{stderr}'.lower()
    if 'syntaxerror' in combined or 'indentationerror' in combined:
        return 'syntax_or_format', 'syntax'
    if 'is not defined' in combined or 'modulenotfounderror' in combined:
        return 'import_error', 'import'
    if 'recursionerror' in combined:
        return 'recursion_or_state', 'runtime'
    if 'assertionerror' in combined or 'error' in combined:
        if any(word in prompt.lower() for word in ('positive', 'negative', 'zero', 'signed')):
            return 'sign_semantics', 'assertion'
        if any(word in prompt.lower() for word in ('empty', 'zero', 'length', 'boundary')):
            return 'empty_or_boundary', 'assertion'
        return 'wrong_answer', 'assertion'
    return 'wrong_answer', 'unknown'


def evaluate_code(code: str, task, timeout_s: float = 5.0) -> EvalResult:
    if f'def {task.entry_point}(' not in code:
        return EvalResult(False, 'missing_entrypoint', 'extract', 0.0, None, False, '', 'entry point not found')
    harness = f'''\n{code}\n\n{task.test}\n\ncheck({task.entry_point})\nprint('HUMANEVAL_PASS')\n'''
    started = time.perf_counter()
    try:
        with tempfile.TemporaryDirectory(prefix='harness_eval_') as td:
            script = Path(td) / 'candidate_check.py'
            script.write_text(harness, encoding='utf-8')
            proc = subprocess.run(
                [sys.executable, '-I', str(script)],
                cwd=td,
                text=True,
                capture_output=True,
                timeout=timeout_s,
            )
        elapsed = time.perf_counter() - started
        passed = proc.returncode == 0 and 'HUMANEVAL_PASS' in proc.stdout
        if passed:
            sig, stage = 'pass', 'pass'
        else:
            sig, stage = classify_failure(task.prompt, proc.stdout, proc.stderr, False)
        return EvalResult(passed, sig, stage, elapsed, proc.returncode, False,
                          proc.stdout[-4000:], proc.stderr[-8000:])
    except subprocess.TimeoutExpired as exc:
        elapsed = time.perf_counter() - started
        out = exc.stdout.decode('utf-8', errors='replace') if isinstance(exc.stdout, bytes) else (exc.stdout or '')
        err = exc.stderr.decode('utf-8', errors='replace') if isinstance(exc.stderr, bytes) else (exc.stderr or '')
        return EvalResult(False, 'timeout', 'execution', elapsed, None, True, out[-4000:], err[-8000:])


def result_dict(result: EvalResult) -> dict:
    return asdict(result)
