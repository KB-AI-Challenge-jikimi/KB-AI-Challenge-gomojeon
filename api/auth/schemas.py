from typing import Literal, Optional
from pydantic import BaseModel


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user_type: Literal["customer", "staff"]
    name: str


class RefreshRequest(BaseModel):
    refresh_token: str


class AccessTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserInfo(BaseModel):
    id: str
    email: str
    name: str
    user_type: Literal["customer", "staff"]
    phone: Optional[str] = None
    # customer 전용
    verified: Optional[bool] = None
    # staff 전용
    dept: Optional[str] = None
    rank: Optional[str] = None
