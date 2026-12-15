"""WAL-safe SQLite backup/restore to a NEW file. Never overwrite a database."""
import argparse
import os
import sqlite3
import tempfile
from pathlib import Path
from contextlib import closing

def verify(c):
    if c.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
        raise RuntimeError("Database integrity check failed")
    if c.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise RuntimeError("Database foreign key check failed")
    return c.execute("PRAGMA user_version").fetchone()[0]

def copy_database(source,destination):
    src=Path(source).resolve(strict=True)
    dst=Path(destination).absolute()
    if not src.is_file() or dst.exists() or dst.is_symlink():
        raise ValueError("Source must exist; destination must be a new file")
    fd,tmp=tempfile.mkstemp(prefix=".prettydarts-",suffix=".sqlite3",dir=dst.parent)
    os.close(fd)
    try:
        with closing(sqlite3.connect(src.as_uri()+"?mode=ro",uri=True,timeout=10)) as source_db,closing(sqlite3.connect(tmp,timeout=10)) as copy:
            source_db.backup(copy)
            copy.execute("PRAGMA journal_mode=DELETE")
            schema=verify(copy)
            copy.commit()
        with open(tmp,"rb") as handle:
            os.fsync(handle.fileno())
        # Never replace an existing destination, even if another process raced.
        os.link(tmp,dst)
        return schema
    finally:
        Path(tmp).unlink(missing_ok=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("destination")
    args=p.parse_args()
    print(f"Verified SQLite copy; schema {copy_database(args.source,args.destination)}")
