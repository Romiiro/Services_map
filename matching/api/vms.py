from fastapi import APIRouter, HTTPException
from matching.db.utils import db_cursor

router = APIRouter(prefix="/vm")


@router.post("/{vm_id}/add-service")
def add_service_to_vm(vm_id: int, payload: dict):
    service_id = payload.get("service_id")
    if not service_id:
        raise HTTPException(status_code=400, detail="service_id required")

    with db_cursor(commit=True) as cur:
        cur.execute("""
            INSERT OR IGNORE INTO service_vms (service_id, vm_id)
            VALUES (?, ?)
        """, (service_id, vm_id))

    return {"status": "ok"}


@router.post("/auto-map")
def auto_map_vm():
    from matching.logic.auto_map_vm import auto_map_vm_by_id

    created = auto_map_vm_by_id()
    return {"created_services": created}

@router.get("/{vm_id}")
def vm_details(vm_id: int):
    from matching.db.utils import db_cursor

    with db_cursor() as cur:
        cur.execute("""
            SELECT
                id,
                vm_name,
                dns_name,
                os,
                cluster_type,
                vapp,
                service_id,
                service_id_valid,
                cpu,
                ram,
                disk_structure,
                description,
                loaded_at
            FROM raw_c
            WHERE id = ?
        """, (vm_id,))

        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="VM not found")

        vm = dict(row)

        cur.execute("""
            SELECT
                s.service_id,
                s.service_name,
                s.finalized,
                s.sla,
                s.monitoring,
                s.rto,
                s.rpo
            FROM service_vms sv
            JOIN services s ON s.service_id = sv.service_id
            WHERE sv.vm_id = ?
        """, (vm_id,))

        services = [dict(r) for r in cur.fetchall()]

    return {
        "vm": vm,
        "services": services
    }

