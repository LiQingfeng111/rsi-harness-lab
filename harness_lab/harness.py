from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable
import hashlib
import json


@dataclass(frozen=True)
class HarnessEdit:
    edit_id: str
    component: str
    target_signatures: tuple[str, ...]
    text: str

    @property
    def digest(self) -> str:
        payload = json.dumps(self.__dict__, sort_keys=True, ensure_ascii=False).encode('utf-8')
        return hashlib.sha256(payload).hexdigest()[:12]


@dataclass
class HarnessState:
    version: int = 0
    edit_ids: tuple[str, ...] = field(default_factory=tuple)
    instructions: tuple[str, ...] = field(default_factory=tuple)

    def extended(self, edit: HarnessEdit) -> 'HarnessState':
        if edit.edit_id in self.edit_ids:
            return HarnessState(self.version, self.edit_ids, self.instructions)
        return HarnessState(
            version=self.version + 1,
            edit_ids=self.edit_ids + (edit.edit_id,),
            instructions=self.instructions + (edit.text,),
        )

    @property
    def fingerprint(self) -> str:
        payload = json.dumps({'edit_ids': self.edit_ids, 'instructions': self.instructions}, sort_keys=True)
        return hashlib.sha256(payload.encode('utf-8')).hexdigest()[:12]

    def system_prompt(self) -> str:
        base = (
            'You are a Python code-completion engine. Complete the provided HumanEval function. '
            'Return executable Python only. Keep the exact function name and signature. '
            'Do not include tests, explanations, markdown fences, or text before/after the code.'
        )
        if not self.instructions:
            return base
        lessons = '\n'.join(f'- {line}' for line in self.instructions)
        return f'{base}\nApply these generic implementation lessons:\n{lessons}'


BASE_HARNESS = HarnessState()
