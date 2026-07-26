from fastapi import APIRouter, Depends, HTTPException, status
from jose import JWTError
from sqlalchemy.orm import Session
from api.database import get_db
from api.models.user import Customer, Staff
from api.auth import schemas, service
from api.auth.dependencies import get_current_user

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=schemas.TokenResponse)
def login(body: schemas.LoginRequest, db: Session = Depends(get_db)):
    user = service.authenticate_user(db, body.email, body.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="이메일 또는 비밀번호가 올바르지 않습니다.",
        )
    return schemas.TokenResponse(
        access_token=service.create_access_token(user.id, user.user_type),
        refresh_token=service.create_refresh_token(user.id, user.user_type),
        user_type=user.user_type,
        name=user.name,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout():
    # JWT는 stateless — 실제 무효화는 클라이언트가 토큰을 삭제하는 것으로 처리
    return


@router.post("/refresh", response_model=schemas.AccessTokenResponse)
def refresh(body: schemas.RefreshRequest, db: Session = Depends(get_db)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="유효하지 않은 리프레시 토큰입니다.",
    )
    try:
        payload = service.decode_token(body.refresh_token)
        if payload.get("token_kind") != "refresh":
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

    return schemas.AccessTokenResponse(
        access_token=service.create_access_token(user.id, user.user_type)
    )


@router.get("/me", response_model=schemas.UserInfo)
def me(current_user=Depends(get_current_user)):
    base = {
        "id": current_user.id,
        "email": current_user.email,
        "name": current_user.name,
        "user_type": current_user.user_type,
        "phone": current_user.phone,
    }
    if current_user.user_type == "customer":
        base["verified"] = current_user.verified
    else:
        base["dept"] = current_user.dept
        base["rank"] = current_user.rank
    return base
