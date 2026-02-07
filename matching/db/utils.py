import sqlite3
import json
from contextlib import contextmanager
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_DIR = BASE_DIR / "db"

DB_PATH = DB_DIR / "mapping.db"

def open_connection():
    return sqlite3.connect(DB_PATH)

def insert_match(name_a: str, name_b: str, match_type: str, score:int, extra: dict):
    conn = open_connection()
    cur = conn.cursor()

    cur.execute("""
    INSERT INTO matches (name_a, name_b, match_type, score, extra_json)
    VALUES (?, ?, ?, ?, ?)
    """, (name_a, name_b, match_type, score, json.dumps(extra, ensure_ascii=False)
          )
    )

    conn.commit()
    conn.close()

@contextmanager
def db_cursor(commit: bool = False):
    conn = open_connection()
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    try:
        yield cur
        if commit:
            conn.commit()
    finally:
        conn.close()