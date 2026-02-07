from matching.db.utils import open_connection

from matching.schema import SCHEMA_VERSION

def migrate_db():
    conn = open_connection()
    cur = conn.cursor()

    cur.execute("SELECT version FROM schema_version")
    row = cur.fetchone()
    if not row:
        raise RuntimeError("schema_version table missing")

    current = row[0]

    if current == SCHEMA_VERSION:
        return

    if current > SCHEMA_VERSION:
        raise RuntimeError(
            f"DB schema version {current} > code version {SCHEMA_VERSION}"
        )
    if current < SCHEMA_VERSION:
        cur.execute("""ALTER TABLE services
            ADD COLUMN is_nma INTEGER NOT NULL DEFAULT 0;""")

    cur.execute(
        "UPDATE schema_version SET version = ?",
        (SCHEMA_VERSION,)
    )

    conn.commit()
    conn.close()