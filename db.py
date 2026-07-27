from __future__ import annotations

"""SQLite 데이터 접근 계층 — 로그인 · 사건 원장 · 마이페이지.

docs/sqlite_erd.pdf 의 스키마를 그대로 구현한다. agent.py/api.py/demo_store.py는
아직 이 모듈을 호출하지 않는다(additive — 파이프라인 연결은 별도 작업).

SQL은 이 파일에만 있다. seed_db.py/tests는 여기 정의된 함수를 호출해서 쓴다.
init_db()는 CREATE TABLE IF NOT EXISTS라 몇 번을 다시 실행해도 기존 데이터를 지우지 않는다
(build_internal_case_index.py의 delete_collection→재생성 방식과 다르다 — 여기는 실제로
쌓여야 하는 원장이라 매번 초기화되면 안 된다).
"""

import json
import sqlite3
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import bcrypt

DB_PATH = Path(__file__).parent / "complaint.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    customer_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    verified INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    last_login_at TEXT
);

CREATE TABLE IF NOT EXISTS staff (
    staff_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    dept TEXT,
    rank TEXT,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    phone TEXT,
    created_at TEXT NOT NULL,
    last_login_at TEXT
);

CREATE TABLE IF NOT EXISTS cases (
    case_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES customers(customer_id),
    assigned_staff_id TEXT REFERENCES staff(staff_id),
    product TEXT,
    product_en TEXT,
    classification TEXT,
    track TEXT,
    facts TEXT,
    status TEXT NOT NULL DEFAULT 'intake',
    received_at TEXT NOT NULL,
    due_date TEXT,
    outcome TEXT,
    closed_at TEXT
);

CREATE TABLE IF NOT EXISTS checklist_items (
    item_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL REFERENCES cases(case_id),
    n INTEGER NOT NULL,
    item TEXT NOT NULL,
    legal_basis TEXT,
    source TEXT,
    done INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE(case_id, n)
);

