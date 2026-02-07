from fastapi import HTTPException
from starlette.responses import StreamingResponse
import sqlite3

from matching.loader_sources import load_sources
from matching.match_find import run_matching
from matching.migrate_decisions import migrate_db
from matching.db.models import init_db
from matching.db.utils import open_connection

from fastapi import FastAPI, Request, Form, Body
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from datetime import datetime
import pandas as pd
import io



app = FastAPI()
templates = Jinja2Templates(directory="templates")
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.on_event("startup")
def startup():
    init_db()
    migrate_db()
    load_sources()

    run_matching()

@app.post("/admin/reload")
def reload_data():
    load_sources()
    run_matching()
    return {"status": "reloaded"}


@app.get("/")
def index(request: Request):

    filter_type = request.query_params.get("type")
    q = request.query_params.get("q")

    conn = open_connection()
    cur = conn.cursor()

    cur.execute("""
          SELECT DISTINCT service_type
          FROM raw_a
          WHERE service_type IS NOT NULL AND service_type != ''
          ORDER BY service_type
      """)
    types = [row[0] for row in cur.fetchall()]

    sql = """
        SELECT
            si.source_id,
            ra.name,
            ra.code_ke,
            ra.service_type,
            ra.is_nma,
            si.processed
        FROM source_items si
        JOIN raw_a ra
            ON ra.source_a_id = si.source_id
        WHERE si.source_type = 'A'
            AND si.excluded = 0
    """

    params = []

    if filter_type:
        sql += " AND ra.service_type = ?"
        params.append(filter_type)

    filter_nma = request.query_params.get("is_nma")

    if filter_nma in ("0", "1"):
        sql += " AND ra.is_nma = ?"
        params.append(int(filter_nma))

    if q:
        sql += " AND ra.name LIKE ?"
        params.append(f"%{q}%")


    sql += """
        ORDER BY
            si.processed ASC,
            CASE
                WHEN EXISTS (
                    SELECT 1 FROM matches m
                    WHERE m.source_a_id = si.source_id
                    AND m.rejected = 0
                )
                THEN 0 ELSE 1
            END,
            (
                SELECT MAX(m.score)
                FROM matches m
                WHERE m.source_a_id = si.source_id
                AND m.rejected = 0
            ) DESC,
            ra.name
    """

    # список A
    cur.execute(sql, params)
    rows = cur.fetchall()

    cur.execute("""
           SELECT DISTINCT source_a_id
           FROM matches
           WHERE rejected = 0
       """)
    matched_ids = {row[0] for row in cur.fetchall()}

    conn.close()

    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "rows": rows,
            "matched_ids": matched_ids,
            "types": types,
            "current_type": filter_type,
            "current_nma": filter_nma,
            "page": "mapping",
            "export_url": "export"
        }
    )

@app.post("/decision")
def save_decision(
        name_a: str = Form(...),
        name_b: str = Form(...),
        decision: str = Form(...),
):
    conn = open_connection()
    cur = conn.cursor()

    cur.execute("""
        INSERT INTO decisions (name_a, name_b, decision, updated_at)
        VALUES (?, ?, ?, ?)
    """, (name_a, name_b, decision, datetime.utcnow().isoformat()
          ))

    conn.commit()
    conn.close()

    return RedirectResponse("/", status_code=303)

@app.get("/debug/matches")
def debug_matches():
    conn = open_connection()
    cur = conn.cursor()
    cur.execute("SELECT name_a, name_b, match_type, score FROM matches LIMIT 20")
    rows = cur.fetchall()
    conn.close()
    return rows

@app.post("/manual_mapping")
def manual_mapping(
        name_a: str = Form(...),
        name_b: str = Form(...),
        sla: str = Form(""),
        monitoring: bool = Form(False),
        responsible: str = Form(""),
):
    conn = open_connection()
    cur = conn.cursor()

    cur.execute("""
        INSERT INTO decisions (
            name_a, name_b, decisions, sla, monitoring, responsible, updated_at
        )
        VALUES (?, ?, 'approved', ?, ?, ?, ?)
    """, (name_a,
          name_b,
          sla,
          int(monitoring),
          responsible,
          datetime.utcnow().isoformat()
    ))

    conn.commit()
    conn.close()

    return RedirectResponse("/", status_code=303)

@app.get("/api/a")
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

@app.get("/api/a/{source_a_id}/matches")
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

