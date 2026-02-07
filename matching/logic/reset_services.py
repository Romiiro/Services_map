from matching.db.utils import db_cursor

def reset_services():
    """
    Полностью очищает результаты авто- и ручного маппинга сервисов.
    RAW-таблицы не трогает.
    """

    with db_cursor(commit=True) as cur:
        cur.execute("DELETE FROM service_vms")
        cur.execute("DELETE FROM service_b_attributes")
        cur.execute("DELETE FROM service_sources")
        cur.execute("DELETE FROM services")

    return {"status": "ok"}
