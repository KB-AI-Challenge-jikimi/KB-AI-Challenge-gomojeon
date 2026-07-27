from __future__ import annotations

"""내부 민원 유사사례 검색(ChromaDB) 테스트.

기존 tests/test_golden_frames.py 등 19개 테스트는 이 파일과 완전히 독립이다 —
agent.py/schemas.py/retrieval.py 흐름을 전혀 거치지 않는다.

임시 디렉터리에 색인을 새로 만들어 검색하므로, 저장소에 커밋된
chroma_internal_cases/(있다면)를 건드리지 않는다.
"""

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_PKG = _HERE.parent
_ROOT = _PKG.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from complaint_processing.build_internal_case_index import build_index, load_seed
from complaint_processing.internal_case_schemas import InternalSimilarCasesResult
from complaint_processing.internal_case_search import InternalCaseStore


def _build_temp_index(tmp_path: Path) -> Path:
    persist_dir = tmp_path / "chroma_internal_cases"
    n = build_index(persist_dir=persist_dir, embed_fn_kind="default")
    assert n == len(load_seed())
    return persist_dir


def test_seed_loads_and_validates() -> None:
    records = load_seed()
    assert len(records) >= 20
    assert all(r.case_id for r in records)
    # product_en 값이 여러 유형에 걸쳐 있어야 필터 검색 테스트가 의미 있다.
    assert {r.product_en for r in records} >= {"ELS mis-selling", "DLF loss", "insurance claim denial"}


def test_search_returns_same_product_type_and_valid_schema(tmp_path: Path) -> None:
    persist_dir = _build_temp_index(tmp_path)
    store = InternalCaseStore(persist_dir=persist_dir)

    result = store.search(
        "안정추구형 고객에게 원금손실형 ELS를 권유하며 손실 가능성 설명 없이 원금 보장처럼 안내함",
        product_en="ELS mis-selling",
        k=3,
    )

    assert isinstance(result, InternalSimilarCasesResult)
    assert result.hits, "유사사례가 최소 1건은 검색돼야 한다"
    assert len(result.hits) <= 3
    for hit in result.hits:
        assert hit.classification == "ELS 불완전판매"
        assert 0.0 <= hit.similarity <= 1.0
    # 유사도 내림차순 정렬 확인
    sims = [h.similarity for h in result.hits]
    assert sims == sorted(sims, reverse=True)


def test_search_filters_by_product_en(tmp_path: Path) -> None:
    persist_dir = _build_temp_index(tmp_path)
    store = InternalCaseStore(persist_dir=persist_dir)

    result = store.search(
        "실손보험 청구 시 약관 해석 차이로 보험금 지급이 거절됨",
        product_en="insurance claim denial",
        k=5,
    )

    assert result.hits
    assert all(h.classification.startswith("보험") or "보험" in h.classification for h in result.hits)


def test_search_without_product_filter_still_returns_hits(tmp_path: Path) -> None:
    persist_dir = _build_temp_index(tmp_path)
    store = InternalCaseStore(persist_dir=persist_dir)

    result = store.search("고객이 대출 중도상환수수료를 부당하게 부과받았다고 주장", k=3)

    assert result.hits
    assert result.query


def test_search_no_index_raises_clear_error(tmp_path: Path) -> None:
    empty_dir = tmp_path / "no_such_index"
    try:
        InternalCaseStore(persist_dir=empty_dir)
        assert False, "색인이 없으면 에러가 나야 한다"
    except RuntimeError as exc:
        assert "build_internal_case_index" in str(exc)