@app.post("/api/confirm")
def confirm_service(payload: dict):
    source_a_id = payload.get("source_a_id")
    source_b_ids = payload.get("source_b_ids", [])

    sla = payload.get("sla") or ""
    monitoring = 1 if payload.get("monitoring") else 0
    manual_responsibles = payload.get("responsibles") or ""
    responsibles = manual_responsibles

    if not source_a_id:
        raise HTTPException(status_code=400, detail="source_a_id required")

    conn = open_connection()
    cur = conn.cursor()

    # --- проверяем A ---
    cur.execute("""
        SELECT processed
        FROM source_items
        WHERE source_type = 'A' AND source_id = ?
    """, (source_a_id,))
    row = cur.fetchone()

    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Source A not found")

    if row[0] == 1:
        conn.close()
        raise HTTPException(status_code=409, detail="Service already confirmed")

    # --- данные A ---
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
        conn.close()
        raise HTTPException(status_code=404, detail="Raw A not found")

    name_a, code_ke, service_type, owner_ke, tech_owner_a, is_nma = a

    now = datetime.utcnow().isoformat()

    zabbix_name = payload.get("zabbix_name") or None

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
        manual_responsibles,
        now,
        now
    ))

    service_id = cur.lastrowid

    # --- привязываем A ---
    cur.execute("""
        INSERT INTO service_sources (
            service_id,
            source_type,
            source_id,
            source_name
        )
        VALUES (?, 'A', ?, ?)
    """, (service_id, source_a_id, name_a))

    # --- обрабатываем B ---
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

        (
            name_b,
            company,
            subgroup,
            description,
            status,
            resp_b,
            tech_owner_b
        ) = b


        # привязка источника B
        cur.execute("""
            INSERT INTO service_sources (
                service_id,
                source_type,
                source_id,
                source_name
            )
            VALUES (?, 'B', ?, ?)
        """, (service_id, source_b_id, name_b))

        # атрибуты B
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

        # фиксируем B
        cur.execute("""
            UPDATE source_items
            SET processed = 1, service_id = ?
            WHERE source_type = 'B' AND source_id = ?
        """, (service_id, source_b_id))

    # --- обновляем responsibles ---
    cur.execute("""
        UPDATE services
        SET responsibles = ?
        WHERE service_id = ?
    """, (responsibles, service_id))

    # --- фиксируем A ---
    cur.execute("""
        UPDATE source_items
        SET processed = 1, service_id = ?
        WHERE source_type = 'A' AND source_id = ?
    """, (service_id, source_a_id))

    conn.commit()
    conn.close()

    return {
        "status": "ok",
        "service_id": service_id
    }

@app.get("/services")
def services_page(request: Request):
    q = request.query_params.get("q")
    type_filter = request.query_params.get("type")
    nma_filter = request.query_params.get("is_nma")

    conn = open_connection()
    cur = conn.cursor()

    cur.execute("""
          SELECT DISTINCT service_type
          FROM raw_a
          WHERE service_type IS NOT NULL AND service_type != ''
          ORDER BY service_type
      """)
    types = [row[0] for row in cur.fetchall()]

    sql = """
        SELECT
            s.service_id,
            s.service_name,
            s.zabbix_name,
            s.code_ke,
            s.service_type,
            s.is_nma,
            s.sla,
            s.monitoring,
            s.responsibles
        FROM services s
        WHERE s.excluded = 0
    """

    params = []

    if q:
        sql += " AND s.service_name LIKE ?"
        params.append(f"%{q}%")

    if type_filter:
        sql += " AND s.service_type = ?"
        params.append(type_filter)

    if nma_filter in ("0", "1"):
        sql += " AND s.is_nma = ?"
        params.append(int(nma_filter))

    sla_filter = request.query_params.get("has_sla")

    if sla_filter == "1":
        sql += " AND s.sla IS NOT NULL AND s.sla != ''"
    elif sla_filter == "0":
        sql += " AND (s.sla IS NULL OR s.sla = '')"

    resp_filter = request.query_params.get("has_resp")

    if resp_filter == "1":
        sql += " AND s.responsibles IS NOT NULL AND s.responsibles != ''"
    elif resp_filter == "0":
        sql += " AND (s.responsibles IS NULL OR s.responsibles = '')"

    mon_filter = request.query_params.get("monitoring")

    if mon_filter in ("0", "1"):
        sql += " AND s.monitoring = ?"
        params.append(int(mon_filter))

    sql += " ORDER BY s.service_name"

    cur.execute(sql, params)

    services = cur.fetchall()

    # подтягиваем B-источники
    cur.execute("""
        SELECT
            sb.service_id,
            sb.source_b_name,
            sb.subgroup,
            sb.status
        FROM service_b_attributes sb
    """)

    b_rows = cur.fetchall()
    conn.close()

    b_by_service = {}
    for service_id, name_b, subgroup, status in b_rows:
        b_by_service.setdefault(service_id, []).append({
            "name": name_b,
            "subgroup": subgroup,
            "status": status,
        })

    return templates.TemplateResponse(
        "services.html",
        {
            "request": request,
            "services": services,
            "b_by_service": b_by_service,
            "types": types,
            "current_type": request.query_params.get("type"),
            "current_nma": request.query_params.get("is_nma"),
            "page": "services",
            "export_url": "export"
        }
    )

