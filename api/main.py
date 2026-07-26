from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from api.database import engine
from api.models import user as user_models  # Customer, Staff 모두 등록
from api.auth.router import router as auth_router

user_models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="금융 민원 처리 시스템 API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 운영 시 실제 도메인으로 교체
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)


@app.get("/health", tags=["health"])
def health():
    return {"status": "ok"}
