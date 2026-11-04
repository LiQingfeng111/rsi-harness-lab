from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
import json


@dataclass
class MemoryRecord:
    round_index: int
    candidate_id: str
    component: str
    parent_version: int
    candidate_version: int
    validation_pass: int
    validation_total: int
    parent_validation_pass: int
    regressed_task_ids: list[str]
    accepted: bool
    reason: str
    evidence_signatures: list[str]


class ImprovementMemory:
    """Active improvement history.

    The reset arm deliberately instantiates a fresh active memory each round.
    A separate audit log outside this class preserves every record for inspection.
    """

    def __init__(self) -> None:
        self.records: list[MemoryRecord] = []

    def rejected_ids(self) -> set[str]:
        return {r.candidate_id for r in self.records if not r.accepted}

    def accepted_ids(self) -> set[str]:
        return {r.candidate_id for r in self.records if r.accepted}

    def summary(self) -> list[dict]:
        return [asdict(r) for r in self.records]

    def record(self, record: MemoryRecord) -> None:
        self.records.append(record)

    def clear(self) -> None:
        self.records.clear()

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.summary(), indent=2, ensure_ascii=False), encoding='utf-8')
