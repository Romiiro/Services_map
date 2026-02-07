from fastapi import APIRouter, HTTPException, Body
import sqlite3
from datetime import datetime

from matching.db.utils import open_connection
from matching.logic.logic import (
    confirm_service,
    exclude_service,
    rollback_service,
    include_service,
    set_excluded,
)
from matching.importers.import_vapp_map import (
    import_vapp_map_from_excel,
    ImportError,
)

router = APIRouter(prefix="/api")

# =========================================================
# A / B sources
# =========================================================

@router.get("/a")
def list_a():
    conn = open_connection()
    cur = conn.cursor()

    cur.execute("""
        SELECT
            si.id,
            ra.source_a_id,
            ra.name,
            ra.code_ke,
            ra.service_type,
            ra.owner_ke,
            ra.tech_owner_1,
            si.processed,
            si.service_id
        FROM source_items si
        JOIN raw_a ra
            ON ra.source_a_id = si.source_id
        WHERE si.source_type = 'A'
        ORDER BY si.processed ASC, ra.name
    """)

    rows = cur.fetchall()
    conn.close()
    return rows


@router.get("/a/{source_a_id}/matches")
def a_matches(source_a_id: str):
    conn = open_connection()
    cur = conn.cursor()

    cur.execute("""
        SELECT
            m.source_b_id,
            m.score,
            m.match_type,
            rb.name,
            rb.company,
            rb.subgroup,
            rb.status,
            rb.responsible,
            rb.tech_owner,
            ra.owner_ke,
            ra.tech_owner_1
        FROM matches m
        JOIN raw_b rb
            ON rb.source_b_id = m.source_b_id
        JOIN raw_a ra
            ON ra.source_a_id = m.source_a_id
        WHERE m.source_a_id = ?
          AND m.rejected = 0
          AND NOT EXISTS (
              SELECT 1
              FROM source_items si
              WHERE si.source_type = 'B'
                AND si.source_id = m.source_b_id
                AND si.excluded = 1
          )
        ORDER BY m.score DESC
    """, (source_a_id,))

    rows = cur.fetchall()
    conn.close()
    return rows


# =========================================================
# Matching decisions
# =========================================================

@router.post("/confirm")
def confirm(payload: dict):
    try:
        return confirm_service(payload)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/match/reject")
def reject_match(payload: dict):
    source_a_id = payload.get("source_a_id")
    source_b_id = payload.get("source_b_id")

    if not source_a_id or not source_b_id:
        raise HTTPException(status_code=400, detail="Invalid payload")

    conn = open_connection()
    cur = conn.cursor()

    cur.execute("""
        UPDATE matches
        SET rejected = 1
        WHERE source_a_id = ? AND source_b_id = ?
    """, (source_a_id, source_b_id))

    conn.commit()
    conn.close()

    return {"status": "ok"}


# =========================================================
# Details
# =========================================================

@router.get("/details/service/{service_id}")
def service_details(service_id: int):
    conn = open_connection()
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("""
        SELECT
            service_id,
            service_name,
            code_ke,
            service_type,
            is_nma,
            sla,
            monitoring,
            responsibles,
            created_at,
            updated_at
        FROM services
        WHERE service_id = ?
    """, (service_id,))
    service = cur.fetchone()

    if not service:
        conn.close()
        return {"error": "service not found"}

    cur.execute("""
        SELECT
            ra.source_a_id,
            ra.name,
            ra.code_ke,
            ra.service_type,
            ra.service_type_detail,
            ra.owner_ke,
            ra.tech_owner_1,
            ra.is_nma,
            ra.loaded_at
        FROM raw_a ra
        JOIN services s ON s.source_a_id = ra.source_a_id
        WHERE s.service_id = ?
    """, (service_id,))
    raw_a = cur.fetchone()

    cur.execute("""
        SELECT
            rb.source_b_id,
            rb.name,
            rb.company,
            rb.subgroup,
            rb.description,
            rb.status,
            rb.responsible,
            rb.tech_owner,
            rb.loaded_at
        FROM service_b_attributes sb
        JOIN raw_b rb ON rb.source_b_id = sb.source_b_id
        WHERE sb.service_id = ?
    """, (service_id,))
    raw_b = cur.fetchall()

    conn.close()

    return {
        "service": dict(service),
        "source_a": dict(raw_a) if raw_a else None,
        "source_b": [dict(r) for r in raw_b],
    }


@router.get("/details/source-a/{source_a_id}")
def source_a_details(source_a_id: str):
    conn = open_connection()
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("""
        SELECT *
        FROM raw_a
        WHERE source_a_id = ?
    """, (source_a_id,))
    raw_a = cur.fetchone()

    cur.execute("""
        SELECT
            rb.*
        FROM matches m
        JOIN raw_b rb ON rb.source_b_id = m.source_b_id
        WHERE m.source_a_id = ?
          AND m.rejected = 0
        ORDER BY m.score DESC
    """, (source_a_id,))
    raw_b = cur.fetchall()

    conn.close()

    return {
        "service": None,
        "source_a": dict(raw_a) if raw_a else None,
        "source_b": [dict(r) for r in raw_b],
    }


@router.get("/details/source-b/{source_b_id}")
def source_b_details(source_b_id: str):
    conn = open_connection()
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("""
        SELECT *
        FROM raw_b
        WHERE source_b_id = ?
    """, (source_b_id,))
    raw_b = cur.fetchone()

    conn.close()

    return {
        "service": None,
        "source_a": None,
        "source_b": [dict(raw_b)] if raw_b else [],
    }


# =========================================================
# Exclude / include
# =========================================================

@router.post("/source/exclude")
def exclude_source(payload: dict = Body(...)):
    source_type = payload.get("source_type")
    source_id = payload.get("source_id")

    if source_type not in ("A", "B") or not source_id:
        raise HTTPException(status_code=400, detail="Invalid payload")

    set_excluded(source_type, source_id, 1)
    return {"status": "ok"}


@router.post("/source/include")
def include_source(payload: dict = Body(...)):
    source_type = payload.get("source_type")
    source_id = payload.get("source_id")

    if source_type not in ("A", "B") or not source_id:
        raise HTTPException(status_code=400, detail="Invalid payload")

    set_excluded(source_type, source_id, 0)
    return {"status": "ok"}


@router.post("/services/{service_id}/rollback")
def rollback(service_id: int):
    rollback_service(service_id)
    return {"status": "ok"}


@router.post("/services/{service_id}/exclude")
def exclude(service_id: int):
    return exclude_service(service_id)


@router.post("/services/{service_id}/include")
def include_s(service_id: int):
    include_service(service_id)
    return {"status": "ok"}


# =========================================================
# Import
# =========================================================

@router.post("/import/vapp-map")
def import_vapp_map(payload: dict):
    path = payload.get("path")
    if not path:
        raise HTTPException(status_code=400, detail="path required")

    try:
        count = import_vapp_map_from_excel(path)
    except ImportError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        raise HTTPException(status_code=500, detail="Import failed")

    return {"imported": count}
