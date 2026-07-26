from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError
from sqlalchemy.orm import Session
from api.database import get_db
from api.models.user import Customer, Staff
from api.auth.service import decode_token

bearer_scheme = HTTPBearer()


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
):
    token = credentials.credentials
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="유효하지 않은 토큰입니다.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_token(token)
        if payload.get("token_kind") != "access":
            raise credentials_exception
        user_id: str = payload["sub"]
        user_type: str = payload["type"]
    except (JWTError, KeyError):
        raise credentials_exception

    if user_type == "customer":
        user = db.query(Customer).filter(Customer.customer_id == user_id).first()
    else:
        user = db.query(Staff).filter(Staff.staff_id == user_id).first()

    if not user:
        raise credentials_exception
    return user


def require_staff(current_user=Depends(get_current_user)):
    if current_user.user_type != "staff":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="직원만 접근할 수 있습니다.")
    return current_user


def require_customer(current_user=Depends(get_current_user)):
    if current_user.user_type != "customer":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="민원인만 접근할 수 있습니다.")
    return current_user
