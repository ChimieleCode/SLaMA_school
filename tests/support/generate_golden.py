"""
Regenerates tests/support/golden/*.json from the CURRENT source.

Run only when a numerical change is intended and reviewed:
    .venv/bin/python -m tests.support.generate_golden [name ...]

Added before the refactor as a regression net (commit 23d2015); unchanged since.
"""
import json
import sys
import time

from tests.support import fixtures as fx
from tests.support import snapshots


def main(names: list[str]) -> None:
    fx.GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    selected = names or list(snapshots.SNAPSHOTS)
    for name in selected:
        start = time.perf_counter()
        data = snapshots.SNAPSHOTS[name]()
        path = fx.GOLDEN_DIR / f'{name}.json'
        path.write_text(json.dumps(data, separators=(',', ':'), allow_nan=False))
        print(f'{name:22s} {path.stat().st_size / 1024:8.1f} KiB  {time.perf_counter() - start:6.1f}s')


if __name__ == '__main__':
    main(sys.argv[1:])
