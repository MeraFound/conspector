"""Safe online backup of Conspector SQLite using SQLite backup API.
Run: .venv/bin/python deploy/backup_sqlite.py /path/to/backup.sqlite3
Only DB, not user photos/fonts; back those up separately.
"""
from __future__ import annotations
import sqlite3
import sys
from pathlib import Path

app_dir = Path(__file__).resolve().parent.parent
src = app_dir / 'data' / 'conspector.sqlite3'
if len(sys.argv) != 2:
    raise SystemExit('Usage: backup_sqlite.py DESTINATION.sqlite3')
dest = Path(sys.argv[1]).resolve()
if not src.exists():
    raise SystemExit(f'No database yet: {src}')
if dest == src.resolve():
    raise SystemExit('Destination must differ from source database')
dest.parent.mkdir(parents=True, exist_ok=True)
with sqlite3.connect(f'file:{src}?mode=ro', uri=True) as source:
    with sqlite3.connect(str(dest)) as target:
        source.backup(target)
print('Database snapshot saved:', dest)