@app.get("/services/{service_id}")
def edit_service_page(service_id: int, request: Request):
    conn = open_connection()
    cur = conn.cursor()

    cur.execute("""
        SELECT
            service_id,
            service_name,
            zabbix_name,
            sla,
            monitoring,
            responsibles
        FROM services
        WHERE service_id = ?
    """, (service_id,))

    service = cur.fetchone()
    conn.close()

    if not service:
        return {"error": "service not found"}

    return templates.TemplateResponse(
        "service_edit.html",
        {
            "request": request,
            "service": service
        }
    )

from fastapi import Form

@app.post("/services/{service_id}")
def update_service(
    service_id: int,
    service_name: str = Form(...),
    zabbix_name: str = Form(""),
    sla: str = Form(""),
    monitoring: str = Form(None),
    responsibles: str = Form(""),
):
    monitoring_value = 1 if monitoring == "on" else 0

    conn = open_connection()
    cur = conn.cursor()

    cur.execute("""
        UPDATE services
        SET
            service_name = ?,
            zabbix_name = ?
            sla = ?,
            monitoring = ?,
            responsibles = ?,
            updated_at = datetime('now')
        WHERE service_id = ?
    """, (
        service_name,
        zabbix_name,
        sla,
        monitoring_value,
        responsibles,
        service_id
    ))

    conn.commit()
    conn.close()

    return RedirectResponse(
        url="/services",
        status_code=303
    )


@app.get("/b-unmapped")
def b_unmapped_page(request: Request):
    conn = open_connection()
    cur = conn.cursor()

    # все B
    cur.execute("""
        SELECT
            rb.source_b_id,
            rb.name,
            rb.company,
            rb.subgroup,
            rb.status
        FROM raw_b rb
        JOIN source_items si 
            ON si.source_type = 'B'
            AND si.source_id = rb.source_b_id
        WHERE si.excluded = 0
    """)
    all_b = cur.fetchall()

    # B, которые реально используются в сервисах
    cur.execute("""
        SELECT DISTINCT source_b_id
        FROM service_b_attributes
    """)
    used_b_ids = {row[0] for row in cur.fetchall()}

    # B, которые участвовали в matching
    cur.execute("""
        SELECT DISTINCT source_b_id
        FROM matches
    """)
    matched_b_ids = {row[0] for row in cur.fetchall()}

    conn.close()

    result = []

    for source_b_id, name, company, subgroup, status in all_b:
        if source_b_id in used_b_ids:
            continue  # уже используется — не интересует

        if source_b_id in matched_b_ids:
            reason = "matched but rejected"
        else:
            reason = "never matched"

        result.append({
            "source_b_id": source_b_id,
            "name": name,
            "company": company,
            "subgroup": subgroup,
            "status": status,
            "reason": reason
        })

    return templates.TemplateResponse(
        "b_unmapped.html",
        {
            "request": request,
            "items": result,
            "page": "b-unmapped"
        }
    )

@app.get("/export")
def export_services():
    conn = open_connection()
    cur = conn.cursor()

    # сервисы
    cur.execute("""
        SELECT
            s.service_id,
            s.service_name,
            s.code_ke,
            s.service_type,
            s.sla,
            s.monitoring,
            s.responsibles
        FROM services s
        WHERE s.excluded = 0
        ORDER BY s.service_name
    """)
    services = cur.fetchall()

    # B-атрибуты
    cur.execute("""
        SELECT
            service_id,
            source_b_name,
            subgroup,
            status
        FROM service_b_attributes
    """)
    b_rows = cur.fetchall()
    conn.close()

    b_by_service = {}
    for service_id, name, subgroup, status in b_rows:
        b_by_service.setdefault(service_id, []).append(
            f"{name} ({subgroup}, {status})"
        )

    rows = []
    for s in services:
        service_id = s[0]
        rows.append({
            "Service name": s[1],
            "Code KE": s[2],
            "Type": s[3],
            "SLA": s[4],
            "Monitoring": "yes" if s[5] else "no",
            "Responsibles": s[6],
            "Sources B": "; ".join(b_by_service.get(service_id, []))
        })

    df = pd.DataFrame(rows)

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Services")

    output.seek(0)

    return StreamingResponse(
        output,
        media_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        headers={
            "Content-Disposition": "attachment; filename=services.xlsx"
        }
    )

