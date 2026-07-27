from __future__ import annotations

"""SQLite 데이터 접근 계층(db.py) 테스트.

기존 tests/test_golden_frames.py 등 다른 테스트와 완전히 독립이다 — agent.py/schemas.py/
retrieval.py 흐름을 전혀 거치지 않는다. 매 테스트마다 임시 파일에 새 DB를 만들어 쓰므로,
저장소에 있을 수 있는 실제 complaint.db를 건드리지 않는다.
"""

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import db


def _fresh_conn(tmp_path: Path):
    conn = db.get_connection(tmp_path / "test.db")
    db.init_db(conn)
    return conn


def test_init_db_is_idempotent(tmp_path: Path) -> None:
    conn = _fresh_conn(tmp_path)
    db.create_customer(conn, "테스트", "t@example.com", "pw1234", customer_id="CUST-1")
    db.init_db(conn)  # 재실행해도 기존 데이터가 지워지지 않아야 한다
    row = conn.execute("SELECT * FROM customers WHERE customer_id = 'CUST-1'").fetchone()
    assert row is not None
    assert row["name"] == "테스트"


def test_create_customer_auto_generates_id_when_not_given(tmp_path: Path) -> None:
    conn = _fresh_conn(tmp_path)
    customer_id = db.create_customer(conn, "테스트", "auto@example.com", "pw1234")
    assert customer_id  # PR #2(jiyeong)의 UUID 자동 생성과 동일한 관례
    row = conn.execute("SELECT * FROM customers WHERE customer_id = ?", (customer_id,)).fetchone()
    assert row is not None


def test_password_hash_roundtrip() -> None:
    hashed = db.hash_password("secret123")
    assert db.verify_password("secret123", hashed)
    assert not db.verify_password("wrong", hashed)


def test_verify_password_rejects_non_bcrypt_hash_instead_of_crashing() -> None:
    # PR #2와 병행되던 이전 pbkdf2 포맷 같은 낡은/이질적인 해시가 남아있어도
    # bcrypt.checkpw()가 ValueError를 던지는 대신 False로 처리돼야 한다.
    assert db.verify_password("aaa", "not-a-bcrypt-hash$deadbeef") is False


def test_authenticate_customer_success_and_updates_last_login(tmp_path: Path) -> None:
    conn = _fresh_conn(tmp_path)
    db.create_customer(conn, "김지은", "jieun@example.com", "pw1234", customer_id="CUST-1")

    profile = db.authenticate(conn, "jieun@example.com", "pw1234", role="customer")
    assert profile is not None
    assert profile["customer_id"] == "CUST-1"

    row = conn.execute("SELECT last_login_at FROM customers WHERE customer_id = 'CUST-1'").fetchone()
    assert row["last_login_at"] is not None

    log = db.get_activity_log(conn, "customer", "CUST-1")
    assert any(entry["action"] == "로그인" for entry in log)


def test_authenticate_wrong_password_fails(tmp_path: Path) -> None:
    conn = _fresh_conn(tmp_path)
    db.create_staff(conn, "홍길동", "hong@internal.com", "pw1234", staff_id="STAFF-1")
    assert db.authenticate(conn, "hong@internal.com", "wrong", role="staff") is None


def test_case_lifecycle_and_business_days(tmp_path: Path) -> None:
    conn = _fresh_conn(tmp_path)
    db.create_customer(conn, "김민수", "minsu@example.com", "pw1234", customer_id="CUST-1")
    db.create_case(conn, "C-1", "CUST-1", product_en="ELS mis-selling", received_at="2024-01-01")

    db.add_review_item(conn, "C-1", 1, "적합성원칙 위반 여부", "금소법 제17조", "위반", "요지", "상세")
    db.add_notice(conn, "C-1", "customer", "제목", "내용")
    db.close_case(conn, "C-1", outcome="partial", closed_at="2024-01-10")

    case = db.get_case(conn, "C-1")
    assert case["status"] == "closed"
    assert case["outcome"] == "partial"
    assert case["closed_at"] == "2024-01-10"

    # 2024-01-01(월) ~ 2024-01-10(수): 주말(1/6,1/7) 제외 영업일 계산
    assert db.business_days_for(conn, "C-1") == 7

    items = conn.execute("SELECT * FROM review_items WHERE case_id = 'C-1'").fetchall()
    assert len(items) == 1

    events = conn.execute("SELECT event_type FROM ledger WHERE case_id = 'C-1' ORDER BY entry_id").fetchall()
    event_types = [e["event_type"] for e in events]
    assert event_types == ["intake", "review_item_recorded", "notice_issued", "closed"]


