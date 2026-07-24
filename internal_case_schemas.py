from __future__ import annotations

"""내부 민원 유사사례 검색 전용 스키마.

`schemas.py`의 `SimilarCase`/`SimilarCasesResult`(#3)는 **외부** 금감원 분쟁조정
결정문(corpus_index.json) 검색 결과다. 이 파일은 완전히 다른 데이터 —
**우리 서비스가 과거에 실제로 접수·종결한 민원**(internal_cases_seed.json) —
를 다루므로 이름이 겹치지 않도록 `Internal` 접두어를 고정한다.

기존 schemas.py는 건드리지 않고 이 파일만 새로 추가한다(additive).
"""

from pydantic import BaseModel, Field


class InternalComplaintRecord(BaseModel):
    """internal_cases_seed.json 한 건. 색인(ChromaDB upsert)의 입력 단위.

    "우리 서비스가 과거에 받은 민원"의 사실관계 + 종결 결과를 담는다 — 색인 시
    facts(+classification)를 임베딩하고, 나머지 필드는 메타데이터로 함께 저장한다.
    """

    case_id: str = Field(description="사건 번호. 예: 'C-2023-08912'.")
    product_en: str = Field(description="상품/민원 유형 영문 키. 예: 'ELS mis-selling'.")
    classification: str = Field(description="사건 유형 분류 라벨(한국어). 예: 'ELS 불완전판매'.")
    facts: str = Field(description="사건 사실관계 요약(자연어). 임베딩 대상 텍스트.")
    outcome: str = Field(description="종결 결과. 예: 'accepted'(고객수용)/'partial'(일부수용)/'rejected'(기각).")
    resolution_summary: str = Field(description="종결 처리 내용 한 줄 요약. 예: '배상비율 50% 지급'.")
    business_days: int = Field(description="접수부터 종결까지 실제 소요 영업일.")
    closed_at: str = Field(description="종결일 YYYY-MM-DD.")


class InternalCaseHit(BaseModel):
    """검색된 내부 유사사례 1건 = InternalComplaintRecord 필드 + 유사도 점수."""

    case_id: str = Field(description="유사 사례의 사건 번호.")
    classification: str = Field(description="그 사례의 사건 유형 분류.")
    outcome: str = Field(description="그 사례의 종결 결과.")
    resolution_summary: str = Field(description="그 사례의 종결 처리 내용 요약.")
    business_days: int = Field(description="그 사례의 실제 처리 소요 영업일.")
    closed_at: str = Field(description="그 사례의 종결일 YYYY-MM-DD.")
    similarity: float = Field(description="질의 대비 유사도 점수(0~1, 코사인 유사도 기반). 높을수록 유사.")


class InternalSimilarCasesResult(BaseModel):
    """내부 민원 유사사례 검색 결과 묶음. `SimilarCasesResult`(#3, 외부 결정문)와 구조는
    비슷하지만 완전히 다른 데이터 소스(우리 서비스 자체 민원 이력)에서 나온다.
    """

    query: str = Field(description="검색에 사용한 질의 텍스트(사건 사실 요약).")
    hits: list[InternalCaseHit] = Field(default_factory=list, description="검색된 내부 유사사례 목록(유사도 내림차순).")
    reasoning: str = Field(description="검색 결과에 대한 한두 문장 요약(건수·평균 유사도 등).")
