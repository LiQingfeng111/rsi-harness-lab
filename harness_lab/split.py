from __future__ import annotations

import json
from pathlib import Path
from .dataset import family_assignments, load_tasks, sha256_file


def build_manifest(data_path: Path) -> dict:
    tasks = load_tasks(data_path)
    splits = {name: [t.task_id for t in tasks if t.split == name] for name in ('evolution', 'validation', 'test')}
    families = {}
    for family, ids in family_assignments().items():
        family_tasks = [t for t in tasks if t.family == family]
        families[family] = {
            'task_ids': [t.task_id for t in family_tasks],
            'evolution': [t.task_id for t in family_tasks if t.split == 'evolution'],
            'validation': [t.task_id for t in family_tasks if t.split == 'validation'],
            'test': [t.task_id for t in family_tasks if t.split == 'test'],
        }
    return {
        'dataset': 'HumanEval',
        'source': 'https://github.com/openai/human-eval',
        'data_sha256': sha256_file(data_path),
        'selection_method': 'ten predeclared semantic families x six tasks; sorted-position split 3/1/2',
        'counts': {k: len(v) for k, v in splits.items()},
        'splits': splits,
        'families': families,
        'leakage_controls': [
            'held-out tasks never used to propose, accept, or roll back edits',
            'each family appears in all three splits',
            'status assignment is independent of model performance',
        ],
    }


def write_manifest(data_path: Path, out_path: Path) -> dict:
    manifest = build_manifest(data_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding='utf-8')
    return manifest
