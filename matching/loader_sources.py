import pandas as pd
from datetime import datetime
from matching.db.utils import open_connection
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
SOURCES_DIR = BASE_DIR / "sources"
FILE_A = SOURCES_DIR / "confitem.xlsx"
FILE_B = SOURCES_DIR / "Список ИС.xlsx"


def load_sources():
    conn = open_connection()
    cur = conn.cursor()

    # --- очистка RAW таблиц ---
    cur.execute("DELETE FROM raw_a")
    cur.execute("DELETE FROM raw_b")

    now = datetime.utcnow().isoformat()

    # =========================
    # Таблица A → raw_a
    # =========================
    df_a = pd.read_excel(FILE_A)

    for _, row in df_a.iterrows():
        source_a_id = str(row.get("Id") or "").strip()
        name = str(row.get("Название") or "").strip()

        raw_nma = str(row.get("Является НМА", "")).strip().lower()

        is_nma = 1 if raw_nma == "да" else 0

        if not name:
            continue

        cur.execute("""
            INSERT INTO raw_a (
                source_a_id,
                code_ke,
                name,
                service_type,
                service_type_detail,
                owner_ke,
                tech_owner_1,
                is_nma,
                loaded_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            source_a_id,
            row.get("Код КЕ"),
            name,
            row.get("Тип"),
            row.get("Тип, подробно"),
            row.get("Владелец КЕ"),
            row.get("Технический владелец 1"),
            is_nma,
            now
        ))

        cur.execute("""
            INSERT OR IGNORE INTO source_items (
                source_type,
                source_id,
                source_name,
                processed
            )
            VALUES ('A', ?, ?, 0)
        """, (
            source_a_id,
            name
        ))

    # =========================
    # Таблица B → raw_b
    # =========================
    df_b = pd.read_excel(FILE_B)

    for _, row in df_b.iterrows():
        source_b_id = str(row.get("№") or "").strip()
        name = str(row.get("Наименование ИС") or "").strip()


        if not name:
            continue

        cur.execute("""
            INSERT INTO raw_b (
                source_b_id,
                name,
                company,
                subgroup,
                description,
                status,
                responsible,
                tech_owner,
                loaded_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            source_b_id,
            name,
            row.get("Предприя- тие"),
            row.get("Подгруппа"),
            row.get("Описание"),
            row.get("Статус"),
            row.get("Ответственный"),
            row.get("Технический владелец"),
            now
        ))

        cur.execute("""
            INSERT OR IGNORE INTO source_items (
                source_type,
                source_id,
                source_name,
                processed
            )
            VALUES ('B', ?, ?, 0)
        """, (
            source_b_id,
            name
        ))

    sync_source_items(cur)

    conn.commit()
    conn.close()


def sync_source_items(cur):
    """
    Синхронизирует source_items с raw_a и raw_b,
    не ломая подтверждённые (processed = 1).
    """

    # -------- A --------
    cur.execute("""
        SELECT source_a_id, name
        FROM raw_a
    """)
    raw_a_rows = cur.fetchall()

    for source_id, name in raw_a_rows:
        cur.execute("""
            SELECT id, processed
            FROM source_items
            WHERE source_type = 'A' AND source_id = ?
        """, (source_id,))

        row = cur.fetchone()

        if row:
            # запись уже есть → обновляем ТОЛЬКО имя
            cur.execute("""
                UPDATE source_items
                SET source_name = ?
                WHERE source_type = 'A' AND source_id = ?
            """, (name, source_id))
        else:
            # новая запись
            cur.execute("""
                INSERT INTO source_items (
                    source_type,
                    source_id,
                    source_name,
                    processed
                )
                VALUES ('A', ?, ?, 0)
            """, (source_id, name))

    # -------- B --------
    cur.execute("""
        SELECT source_b_id, name
        FROM raw_b
    """)
    raw_b_rows = cur.fetchall()

    for source_id, name in raw_b_rows:
        cur.execute("""
            SELECT id, processed
            FROM source_items
            WHERE source_type = 'B' AND source_id = ?
        """, (source_id,))

        row = cur.fetchone()

        if row:
            cur.execute("""
                UPDATE source_items
                SET source_name = ?
                WHERE source_type = 'B' AND source_id = ?
            """, (name, source_id))
        else:
            cur.execute("""
                INSERT INTO source_items (
                    source_type,
                    source_id,
                    source_name,
                    processed
                )
                VALUES ('B', ?, ?, 0)
            """, (source_id, name))


if __name__ == "__main__":
    load_sources()
    print("RAW sources and source_items loaded")
