import sys

import pandas as pd

from matching.db.utils import open_connection, db_cursor
from datetime import datetime
from pathlib import Path

REQUIRED_COLUMNS = [
    "Имя сервиса",
    "ID сервиса",
    "vApp"
]

class ImportError(Exception):
    pass

def load_excel(path: str) -> pd.DataFrame:
    file_path = Path(path)

    if not file_path.exists():
        raise ImportError(f"File not found: {file_path}")

    if not file_path.is_file():
        raise ImportError(f"Not a file: {file_path}")

    df = pd.read_excel(path)

    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ImportError(f"Missing required columns: {missing}")

    df = df[REQUIRED_COLUMNS]

    for col in REQUIRED_COLUMNS:
        df[col] = df[col].astype(str).str.strip()

    df = df[
        (df["vApp"] != "") &
        (df["ID сервиса"] != "")
    ]

    return df

def import_vapp_map_from_excel(path):
    now = datetime.utcnow().isoformat()

    df = load_excel(path)

    records = [
        (row["vApp"], row["ID сервиса"], now)
        for _, row in df.iterrows()
    ]

    with db_cursor(commit=True) as cur:
        cur.execute("DELETE FROM vapp_map")
        cur.executemany("""
        INSERT INTO vapp_map (vapp, vapp_id, loaded_at)
        VALUES (?, ?, ?)
        """,
        records)

        return len(records)

