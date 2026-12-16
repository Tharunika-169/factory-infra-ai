"""Back up the SQLite databases safely (works while the program is writing) and keep the last N copies.

    python -m scripts.backup                       # data/reports.db and data/history.db -> data/backups/
    python -m scripts.backup --keep 14 --dest /mnt/backup
"""
import argparse
import sqlite3
from datetime import datetime
from pathlib import Path

DEFAULT_DBS = ("data/reports.db", "data/history.db")


def backup_db(src: Path, dest_dir: Path, keep: int = 7, now: datetime | None = None) -> Path | None:
    """Copy src with SQLite's own backup API (a consistent snapshot even mid-write). Returns the copy."""
    if not src.exists():
        return None
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    dest = dest_dir / f"{src.stem}-{stamp}{src.suffix}"
    source, target = sqlite3.connect(src), sqlite3.connect(dest)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    for old in sorted(dest_dir.glob(f"{src.stem}-*{src.suffix}"))[:-keep]:
        old.unlink()                                   # only our own old copies of THIS database
    return dest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default="data/backups")
    ap.add_argument("--keep", type=int, default=7)
    ap.add_argument("dbs", nargs="*", default=list(DEFAULT_DBS))
    a = ap.parse_args()
    for db in a.dbs:
        out = backup_db(Path(db), Path(a.dest), a.keep)
        print(f"{db}: {'backed up to ' + str(out) if out else 'not found, skipped'}")


if __name__ == "__main__":
    main()