CREATE TABLE IF NOT EXISTS review_items (
    item_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL REFERENCES cases(case_id),
    n INTEGER,
    item TEXT,
    legal_basis TEXT,
    verdict TEXT,
    ko TEXT,
    detail TEXT,
    critic_verdict TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notices (
    notice_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL REFERENCES cases(case_id),
    audience TEXT NOT NULL,
    title TEXT,
    content TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ledger (
    entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL REFERENCES cases(case_id),
    event_type TEXT NOT NULL,
    payload_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notification_settings (
    setting_id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_type TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    notif_key TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    UNIQUE(owner_type, owner_id, notif_key)
);

CREATE TABLE IF NOT EXISTS activity_log (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_type TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT,
    ip TEXT,
    created_at TEXT NOT NULL
);
"""


def get_connection(path: Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ---- 로그인 ------------------------------------------------------------------
# bcrypt 사용 — jiyeong(PR #2, api/auth/service.py)의 FastAPI/JWT 로그인 API와 같은
# 해시 방식이어야 서로 만든 계정을 상대방 쪽에서도 로그인시킬 수 있다(포맷이 다르면
# bcrypt.checkpw()가 ValueError: Invalid salt 로 죽는다 — 실제로 재현 확인됨).

def hash_password(raw: str) -> str:
    return bcrypt.hashpw(raw.encode(), bcrypt.gensalt()).decode()


def verify_password(raw: str, stored: str) -> bool:
    try:
        return bcrypt.checkpw(raw.encode(), stored.encode())
    except ValueError:
        return False  # bcrypt 포맷이 아닌 낡은 해시(예: 이전 pbkdf2 방식) — 검증 실패로 처리


def _new_id() -> str:
    return str(uuid.uuid4())


def create_customer(conn, name, email, password, *, customer_id=None, phone=None, verified=False) -> str:
    customer_id = customer_id or _new_id()
    conn.execute(
        "INSERT INTO customers (customer_id, name, phone, email, password_hash, verified, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (customer_id, name, phone, email, hash_password(password), int(verified), _now()),
    )
    conn.commit()
    return customer_id


def create_staff(conn, name, email, password, *, staff_id=None, dept=None, rank=None, phone=None) -> str:
    staff_id = staff_id or _new_id()
    conn.execute(
        "INSERT INTO staff (staff_id, name, dept, rank, email, password_hash, phone, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (staff_id, name, dept, rank, email, hash_password(password), phone, _now()),
    )
    conn.commit()
    return staff_id


def authenticate(conn, email: str, password: str, role: str) -> dict[str, Any] | None:
    """role: 'customer' | 'staff'. 성공하면 last_login_at 갱신 + 활동로그에 로그인 기록을 남긴다."""
    table = "customers" if role == "customer" else "staff"
    id_col = "customer_id" if role == "customer" else "staff_id"
    row = conn.execute(f"SELECT * FROM {table} WHERE email = ?", (email,)).fetchone()
    if row is None or not verify_password(password, row["password_hash"]):
        return None
    owner_id = row[id_col]
    conn.execute(f"UPDATE {table} SET last_login_at = ? WHERE {id_col} = ?", (_now(), owner_id))
    log_activity(conn, role, owner_id, "로그인", "성공")
    conn.commit()
    return dict(row)


# ---- 사건 --------------------------------------------------------------------

def create_case(conn, case_id, customer_id, *, product=None, product_en=None, classification=None,
                 track=None, facts=None, due_date=None, assigned_staff_id=None,
                 received_at: str | None = None) -> None:
    conn.execute(
        "INSERT INTO cases (case_id, customer_id, assigned_staff_id, product, product_en, classification, "
        "track, facts, status, received_at, due_date) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'intake', ?, ?)",
        (case_id, customer_id, assigned_staff_id, product, product_en, classification, track, facts,
         received_at or date.today().isoformat(), due_date),
    )
    add_ledger_event(conn, case_id, "intake", {"customer_id": customer_id})


# ---- 검토 계획 (대기 상태 포함) ------------------------------------------------
# agent.py의 self.checklist(계획, done 플래그 포함)에 대응 — self.ledger(판정 결과)에
# 대응하는 review_items와는 별개 테이블. (case_id, n)으로만 느슨하게 연결한다(강한 FK 없음).

def create_checklist(conn, case_id, items: list[dict[str, Any]]) -> None:
    """items: [{"n":1, "item":..., "legal_basis":..., "source":...}, ...] — 접수 시(LLM #0 직후) 한 번에."""
    now = _now()
    conn.executemany(
        "INSERT INTO checklist_items (case_id, n, item, legal_basis, source, done, created_at) "
        "VALUES (?, ?, ?, ?, ?, 0, ?)",
        [(case_id, it["n"], it["item"], it.get("legal_basis"), it.get("source"), now) for it in items],
    )
    conn.commit()


def mark_checklist_item_done(conn, case_id, n) -> None:
    conn.execute("UPDATE checklist_items SET done = 1 WHERE case_id = ? AND n = ?", (case_id, n))
    conn.commit()


def get_checklist(conn, case_id) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM checklist_items WHERE case_id = ? ORDER BY n", (case_id,)
    ).fetchall()
    return [dict(r) for r in rows]


def remaining_count(conn, case_id) -> int:
    """판정 안 난 항목 수 — agent.py의 _remaining()과 동일 개념. 종결 전 완결성 게이트에 쓸 수 있다."""
    row = conn.execute(
        "SELECT COUNT(*) AS c FROM checklist_items WHERE case_id = ? AND done = 0", (case_id,)
    ).fetchone()
    return row["c"]


# ---- 판정 결과 ----------------------------------------------------------------

def add_review_item(conn, case_id, n, item, legal_basis, verdict, ko, detail, critic_verdict=None) -> None:
    conn.execute(
        "INSERT INTO review_items (case_id, n, item, legal_basis, verdict, ko, detail, critic_verdict, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (case_id, n, item, legal_basis, verdict, ko, detail, critic_verdict, _now()),
    )
    mark_checklist_item_done(conn, case_id, n)  # 해당 계획 항목이 있으면 done=1로(없으면 조용히 no-op)
    add_ledger_event(conn, case_id, "review_item_recorded", {"n": n, "verdict": verdict})


def add_notice(conn, case_id, audience, title, content) -> None:
    conn.execute(
        "INSERT INTO notices (case_id, audience, title, content, created_at) VALUES (?, ?, ?, ?, ?)",
        (case_id, audience, title, content, _now()),
    )
    add_ledger_event(conn, case_id, "notice_issued", {"audience": audience})


def add_ledger_event(conn, case_id, event_type, payload: dict | None = None) -> None:
    conn.execute(
        "INSERT INTO ledger (case_id, event_type, payload_json, created_at) VALUES (?, ?, ?, ?)",
        (case_id, event_type, json.dumps(payload or {}, ensure_ascii=False), _now()),
    )
    conn.commit()


def close_case(conn, case_id, outcome: str, closed_at: str | None = None) -> None:
    closed_at = closed_at or date.today().isoformat()
    conn.execute(
        "UPDATE cases SET status = 'closed', outcome = ?, closed_at = ? WHERE case_id = ?",
        (outcome, closed_at, case_id),
    )
    add_ledger_event(conn, case_id, "closed", {"outcome": outcome, "closed_at": closed_at})


def get_case(conn, case_id) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM cases WHERE case_id = ?", (case_id,)).fetchone()
    return dict(row) if row else None


def business_days_for(conn, case_id) -> int | None:
    """closed_at - received_at 을 영업일로 계산한다 — 컬럼으로 저장하지 않고 그때그때 계산."""
    case = get_case(conn, case_id)
    if not case or not case["closed_at"]:
        return None
    start = date.fromisoformat(case["received_at"])
    end = date.fromisoformat(case["closed_at"])
    days, d = 0, start
    while d < end:
        d += timedelta(days=1)
        if d.weekday() < 5:
            days += 1
    return days


# ---- 마이페이지 ---------------------------------------------------------------

def get_notification_settings(conn, owner_type, owner_id) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM notification_settings WHERE owner_type = ? AND owner_id = ?",
        (owner_type, owner_id),
    ).fetchall()
    return [dict(r) for r in rows]


def set_notification_setting(conn, owner_type, owner_id, notif_key, enabled: bool) -> None:
    conn.execute(
        "INSERT INTO notification_settings (owner_type, owner_id, notif_key, enabled) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(owner_type, owner_id, notif_key) DO UPDATE SET enabled = excluded.enabled",
        (owner_type, owner_id, notif_key, int(enabled)),
    )
    conn.commit()


def log_activity(conn, owner_type, owner_id, action, detail=None, ip=None) -> None:
    conn.execute(
        "INSERT INTO activity_log (owner_type, owner_id, action, detail, ip, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (owner_type, owner_id, action, detail, ip, _now()),
    )
    conn.commit()


def get_activity_log(conn, owner_type, owner_id, limit=20) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM activity_log WHERE owner_type = ? AND owner_id = ? ORDER BY created_at DESC LIMIT ?",
        (owner_type, owner_id, limit),
    ).fetchall()
    return [dict(r) for r in rows]


if __name__ == "__main__":
    conn = get_connection()
    init_db(conn)
    print(f"초기화 완료(기존 데이터 보존): {DB_PATH}")
