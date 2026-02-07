from datetime import datetime

from matching.db.utils import open_connection

def confirm_service(payload: dict) -> dict:
    source_a_id = payload.get("source_a_id")
    source_b_ids = payload.get("source_b_ids", [])

    sla = payload.get("sla") or ""
    monitoring = 1 if payload.get("monitoring") else 0
    responsibles = payload.get("responsibles") or ""
    zabbix_name = payload.get("zabbix_name")

    if not source_a_id:
        raise ValueError("source_a_id required")

    conn = open_connection()
    cur = conn.cursor()
    try:
        # --- проверка A ---
        cur.execute("""
            SELECT processed
            FROM source_items
            WHERE source_type = 'A' AND source_id = ?
        """, (source_a_id,))
        row = cur.fetchone()

        if not row:
            raise ValueError("Source A not found")

        if row[0] == 1:
            raise ValueError("Service already confirmed")

        # --- raw A ---
        cur.execute("""
            SELECT
                name,
                code_ke,
                service_type,
                owner_ke,
                tech_owner_1,
                is_nma
            FROM raw_a
            WHERE source_a_id = ?
        """, (source_a_id,))
        a = cur.fetchone()

        if not a:
            raise ValueError("Raw A not found")

        name_a, code_ke, service_type, owner_ke, tech_owner_a, is_nma = a
        now = datetime.utcnow().isoformat()

        # --- создаём сервис ---
        cur.execute("""
            INSERT INTO services (
                service_name,
                zabbix_name,
                code_ke,
                service_type,
                source_a_id,
                is_nma,
                sla,
                monitoring,
                responsibles,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            name_a,
            zabbix_name,
            code_ke,
            service_type,
            source_a_id,
            is_nma,
            sla,
            monitoring,
            responsibles,
            now,
            now
        ))

        service_id = cur.lastrowid

        # --- привязка A ---
        cur.execute("""
            INSERT INTO service_sources (
                service_id, source_type, source_id, source_name
            )
            VALUES (?, 'A', ?, ?)
        """, (service_id, source_a_id, name_a))

        # --- обработка B ---
        for source_b_id in source_b_ids:
            cur.execute("""
                SELECT
                    name,
                    company,
                    subgroup,
                    description,
                    status,
                    responsible,
                    tech_owner
                FROM raw_b
                WHERE source_b_id = ?
            """, (source_b_id,))
            b = cur.fetchone()
            if not b:
                continue

            name_b, company, subgroup, description, status, resp_b, tech_owner_b = b

            cur.execute("""
                INSERT INTO service_sources (
                    service_id, source_type, source_id, source_name
                )
                VALUES (?, 'B', ?, ?)
            """, (service_id, source_b_id, name_b))

            cur.execute("""
                INSERT INTO service_b_attributes (
                    service_id,
                    source_b_id,
                    source_b_name,
                    subgroup,
                    description,
                    status
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                service_id,
                source_b_id,
                name_b,
                subgroup,
                description,
                status
            ))

            cur.execute("""
                UPDATE source_items
                SET processed = 1, service_id = ?
                WHERE source_type = 'B' AND source_id = ?
            """, (service_id, source_b_id))

        # --- фиксируем A ---
        cur.execute("""
            UPDATE source_items
            SET processed = 1, service_id = ?
            WHERE source_type = 'A' AND source_id = ?
        """, (service_id, source_a_id))

        conn.commit()
    finally:
        conn.close()

    return {"status": "ok", "service_id": service_id}


def exclude_service(service_id: int):
    conn = open_connection()
    cur = conn.cursor()

    # исключаем сервис
    cur.execute("""
        UPDATE services
        SET excluded = 1,
            updated_at = datetime('now')
        WHERE service_id = ?
    """, (service_id,))

    # исключаем все связанные источники A и B
    cur.execute("""
        UPDATE source_items
        SET excluded = 1
        WHERE service_id = ?
    """, (service_id,))

    conn.commit()
    conn.close()

    return {"status": "ok", "action": "exclude"}

def rollback_service(service_id: int):
    conn = open_connection()
    cur = conn.cursor()

    # помечаем сервис исключённым
    cur.execute("""
        DELETE FROM services
        WHERE service_id = ?
    """, (service_id,))

    # возвращаем связанные A/B обратно в обработку
    cur.execute("""
        UPDATE source_items
        SET
            processed = 0,
            service_id = NULL,
            excluded = 0
        WHERE service_id = ?
    """, (service_id,))

    conn.commit()
    conn.close()

    return {"status": "ok", "action": "rollback"}

def include_service(service_id: int):
    conn = open_connection()
    cur = conn.cursor()

    cur.execute("""
        UPDATE services
        SET excluded = 0,
            updated_at = datetime('now')
        WHERE service_id = ?
    """, (service_id,))

    conn.commit()
    conn.close()

    return {"status": "ok", "action": "include"}


def set_excluded(source_type: str, source_id: str, excluded: int):
    conn = open_connection()
    cur = conn.cursor()

    cur.execute("""
        UPDATE source_items
        SET excluded = ?
        WHERE source_type = ? AND source_id = ?
    """, (excluded, source_type, source_id))

    conn.commit()
    conn.close()