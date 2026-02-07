import re
from datetime import datetime
from rapidfuzz import fuzz
from matching.db.utils import open_connection


FUZZY_THRESHOLD = 70
STRONG_THRESHOLD = 95


# -------------------------
# Нормализация
# -------------------------

def normalize_name(value: str) -> str:
    if not value:
        return ""

    value = value.lower().strip()
    value = re.sub(r"[^a-zа-я0-9 ]", " ", value)
    value = re.sub(r"\s+", " ", value)

    tokens = value.split(" ")
    tokens = [t for t in tokens if t]
    tokens.sort()

    return " ".join(tokens)


def normalize_person(value: str) -> dict:
    if not value:
        return {"last": "", "initials": ""}

    value = value.lower()
    value = re.sub(r"[^\w\s]", " ", value)
    value = re.sub(r"\s+", " ", value).strip()

    parts = value.split(" ")
    if not parts:
        return {"last": "", "initials": ""}

    last = parts[0]
    initials = ""

    for p in parts[1:]:
        initials += p

    return {"last": last, "initials": initials}


# -------------------------
# Скоринг
# -------------------------

def owner_similarity(owner_a: str, owner_b: str) -> int:
    if not owner_a or not owner_b:
        return 0

    a = normalize_person(owner_a)
    b = normalize_person(owner_b)

    if not a["last"] or not b["last"]:
        return 0

    if a["last"] != b["last"]:
        return -10

    score = 10

    if a["initials"] and b["initials"]:
        if a["initials"] == b["initials"]:
            score += 10
        elif a["initials"][0] == b["initials"][0]:
            score += 5

    return score


def company_in_name(name_norm: str, company: str) -> int:
    if not name_norm or not company:
        return 0

    company = company.lower().strip()
    company = re.sub(r"\s+", " ", company)

    name_tokens = set(name_norm.split())
    company_tokens = set(company.split())

    if name_tokens & company_tokens:
        return 10

    return 0


# -------------------------
# Основной matching
# -------------------------

def run_matching():
    conn = open_connection()
    cur = conn.cursor()

    # берём сырые данные
    cur.execute("""
        SELECT
            source_a_id,
            name,
            owner_ke,
            tech_owner_1
        FROM raw_a
    """)
    rows_a = cur.fetchall()

    cur.execute("""
        SELECT
            source_b_id,
            name,
            company,
            responsible,
            tech_owner
        FROM raw_b
    """)
    rows_b = cur.fetchall()

    now = datetime.utcnow().isoformat()

    for source_a_id, name_a, owner_ke, tech_owner_a in rows_a:
        name_norm_a = normalize_name(name_a)
        owner_a = f"{owner_ke or ''} {tech_owner_a or ''}".strip()

        if not name_norm_a:
            continue

        for source_b_id, name_b, company_b, resp_b, tech_owner_b in rows_b:
            name_norm_b = normalize_name(name_b)
            owner_b = f"{resp_b or ''} {tech_owner_b or ''}".strip()

            if not name_norm_b:
                continue

            name_score = fuzz.token_sort_ratio(name_norm_a, name_norm_b)

            if name_score < FUZZY_THRESHOLD:
                continue

            owner_score = owner_similarity(owner_a, owner_b)
            company_score = company_in_name(name_norm_a, company_b)

            final_score = name_score + owner_score + company_score

            match_type = (
                "exact" if final_score == 100
                else "strong" if final_score >= STRONG_THRESHOLD
                else "weak"
            )

            # --- логирование причин ---
            cur.execute("""
                INSERT INTO match_logs (
                    source_a_id,
                    source_b_id,
                    name_score,
                    owner_score,
                    company_score,
                    final_score,
                    match_type,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                source_a_id,
                source_b_id,
                name_score,
                owner_score,
                company_score,
                final_score,
                match_type,
                now
            ))

            # --- основной результат ---
            cur.execute("""
                INSERT OR IGNORE INTO matches (
                    source_a_id,
                    source_b_id,
                    score,
                    match_type,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                source_a_id,
                source_b_id,
                final_score,
                match_type,
                now
            ))

    conn.commit()
    conn.close()


if __name__ == "__main__":
    run_matching()
    print("Matching with extended scoring finished")
