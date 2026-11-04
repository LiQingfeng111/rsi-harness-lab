from __future__ import annotations

import hashlib


def stable_seed(*parts: object) -> int:
    payload = '|'.join(map(str, parts)).encode('utf-8')
    return int(hashlib.sha256(payload).hexdigest()[:8], 16)
