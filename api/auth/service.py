import os
import bcrypt
from datetime import datetime, timedelta
from jose import jwt
from sqlalchemy.orm import Session
from api.models.user import Customer, Staff

SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key-change-in-production")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30
REFRESH_TOKEN_EXPIRE_DAYS = 7


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode(), hashed.encode())


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()


def _create_token(data: dict, expires_delta: timedelta) -> str:
    payload = data.copy()
    payload["exp"] = datetime.utcnow() + expires_delta
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def create_access_token(user_id: str, user_type: str) -> str:
    return _create_token(
        {"sub": user_id, "type": user_type, "token_kind": "access"},
        timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    )


def create_refresh_token(user_id: str, user_type: str) -> str:
    return _create_token(
        {"sub": user_id, "type": user_type, "token_kind": "refresh"},
        timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS),
    )


def decode_token(token: str) -> dict:
    return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])


def authenticate_user(db: Session, email: str, password: str):
    # customers 먼저 조회
    user = db.query(Customer).filter(Customer.email == email).first()
    if user and verify_password(password, user.password_hash):
        user.last_login_at = datetime.utcnow()
        db.commit()
        return user

    # staff 조회
    user = db.query(Staff).filter(Staff.email == email).first()
    if user and verify_password(password, user.password_hash):
        user.last_login_at = datetime.utcnow()
        db.commit()
        return user

    return None
