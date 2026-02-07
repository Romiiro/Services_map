import pandas as pd
import re
from rapidfuzz import fuzz
from collections import defaultdict
from match_find.db.utils import insert_match

def normalize_name(value: str) -> str:
    if not isinstance(value, str):
        return ""

    value = value.lower().strip()
    value = re.sub(r"\s+", " ", value)
    value = re.sub(r"[^a-zа-я0-9 ]", " ", value)
    value = re.sub(r"\s+", " ", value)

    tokens = value.split(" ")
    tokens = [t for t in tokens if t]

    tokens.sort()

    return " ".join(tokens)

def normalize_owner(value: str) -> str:
    if not isinstance(value, str):
        return ""

    value = value.lower().strip()
    value = re.sub(r"\s+", " ", value)

    return value

def normalize_person(value: str) -> dict:
    if not isinstance(value, str):
        return {"last": "", "initials":""}

    value = value.lower()
    value = re.sub(r"[^\w\s]", " ", value)
    value = re.sub(r"\s+", " ", value).strip()

    parts = value.split(" ")
    if not parts:
        return {"last": "", "initials":""}

    last = parts[0]
    initials = ""

    for p in parts[1:]:
        if p:
            initials += p

    return {"last": last, "initials": initials}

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

def company_in_name(name_norm: str, company_norm: str) -> int:
    if not name_norm or not company_norm:
        return 0

    name_tokens = set(name_norm.split())
    company_tokens = set(company_norm.split())

    if name_tokens & company_tokens:
        return 10

    return 0

df_a = pd.read_excel("confitem_04_02_2026_14_00.xlsx")
df_b = pd.read_excel("Список ИС.xlsx")

df_a["name_norm"] = df_a["Название"].apply(normalize_name)

df_a["owner_norm"] = ( df_a["Владелец КЕ"].fillna("") + " " + df_a["Технический владелец 1"].fillna("")).apply(normalize_owner)
df_b["name_norm"] = df_b["Наименование ИС"].apply(normalize_name)
df_b["owner_norm"] = ( df_b["Ответственный"].fillna("") + " " + df_b["Технический владелец"].fillna("")).apply(normalize_owner)
df_b["company_norm"] = (
    df_b["Предприя- тие"]
    .fillna("")
    .str.lower()
    .str.strip()
    .str.replace(r"\s+", " ", regex=True)
)


exact_matches =[]

for idx_a, row_a in df_a.iterrows():
    name_norm_a = row_a["name_norm"]

    if not name_norm_a:
        continue

    matched_b = df_b[df_b["name_norm"] == name_norm_a]

    if matched_b.empty:
        continue

    for idx_b, row_b in matched_b.iterrows():
        exact_matches.append({
            "ci_code": row_a.get("Код КЕ"),
            "name_a": row_a.get("Название"),
            "owner_a": row_a.get("owner_norm"),
            "name_b": row_b.get("Наименование ИС"),
            "owner_b": row_b.get("owner_norm"),
            "macth_type": "exact",
            "score": 100
        })

df_exact = pd.DataFrame(exact_matches)

FUZZY_THRESHOLD = 70
STRONG_THRESHOLD = 95

fuzzy_matches = defaultdict(list)

for idx_a, row_a in df_a.iterrows():
    name_norm_a = row_a["name_norm"]

    if not name_norm_a:
        continue

    if not df_exact[df_exact["name_a"] == row_a["Название"]].empty:
        continue

    for idx_b, row_b in df_b.iterrows():
        name_norm_b = row_b["name_norm"]

        if not name_norm_b:
            continue

        name_score = fuzz.token_sort_ratio(name_norm_a, name_norm_b)

        if name_score <= FUZZY_THRESHOLD:
            continue

        owner_score = owner_similarity(row_a.get("owner_norm", ""), row_b.get("owner_norm", ""))

        company_score = company_in_name(row_a.get("name_norm", ""), row_b.get("company_norm", ""))

        final_score = name_score + owner_score + company_score

        fuzzy_matches[idx_a].append({
            "ci_code": row_a.get("Код КЕ"),
            "name_a": row_a.get("Название"),
            "name_b": row_b.get("Наименование ИС"),
            "name_score": name_score,
            "owner_score": owner_score,
            "company_score": company_score,
            "final_score": final_score,
            "match_type": (
                "strong" if final_score >= STRONG_THRESHOLD else "weak"
            )
        })


rows = []

for idx_a, matches in fuzzy_matches.items():
    # сортируем по уверенности
    matches_sorted = sorted(
        matches,
        key=lambda x: x["final_score"],
        reverse=True
    )

    # оставляем только >70 (на всякий случай)
    matches_filtered = [
        m for m in matches_sorted if m["final_score"] >= FUZZY_THRESHOLD
    ]

    for m in matches_filtered:
        rows.append(m)

df_fuzzy = pd.DataFrame(rows)