def test_notification_settings_upsert(tmp_path: Path) -> None:
    conn = _fresh_conn(tmp_path)
    db.create_customer(conn, "김지은", "jieun@example.com", "pw1234", customer_id="CUST-1")

    db.set_notification_setting(conn, "customer", "CUST-1", "progress", enabled=True)
    db.set_notification_setting(conn, "customer", "CUST-1", "progress", enabled=False)  # 같은 키 재설정 → upsert

    settings = db.get_notification_settings(conn, "customer", "CUST-1")
    assert len(settings) == 1
    assert settings[0]["enabled"] == 0


def test_checklist_pending_then_marked_done_via_review_item(tmp_path: Path) -> None:
    conn = _fresh_conn(tmp_path)
    db.create_customer(conn, "김지은", "jieun@example.com", "pw1234", customer_id="CUST-1")
    db.create_case(conn, "C-1", "CUST-1", product_en="ELS mis-selling", received_at="2024-01-01")

    db.create_checklist(conn, "C-1", [
        {"n": 1, "item": "적합성원칙 위반 여부", "legal_basis": "금소법 제17조", "source": "금소법#제17조"},
        {"n": 2, "item": "설명의무 이행 여부", "legal_basis": "금소법 제19조", "source": "금소법#제19조"},
    ])
    assert db.remaining_count(conn, "C-1") == 2
    checklist = db.get_checklist(conn, "C-1")
    assert [item["done"] for item in checklist] == [0, 0]

    # 1번만 판정 완료 → add_review_item이 checklist_items.done도 자동으로 갱신해야 한다
    db.add_review_item(conn, "C-1", 1, "적합성원칙 위반 여부", "금소법 제17조", "위반", "요지", "상세")

    assert db.remaining_count(conn, "C-1") == 1
    checklist = db.get_checklist(conn, "C-1")
    assert [item["done"] for item in checklist] == [1, 0]


def test_mark_checklist_item_done_is_noop_without_matching_plan_row(tmp_path: Path) -> None:
    conn = _fresh_conn(tmp_path)
    db.create_customer(conn, "김지은", "jieun@example.com", "pw1234", customer_id="CUST-1")
    db.create_case(conn, "C-1", "CUST-1", product_en="ELS mis-selling", received_at="2024-01-01")

    # create_checklist를 안 부른 케이스(계획 없이 바로 판정) — 에러 없이 조용히 넘어가야 한다
    db.add_review_item(conn, "C-1", 1, "적합성원칙 위반 여부", "금소법 제17조", "위반", "요지", "상세")
    assert db.get_checklist(conn, "C-1") == []


def test_notification_settings_shared_table_customer_and_staff(tmp_path: Path) -> None:
    conn = _fresh_conn(tmp_path)
    db.create_customer(conn, "김지은", "jieun@example.com", "pw1234", customer_id="CUST-1")
    db.create_staff(conn, "홍길동", "hong@internal.com", "pw1234", staff_id="STAFF-1")

    db.set_notification_setting(conn, "customer", "CUST-1", "progress", enabled=True)
    db.set_notification_setting(conn, "staff", "STAFF-1", "due_soon", enabled=True)

    assert len(db.get_notification_settings(conn, "customer", "CUST-1")) == 1
    assert len(db.get_notification_settings(conn, "staff", "STAFF-1")) == 1
