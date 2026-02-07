from fastapi import APIRouter, Request
from fastapi.templating import Jinja2Templates

from matching.db.utils import open_connection
from matching.db.utils import db_cursor

router = APIRouter()
templates = Jinja2Templates(directory="matching/templates")

@router.get("/")
def index(request: Request):
    filter_type = request.query_params.get("type")
    q = request.query_params.get("q")
    filter_nma = request.query_params.get("is_nma")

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

@router.get("/services")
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

@router.get("/b-unmapped")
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

@router.get("/excluded/a")
def excluded_a_page(request: Request):
    return templates.TemplateResponse(
        "excluded_a.html",
        {
            "request": request,
            "page": "excluded_a"
        }
    )

@router.get("/excluded/b")
def excluded_b_page(request: Request):
    return templates.TemplateResponse(
        "excluded_b.html",
        {
            "request": request,
            "page": "excluded_b"
        }
    )

@router.get("/excluded/services")
def excluded_services_page(request: Request):
    return templates.TemplateResponse(
        "excluded_services.html",
        {
            "request": request,
            "page": "excluded_services"
        }
    )

@router.get("/vms")
def vm_page(request: Request):
    from matching.db.utils import db_cursor

    with db_cursor() as cur:
        cur.execute("""
            SELECT
                c.id                AS vm_id,
                c.vm_name,
                c.vapp,
                c.cluster_type      AS cluster,
                c.service_id        AS sid,
                c.service_id_valid  AS sid_valid,
                s.service_name,
                s.finalized,
                s.rto,
                s.rpo
            FROM raw_c c
            LEFT JOIN service_vms sv
                ON sv.vm_id = c.id
            LEFT JOIN services s
                ON s.service_id = sv.service_id
            GROUP BY c.id
            ORDER BY c.vm_name
        """)

        rows = [dict(r) for r in cur.fetchall()]

    return templates.TemplateResponse(
        "vm.html",
        {
            "request": request,
            "rows": rows,
            "page": "vmы",
            "title": "Virtual Machines",
        }
    )