from matching.db.utils import open_connection
from matching.schema import SCHEMA_VERSION

def init_db():
    conn = open_connection()
    cur = conn.cursor()

    cur.executescript("""
    -- =========================
    -- Версия схемы
    -- =========================
    CREATE TABLE IF NOT EXISTS schema_version (
        version INTEGER NOT NULL
    );
        
    -- =========================
    -- Итоговый реестр сервисов
    -- =========================
    CREATE TABLE IF NOT EXISTS services (
        service_id     INTEGER PRIMARY KEY AUTOINCREMENT,
        service_name   TEXT NOT NULL,
        zabbix_name    TEXT,
    
        code_ke        TEXT,
        service_type   TEXT,
        source_a_id    TEXT,
        is_nma         INTEGER NOT NULL DEFAULT 0,
    
        sla            TEXT,
        monitoring     INTEGER,
        responsibles   TEXT,
    
        -- VM-срез
        has_vm         INTEGER NOT NULL DEFAULT 0,
        vm_count       INTEGER NOT NULL DEFAULT 0,
        vm_list        TEXT,
        vapp_list      TEXT,
    
        -- происхождение и стадия
        created_from  TEXT,
        finalized     INTEGER NOT NULL DEFAULT 0,
    
        -- принятие решений
        rto            TEXT,
        rpo            TEXT,
        redundancy_level TEXT,
        notes          TEXT,
    
        description    TEXT,
        excluded       INTEGER NOT NULL DEFAULT 0,
    
        created_at     TEXT NOT NULL,
        updated_at     TEXT NOT NULL
    );

    -- =========================
    -- Привязка источников
    -- =========================
    CREATE TABLE IF NOT EXISTS service_sources (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        service_id     INTEGER NOT NULL,

        source_type    TEXT NOT NULL CHECK (source_type IN ('A', 'B')),
        source_id      TEXT,
        source_name    TEXT NOT NULL,

        FOREIGN KEY (service_id) REFERENCES services(service_id)
    );

    -- =========================
    -- Атрибуты из B (отдельно)
    -- =========================
    CREATE TABLE IF NOT EXISTS service_b_attributes (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        service_id     INTEGER NOT NULL,

        source_b_id    TEXT,
        source_b_name  TEXT NOT NULL,

        subgroup       TEXT,
        description    TEXT,
        status         TEXT,

        FOREIGN KEY (service_id) REFERENCES services(service_id)
    );

    -- =========================
    -- Управление процессом
    -- =========================
    CREATE TABLE IF NOT EXISTS source_items (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,

        source_type    TEXT NOT NULL CHECK (source_type IN ('A', 'B')),
        source_id      TEXT,
        source_name    TEXT NOT NULL,

        processed      INTEGER NOT NULL DEFAULT 0,
        excluded       INTEGER NOT NULL DEFAULT 0,
        service_id     INTEGER,

        FOREIGN KEY (service_id) REFERENCES services(service_id),
        UNIQUE (source_type, source_id)
    );

    -- =========================
    -- RAW таблица A
    -- =========================
    CREATE TABLE IF NOT EXISTS raw_a (
        id                  INTEGER PRIMARY KEY AUTOINCREMENT,

        source_a_id         TEXT,
        code_ke             TEXT,
        name                TEXT NOT NULL,

        service_type        TEXT,
        service_type_detail TEXT,

        owner_ke            TEXT,
        tech_owner_1        TEXT,
        
        is_nma              INTEGER NOT NULL DEFAULT 0,
        excluded            INTEGER NOT NULL DEFAULT 0,
        
        loaded_at           TEXT NOT NULL
    );

    -- =========================
    -- RAW таблица B
    -- =========================
    CREATE TABLE IF NOT EXISTS raw_b (
        id                  INTEGER PRIMARY KEY AUTOINCREMENT,

        source_b_id         TEXT,
        name                TEXT NOT NULL,
        company             TEXT,

        subgroup            TEXT,
        description         TEXT,
        status              TEXT,

        responsible         TEXT,
        tech_owner          TEXT,
        
        excluded            INTEGER NOT NULL DEFAULT 0,

        loaded_at           TEXT NOT NULL
    );

    -- =========================
    -- Временная таблица matching
    -- =========================
    CREATE TABLE IF NOT EXISTS matches (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        source_a_id    TEXT NOT NULL,
        source_b_id    TEXT NOT NULL,
        score          INTEGER,
        match_type     TEXT,
        rejected       INTEGER NOT NULL DEFAULT 0,
        created_at     TEXT NOT NULL
    );
    
    CREATE TABLE IF NOT EXISTS match_logs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,

    source_a_id     TEXT NOT NULL,
    source_b_id     TEXT NOT NULL,

    name_score      INTEGER,
    owner_score     INTEGER,
    company_score   INTEGER,
    final_score     INTEGER,

    match_type      TEXT,
    created_at      TEXT NOT NULL
    );
    
    -- =========================
    -- RAW таблица C (Virtual Machines)
    -- =========================
     CREATE TABLE IF NOT EXISTS raw_c (
        id                INTEGER PRIMARY KEY AUTOINCREMENT,

        vm_name            TEXT NOT NULL,
        dns_name           TEXT,
        os                 TEXT,

        cluster_type       TEXT,
        vapp               TEXT,

        service_id         TEXT,
        service_id_valid   INTEGER NOT NULL DEFAULT 0,

        cpu                TEXT,
        ram                TEXT,
        disk_structure     TEXT,
        description        TEXT,

        loaded_at          TEXT NOT NULL
    );
    
    -- =========================
    -- Справочник vApp
    -- =========================
    CREATE TABLE IF NOT EXISTS vapp_map (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
    
        vapp        TEXT NOT NULL,
        vapp_id     TEXT NOT NULL,
    
        loaded_at   TEXT NOT NULL,
    
        UNIQUE (vapp, vapp_id)
    );
    
    CREATE TABLE IF NOT EXISTS service_vms (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        service_id INTEGER NOT NULL,
        vm_id      INTEGER NOT NULL,
    
        UNIQUE(service_id, vm_id),
        FOREIGN KEY (service_id) REFERENCES services(service_id)
    );
    
    CREATE UNIQUE INDEX IF NOT EXISTS ux_matches_ab
    ON matches(source_a_id, source_b_id);
    """)

    cur.execute("SELECT COUNT(*) FROM schema_version")
    if cur.fetchone()[0] == 0:
        cur.execute("INSERT INTO schema_version (version) VALUES (?)", (SCHEMA_VERSION,))

    conn.commit()
    conn.close()
