from fastapi import APIRouter, HTTPException
from matching.db.utils import db_cursor

router = APIRouter(prefix="/services")


@router.post("/{service_id}/add-vm")
def add_vm_to_service(service_id: int, payload: dict):
    vm_id = payload.get("vm_id")
    if not vm_id:
        raise HTTPException(status_code=400, detail="vm_id required")

    with db_cursor(commit=True) as cur:
        cur.execute("""
            INSERT OR IGNORE INTO service_vms (service_id, vm_id)
            VALUES (?, ?)
        """, (service_id, vm_id))

    return {"status": "ok"}


@router.post("/reset")
def reset_services():
    """
    ВРЕМЕННЫЙ эндпоинт.
    Чистит только результаты маппинга.
    RAW не трогает.
    """
    with db_cursor(commit=True) as cur:
        cur.execute("DELETE FROM service_vms")
        cur.execute("DELETE FROM service_b_attributes")
        cur.execute("DELETE FROM service_sources")
        cur.execute("DELETE FROM services")

    return {"status": "ok"}