@app.post("/api/match/reject")
def reject_match(payload: dict):
    source_a_id = payload.get("source_a_id")
    source_b_id = payload.get("source_b_id")

    conn = open_connection()
    cur = conn.cursor()

    print("REJECT:", source_a_id, source_b_id)

    cur.execute("""
        UPDATE matches
        SET rejected = 1
        WHERE source_a_id = ? AND source_b_id = ?
    """, (source_a_id, source_b_id))

    conn.commit()
    conn.close()

    return {"status": "ok"}

@app.get("/api/details/service/{service_id}")
def service_details(service_id: int):
    conn = open_connection()
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # --- service ---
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
    service = dict(service) if service else None

    if not service:
        conn.close()
        return {"error": "service not found"}

    # --- raw A ---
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
    raw_a = dict(raw_a) if raw_a else None

    # --- raw B ---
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
    raw_b = [dict(row) for row in raw_b] if raw_b else []

    conn.close()

    return {
        "service": service,
        "source_a": raw_a,
        "source_b": raw_b
    }

@app.get("/api/details/source-a/{source_a_id}")
def source_a_details(source_a_id: str):
    conn = open_connection()
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # raw A
    cur.execute("""
        SELECT
            source_a_id,
            name,
            code_ke,
            service_type,
            service_type_detail,
            owner_ke,
            tech_owner_1,
            is_nma,
            loaded_at
        FROM raw_a
        WHERE source_a_id = ?
    """, (source_a_id,))
    raw_a = cur.fetchone()

    # matches B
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
        "source_b": [dict(r) for r in raw_b]
    }

@app.get("/api/details/source-b/{source_b_id}")
def source_b_details(source_b_id: str):
    conn = open_connection()
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("""
        SELECT
            source_b_id,
            name,
            company,
            subgroup,
            description,
            status,
            responsible,
            tech_owner,
            loaded_at
        FROM raw_b
        WHERE source_b_id = ?
    """, (source_b_id,))
    raw_b = cur.fetchone()

    conn.close()

    return {
        "service": None,
        "source_a": None,
        "source_b": [dict(raw_b)] if raw_b else []
    }



@app.post("/api/source/exclude")
def exclude_source(payload: dict = Body(...)):
    source_type = payload.get("source_type")
    source_id = payload.get("source_id")

    if source_type not in ("A", "B") or not source_id:
        raise HTTPException(status_code=400, detail="Invalid payload")

    set_excluded(source_type, source_id, 1)

    return {"status": "ok"}

@app.post("/api/source/include")
def include_source(payload: dict = Body(...)):
    source_type = payload.get("source_type")
    source_id = payload.get("source_id")

    if source_type not in ("A", "B") or not source_id:
        raise HTTPException(status_code=400, detail="Invalid payload")

    set_excluded(source_type, source_id, 0)

    return {"status": "ok"}

@app.post("/api/services/{service_id}/rollback")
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

@app.post("/api/services/{service_id}/exclude")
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


@app.get("/api/excluded/a")
def excluded_a():
    conn = open_connection()
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("""
        SELECT
            ra.source_a_id,
            ra.name,
            ra.code_ke,
            ra.service_type,
            ra.is_nma,
            ra.loaded_at
        FROM raw_a ra
        JOIN source_items si
          ON si.source_type = 'A'
         AND si.source_id = ra.source_a_id
        WHERE si.excluded = 1
        ORDER BY ra.name
    """)

    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    return rows

@app.get("/api/excluded/b")
def excluded_b():
    conn = open_connection()
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("""
        SELECT
            rb.source_b_id,
            rb.name,
            rb.company,
            rb.subgroup,
            rb.status,
            rb.loaded_at
        FROM raw_b rb
        JOIN source_items si
          ON si.source_type = 'B'
         AND si.source_id = rb.source_b_id
        WHERE si.excluded = 1
        ORDER BY rb.name
    """)

    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    return rows

@app.get("/api/services/excluded")
def excluded_services():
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
            updated_at
        FROM services
        WHERE excluded = 1
        ORDER BY service_name
    """)

    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    return rows

@app.post("/api/services/{service_id}/include")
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

@app.get("/excluded/a")
def excluded_a_page(request: Request):
    return templates.TemplateResponse(
        "excluded_a.html",
        {
            "request": request,
            "page": "excluded_a"
        }
    )

@app.get("/excluded/b")
def excluded_b_page(request: Request):
    return templates.TemplateResponse(
        "excluded_b.html",
        {
            "request": request,
            "page": "excluded_b"
        }
    )

@app.get("/excluded/services")
def excluded_b_page(request: Request):
    return templates.TemplateResponse(
        "excluded_services.html",
        {
            "request": request,
            "page": "excluded_services"
        }
    )
