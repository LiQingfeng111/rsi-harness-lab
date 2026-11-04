from __future__ import annotations

from pathlib import Path
import json
import sys
from .dataset import load_tasks, sha256_file
from .split import write_manifest


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    data_path = root / 'data' / 'HumanEval.jsonl'
    out = root / 'results' / 'split_manifest.json'
    manifest = write_manifest(data_path, out)
    print(json.dumps({
        'manifest': str(out),
        'data_sha256': sha256_file(data_path),
        'counts': manifest['counts'],
        'splits': manifest['splits'],
    }, indent=2))


if __name__ == '__main__':
    main()
