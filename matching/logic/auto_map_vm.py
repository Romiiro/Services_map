from datetime import datetime
from matching.db.utils import db_cursor

def auto_map_vm_by_id() -> int:
    """
    Автоматически мапит VM в сервисы по source_a_id.
    Один сервис — много VM.
    """

    now = datetime.utcnow().isoformat()
    created_services = 0
    linked_vms = 0

    with db_cursor(commit=True) as cur:
        # кандидаты VM → A
        cur.execute("""
            SELECT
                c.id          AS vm_id,
                c.service_id  AS source_a_id,
                a.name        AS service_name,
                a.code_ke,
                a.service_type,
                a.is_nma
            FROM raw_c c
            JOIN raw_a a
              ON a.source_a_id = c.service_id
            WHERE c.service_id_valid = 1
        """)

        rows = cur.fetchall()

        for r in rows:
            # 1. ищем сервис
            cur.execute("""
                SELECT service_id
                FROM services
                WHERE source_a_id = ?
            """, (r["source_a_id"],))

            row = cur.fetchone()

            if row:
                service_id = row["service_id"]
            else:
                # 2. создаём сервис один раз
                cur.execute("""
                    INSERT INTO services (
                        service_name,
                        code_ke,
                        service_type,
                        source_a_id,
                        is_nma,
                        created_from,
                        finalized,
                        created_at,
                        updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, 'VM', 0, ?, ?)
                """, (
                    r["service_name"],
                    r["code_ke"],
                    r["service_type"],
                    r["source_a_id"],
                    r["is_nma"],
                    now,
                    now
                ))

                service_id = cur.lastrowid
                created_services += 1

            # 3. привязываем VM к сервису
            cur.execute("""
                INSERT OR IGNORE INTO service_vms (
                    service_id,
                    vm_id
                )
                VALUES (?, ?)
            """, (service_id, r["vm_id"]))

            linked_vms += 1

    return created_services
