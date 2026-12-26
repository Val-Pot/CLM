"""Consistent online SQLite backup (main database or command journal)."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

def backup(source: Path, destination_dir: Path) -> Path:
    if not source.is_file():
        raise FileNotFoundError(source)
    destination_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = destination_dir / f"{source.stem}-{stamp}.sqlite"
    with sqlite3.connect(f"file:{source}?mode=ro",uri=True,timeout=30) as src:
        with sqlite3.connect(target,timeout=30) as dst:
            src.backup(dst,pages=256,sleep=0.1)
            if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("backup integrity check failed")
    return target

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--source",type=Path,default=Path("/data/clm.sqlite"))
    parser.add_argument("--destination",type=Path,default=Path("/backups"))
    args=parser.parse_args()
    print(backup(args.source,args.destination))

if __name__=="__main__":
    main()
