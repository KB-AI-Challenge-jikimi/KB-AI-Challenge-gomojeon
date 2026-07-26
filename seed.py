from api.database import SessionLocal, engine
from api.models.user import Customer, Staff
from api.models import user as user_models
from api.auth.service import hash_password

user_models.Base.metadata.create_all(bind=engine)


def seed():
    db = SessionLocal()
    try:
        if not db.query(Staff).filter(Staff.email == "hong.gildong@internal.com").first():
            db.add(Staff(
                email="hong.gildong@internal.com",
                password_hash=hash_password("employee1234!"),
                name="홍길동",
                dept="선임팀",
                rank="선임조사원",
                phone="010-1234-5678",
            ))

        if not db.query(Customer).filter(Customer.email == "jieun.kim@example.com").first():
            db.add(Customer(
                email="jieun.kim@example.com",
                password_hash=hash_password("customer1234!"),
                name="김지은",
                phone="010-9876-5432",
                verified=True,
            ))

        db.commit()
        print("테스트 계정 생성 완료")
        print("  직원:   hong.gildong@internal.com / employee1234!")
        print("  민원인: jieun.kim@example.com    / customer1234!")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
