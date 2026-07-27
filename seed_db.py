from __future__ import annotations

"""(a) 오프라인 시드 스크립트 — 빈 SQLite에 시연용 가짜 데이터를 채운다.

build_internal_case_index.py(가짜 민원 24건 → ChromaDB)와 같은 역할이지만 목적지가
SQLite다. demo_store.py와는 독립적이다(참조 없음) — 이름만 일부 겹치게 맞췄을 뿐,
실제 데이터 구조나 값을 그 파일에서 가져오지 않는다.

김지은/홍길동 계정은 PR #2(jiyeong, api/auth/service.py + seed.py)가 쓰는 이메일·비밀번호와
똑같이 맞춰뒀다 — 어느 쪽 시드 스크립트가 먼저 돌든 같은 로그인 정보로 양쪽 API 다 통과한다
(비밀번호 해시도 db.py가 이제 bcrypt라 포맷이 같다).

    python seed_db.py            # complaint.db 에 시드 데이터 채움 (재실행해도 중복 방지)
"""

import db


def seed() -> None:
    conn = db.get_connection()
    db.init_db(conn)

    if conn.execute("SELECT 1 FROM customers LIMIT 1").fetchone():
        print("이미 데이터가 있어 시딩을 건너뜁니다 (초기화하려면 complaint.db 파일을 지우고 다시 실행하세요).")
        conn.close()
        return

    # 고객 — 김지은은 PR #2 seed.py와 이메일·비밀번호 동일(공용 데모 계정)
    cust1 = db.create_customer(conn, "김지은", "jieun.kim@example.com", "customer1234!",
                                phone="010-9876-5432", verified=True)
    cust2 = db.create_customer(conn, "김민수", "minsu.kim@example.com", "demo1234!",
                                phone="010-2222-3333", verified=True)
    cust3 = db.create_customer(conn, "이영희", "younghee.lee@example.com", "demo1234!",
                                phone="010-3333-4444", verified=True)

    # 직원 — 홍길동도 PR #2 seed.py와 이메일·비밀번호 동일(공용 데모 계정)
    staff1 = db.create_staff(conn, "홍길동", "hong.gildong@internal.com", "employee1234!",
                              dept="준법감시팀", rank="선임조사역", phone="010-1234-5678")
    staff2 = db.create_staff(conn, "최지영", "jiyoung.choi@internal.com", "demo1234!",
                              dept="준법감시팀", rank="조사역", phone="010-5678-1234")

    # 마이페이지 — 알림 설정 기본값
    for owner_type, owner_id, keys in [
        ("customer", cust1, ["progress", "notice", "event"]),
        ("staff", staff1, ["due_soon", "ai_done", "transfer", "system"]),
    ]:
        for key in keys:
            db.set_notification_setting(conn, owner_type, owner_id, key, enabled=key not in ("event", "system"))

    # 사건 1 — 진행 중 (ELS 불완전판매)
    db.create_case(
        conn, "C-2025-06-001", cust1,
        product="주가연계증권(ELS) 불완전판매", product_en="ELS mis-selling",
        classification="ELS 불완전판매 의심", track="legal",
        facts="안정추구형 고객에게 원금손실형 ELS를 권유하며 손실 가능성 설명 없이 원금 보장처럼 안내함.",
        due_date="2025-07-31", assigned_staff_id=staff1, received_at="2025-06-01",
    )
    db.create_checklist(conn, "C-2025-06-001", [
        {"n": 1, "item": "적합성원칙 위반 여부", "legal_basis": "금융소비자보호법 제17조", "source": "금융소비자보호법#제17조"},
        {"n": 2, "item": "설명의무 이행 여부", "legal_basis": "금융소비자보호법 제19조", "source": "금융소비자보호법#제19조"},
        {"n": 3, "item": "부당권유 여부", "legal_basis": "금융소비자보호법 제21조", "source": "금융소비자보호법#제21조"},
        {"n": 4, "item": "판매 녹취·서류 확인", "legal_basis": "금융상품 판매 감독기준", "source": "금융상품 판매 감독기준"},
        {"n": 5, "item": "유사 분쟁조정 사례 대비", "legal_basis": "금융분쟁조정위원회 결정사례", "source": "금융분쟁조정위원회 결정사례"},
        {"n": 6, "item": "손해배상 비율 산정", "legal_basis": "분쟁조정 기준", "source": "분쟁조정 기준"},
    ])
    # 1·2번만 판정 완료 — 3~6번은 대기 상태(done=0)로 남아 "진행 중" 사건을 그대로 보여준다.
    db.add_review_item(conn, "C-2025-06-001", 1, "적합성원칙 위반 여부", "금융소비자보호법 제17조",
                        "위반", "적합성원칙 위반 확인", "안정추구형 고객에 고위험 ELS 권유", critic_verdict="PASS")
    db.add_review_item(conn, "C-2025-06-001", 2, "설명의무 이행 여부", "금융소비자보호법 제19조",
                        "위반", "손실 위험 고지 불충분", "원금 보장에 가깝다고 안내한 정황", critic_verdict="PASS")
    db.add_notice(conn, "C-2025-06-001", "customer", "진행 안내 #1 · 민원인용",
                  "현재 담당자가 사실관계를 확인하고 있습니다.")
    db.add_notice(conn, "C-2025-06-001", "regulator", "검토 결과 #1 · 회사·감독원용",
                  "금소법 §17·§19 위반 정황 확인, 배상비율 산정 검토 중.")

    # 사건 2 — 종결 (DLF 손실, outcome/closed_at 채워짐)
    db.create_case(
        conn, "C-2023-11456", cust2,
        product="파생결합펀드(DLF) 손실", product_en="DLF loss",
        classification="DLF 불완전판매", track="legal",
        facts="예금 상담을 위해 방문한 고객에게 고위험 DLF를 권유한 건.",
        due_date="2023-12-15", assigned_staff_id=staff2, received_at="2023-10-12",
    )
    db.create_checklist(conn, "C-2023-11456", [
        {"n": 1, "item": "설명의무 이행 여부", "legal_basis": "금융소비자보호법 제19조", "source": "금융소비자보호법#제19조"},
    ])
    db.add_review_item(conn, "C-2023-11456", 1, "설명의무 이행 여부", "금융소비자보호법 제19조",
                        "위반", "설명의무 위반 인정", "예금과 유사한 안전 상품으로 오인", critic_verdict="PASS")
    db.close_case(conn, "C-2023-11456", outcome="partial", closed_at="2023-11-25")

    # 사건 3 — 일반 안내(비법률 트랙, 종결)
    db.create_case(
        conn, "C-2025-03-015", cust3,
        product="펀드 환매 지연 문의", product_en="fund redemption delay",
        classification="펀드 환매 지연 · 일반 안내", track="general",
        facts="펀드 환매 처리 기간 문의.",
        due_date=None, assigned_staff_id=None, received_at="2025-03-15",
    )
    db.close_case(conn, "C-2025-03-015", outcome="accepted", closed_at="2025-04-20")

    conn.close()
    print(f"시드 완료: 고객 3명 · 직원 2명 · 사건 3건 → {db.DB_PATH}")
    print("  공용 데모 계정(PR #2와 동일): 고객 jieun.kim@example.com / customer1234!  ·  "
          "직원 hong.gildong@internal.com / employee1234!")


if __name__ == "__main__":
    seed()