exact_by_name = (
    df_exact
    .groupby("name_a")
    .first()
    .to_dict(orient="index")
    if not df_exact.empty else {}
)

fuzzy_by_name = {}

if not df_fuzzy.empty:
    for name_a, group in df_fuzzy.groupby("name_a"):
        fuzzy_by_name[name_a] = group.sort_values("final_score", ascending=False)

final_rows = []

matched_a_names = set()

if not df_exact.empty:
    matched_a_names.update(df_exact["name_a"].unique())

if not df_fuzzy.empty:
    matched_a_names.update(df_fuzzy["name_a"].unique())

df_a_not_matched = df_a[
    ~df_a["Название"].isin(matched_a_names)
][["Код КЕ", "Название"]].copy()

df_a_not_matched["Комментарий"] = "Совпадений не найдено"

matched_b_names = set()

if not df_exact.empty:
    matched_b_names.update(df_exact["name_b"].unique())

if not df_fuzzy.empty:
    matched_b_names.update(df_fuzzy["name_b"].unique())


df_b_not_matched = df_b[
    ~df_b["Наименование ИС"].isin(matched_b_names)
][["Наименование ИС", "Предприя- тие"]].copy()

df_b_not_matched["Комментарий"] = "Не используется в маппинге"


for _, row_a in df_a.iterrows():
    name_a = row_a.get("Название")

    exact = exact_by_name.get(name_a)
    fuzzy = fuzzy_by_name.get(name_a)

    final_rows.append({
        "Код КЕ": row_a.get("Код КЕ"),
        "Название (A)": name_a,

        # exact
        "Exact match (B)": exact["name_b"] if exact else "",
        "Exact score": exact["score"] if exact else "",

        # fuzzy — списком, чтобы Excel не плакал
        "Fuzzy matches (B)": (
            "; ".join(
                f'{r["name_b"]} ({r["final_score"]})'
                for _, r in fuzzy.iterrows()
            ) if fuzzy is not None else ""
        )
    })

df_final = pd.DataFrame(final_rows)

df_final["Есть совпадения"] = (
    df_final["Exact match (B)"].astype(bool) |
    df_final["Fuzzy matches (B)"].astype(bool)
)

df_final = df_final.sort_values(
    by=["Есть совпадения", "Название (A)"],
    ascending=[False, True]
)

POSSIBLE_MIN = 50
POSSIBLE_MAX = 69

possible_rows = []

for _, row_b in df_b_not_matched.iterrows():
    name_b = row_b.get("Наименование ИС")
    name_norm_b = df_b.loc[
        df_b["Наименование ИС"] == name_b, "name_norm"
    ].values

    if len(name_norm_b) == 0:
        continue

    name_norm_b = name_norm_b[0]

    for _, row_a in df_a.iterrows():
        name_norm_a = row_a.get("name_norm")
        if not name_norm_a:
            continue

        score = fuzz.token_sort_ratio(
            name_norm_b, name_norm_a
        )

        if POSSIBLE_MIN <= score <= POSSIBLE_MAX:
            possible_rows.append({
                "Сервис B": name_b,
                "Предприятие B": row_b.get("Предприя- тие"),
                "Возможный сервис A": row_a.get("Название"),
                "Код КЕ": row_a.get("Код КЕ"),
                "Score (name only)": score
            })

df_b_possible = pd.DataFrame(possible_rows)

df_b_possible = df_b_possible.sort_values(
    by=["Сервис B", "Score (name only)"],
    ascending=[True, False]
)

with pd.ExcelWriter(
        "../service_mapping_result.xlsx",
    engine="openpyxl"
) as writer:

    df_final.to_excel(
        writer,
        sheet_name="Mapping",
        index=False
    )

    df_a_not_matched.to_excel(
        writer,
        sheet_name="A_not_matched",
        index=False
    )

    df_b_not_matched.to_excel(
        writer,
        sheet_name="B_not_matched",
        index=False
    )

    df_b_possible.to_excel(
        writer,
        sheet_name="B_possible_matches",
        index=False
    )

for _, row in df_exact.iterrows():
    insert_match(
        name_a=row["name_a"],
        name_b=row["name_b"],
        match_type="exact",
        score=row["score"],
        extra={
            "owner_a": row.get("owner_a"),
            "owner_b": row.get("owner_b")
        }
    )

for _, row in df_fuzzy.iterrows():
    insert_match(
        name_a=row["name_a"],
        name_b=row["name_b"],
        match_type=row["match_type"],
        score=row["final_score"],
        extra={
            "name_score": row.get("name_score"),
            "owner_score": row.get("owner_score"),
            "company_score": row.get("company_score")
        }
    )

for _, row in df_b_possible.iterrows():
    insert_match(
        name_a=row["Возможный сервис A"],
        name_b=row["Сервис B"],
        match_type="possible",
        score=row["Score (name only)"],
        extra={
            "code_ke": row.get("Код КЕ"),
            "company_b": row.get("Предприятие B")
        }
    )