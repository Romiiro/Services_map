import csv
import uuid
from pathlib import Path
from datetime import datetime

from matching.db.utils import db_cursor

REQUIRED_COLUMNS = [
    "NameVM",
    "DNSNameVM",
    "OS",
    "TmkClusterType",
    "TmkConfItemId",
    "vAPP",
    "TmkCPU",
    "TmkRAM",
    "TmkDiskStructure",
    "Discription",
]

class ImportError(Exception):
    pass

def is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except Exception:
        return False

def import_vm_csv(path: str) -> int:
    file_path = Path(path)
    if not file_path.exists():
        raise ImportError(f"File not found: {file_path}")

    if not file_path.is_file():
        raise ImportError(f"Not a file: {file_path}")

    now = datetime.utcnow().isoformat()
    records = []

    with open(file_path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(
            f,
            delimiter=";",
            quotechar='"')
        print(reader.fieldnames)
        missing = [c for c in REQUIRED_COLUMNS if c not in reader.fieldnames]
        if missing:
            raise ImportError(f"Missing required columns: {missing}")

        for row in reader:
            service_id = (row["TmkConfItemId"]).strip()

            service_id_valid = 1 if is_uuid(service_id) else 0

            records.append((
                str(row["NameVM"]).strip(),  # vm_name
                str(row["DNSNameVM"]).strip(),  # dns_name
                str(row["Discription"]).strip(),  # description
                str(row["vAPP"]).strip(),  # vapp
                str(service_id),  # service_id
                service_id_valid,  # service_id_valid
                str(row["OS"]).strip(),  # os
                str(row["TmkClusterType"]).strip(),  # cluster_type
                str(row["TmkCPU"]).strip(),  # cpu
                str(row["TmkRAM"]).strip(),  # ram
                str(row["TmkDiskStructure"]).strip(),  # disk_structure
                now,
            ))

    with db_cursor(commit=True) as cur:
        cur.execute("DELETE FROM raw_c")
        cur.executemany(
            """
            INSERT INTO raw_c (
                vm_name,
                dns_name,
                description,
                vapp,
                service_id,
                service_id_valid,
                os,
                cluster_type,
                cpu,
                ram,
                disk_structure,
                loaded_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            records
        )

    return len(records)
