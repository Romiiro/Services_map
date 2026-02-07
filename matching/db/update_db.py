from matching.db.utils import open_connection

def add_column_if_not_exists(cur, table: str, column: str, ddl: str):
    cur.execute(f"PRAGMA table_info({table})")
    cols = {row[1] for row in cur.fetchall()}
    if column not in cols:
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {ddl}")


def update_services_schema():
    conn = open_connection()
    cur = conn.cursor()

    add_column_if_not_exists(cur, "services", "has_vm", "has_vm INTEGER NOT NULL DEFAULT 0")
    add_column_if_not_exists(cur, "services", "vm_count", "vm_count INTEGER NOT NULL DEFAULT 0")
    add_column_if_not_exists(cur, "services", "vm_list", "vm_list TEXT")
    add_column_if_not_exists(cur, "services", "vapp_list", "vapp_list TEXT")

    add_column_if_not_exists(cur, "services", "created_from", "created_from TEXT")
    add_column_if_not_exists(cur, "services", "finalized", "finalized INTEGER NOT NULL DEFAULT 0")

    add_column_if_not_exists(cur, "services", "rto", "rto TEXT")
    add_column_if_not_exists(cur, "services", "rpo", "rpo TEXT")
    add_column_if_not_exists(cur, "services", "redundancy_level", "redundancy_level TEXT")
    add_column_if_not_exists(cur, "services", "notes", "notes TEXT")

    conn.commit()
    conn.close()


if __name__ == "__main__":
    update_services_schema()
    print("DB schema updated")
