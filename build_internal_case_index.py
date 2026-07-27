from __future__ import annotations

"""(a) 오프라인 색인 스크립트 — internal_cases_seed.json → ChromaDB 영속 컬렉션.

`build_index.py`(외부 법령/결정문 → corpus_index.json)와 대칭되는 역할이지만,
데이터도 저장소도 완전히 별개다:

  build_index.py                 이 스크립트
  ------------------------------  ------------------------------
  법령/분쟁조정 결정문(외부)       우리 서비스 자체 과거 민원(내부)
  → corpus_index.json(파일)       → ChromaDB 영속 디렉터리(chroma_internal_cases/)
  retrieval.py::VectorStore 검색  internal_case_search.py::InternalCaseStore 검색

기존 build_index.py/retrieval.py/corpus_index.json 은 이 스크립트가 전혀 건드리지 않는다.

기본 임베딩은 chromadb 내장 기본 함수(로컬 ONNX, API 키 불필요)라 오프라인에서
바로 색인이 된다. --embed-fn 로 retrieval.py 가 이미 갖춘 Gemini/로컬
sentence-transformers 임베딩 함수를 재사용할 수도 있다(그 파일은 import만 함).
"""

import argparse
import json
from pathlib import Path
from typing import Any

import chromadb
from chromadb.api.types import Documents, Embeddings

from .internal_case_schemas import InternalComplaintRecord

_HERE = Path(__file__).parent
SEED_PATH = _HERE / "internal_cases_seed.json"
PERSIST_DIR = _HERE / "chroma_internal_cases"
COLLECTION_NAME = "internal_complaints"


def load_seed(path: Path = SEED_PATH) -> list[InternalComplaintRecord]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [InternalComplaintRecord(**row) for row in raw]


def _embed_text(record: InternalComplaintRecord) -> str:
    """임베딩 대상 텍스트 — 사실관계 + 분류 라벨(검색 질의와 어휘를 맞추기 위해)."""
    return f"{record.classification}. {record.facts}"


class _RetrievalEmbedFnAdapter:
    """retrieval.py::EmbedFn(texts, is_query) 를 chromadb EmbeddingFunction 규격으로 감싼다.

    chromadb 는 색인·질의 양쪽에서 같은 __call__ 을 쓰므로, 색인 시에는
    is_query=False 로 고정한다(질의 임베딩은 internal_case_search.py 가 검색 시점에
    별도로 만든다 — 그래서 이 어댑터는 build 스크립트 전용이다).
    """

    def __init__(self, embed_fn) -> None:
        self._embed_fn = embed_fn

    def __call__(self, input: Documents) -> Embeddings:
        return self._embed_fn(list(input), False)

    def name(self) -> str:
        return "retrieval-embed-fn-adapter"


def _resolve_embedding_function(kind: str):
    if kind == "default":
        return None  # chromadb 기본값(로컬 ONNX, 키 불필요)에 위임
    from .retrieval import default_gemini_embed_fn, default_local_embed_fn

    if kind == "gemini":
        return _RetrievalEmbedFnAdapter(default_gemini_embed_fn())
    if kind == "local":
        return _RetrievalEmbedFnAdapter(default_local_embed_fn())
    raise ValueError(f"알 수 없는 --embed-fn 값: {kind}")


def build_index(
    *,
    seed_path: Path = SEED_PATH,
    persist_dir: Path = PERSIST_DIR,
    embed_fn_kind: str = "default",
) -> int:
    """internal_cases_seed.json 을 읽어 ChromaDB 영속 컬렉션을 (재)생성한다.

    반환값은 색인된 레코드 수. 컬렉션이 이미 있으면 지우고 새로 만든다(멱등 재실행).
    """
    records = load_seed(seed_path)
    client = chromadb.PersistentClient(path=str(persist_dir))

    embedding_function = _resolve_embedding_function(embed_fn_kind)
    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass
    # hnsw:space="cosine" 을 명시해야 query() 가 돌려주는 distance 로 코사인 유사도
    # (1 - distance)를 그대로 계산할 수 있다(기본값은 l2라 값 해석이 달라짐).
    kwargs: dict[str, Any] = {"name": COLLECTION_NAME, "metadata": {"hnsw:space": "cosine"}}
    if embedding_function is not None:
        kwargs["embedding_function"] = embedding_function
    collection = client.create_collection(**kwargs)

    collection.add(
        ids=[r.case_id for r in records],
        documents=[_embed_text(r) for r in records],
        metadatas=[
            {
                "case_id": r.case_id,
                "product_en": r.product_en,
                "classification": r.classification,
                "outcome": r.outcome,
                "resolution_summary": r.resolution_summary,
                "business_days": r.business_days,
                "closed_at": r.closed_at,
            }
            for r in records
        ],
    )
    return len(records)


def main() -> None:
    parser = argparse.ArgumentParser(description="internal_cases_seed.json → ChromaDB 색인")
    parser.add_argument(
        "--embed-fn",
        choices=["default", "gemini", "local"],
        default="default",
        help="default=chromadb 내장(오프라인, 키 불필요) · gemini/local=retrieval.py 임베딩 재사용",
    )
    args = parser.parse_args()
    n = build_index(embed_fn_kind=args.embed_fn)
    print(f"색인 완료: {n}건 → {PERSIST_DIR} (컬렉션: {COLLECTION_NAME}, embed-fn: {args.embed_fn})")


if __name__ == "__main__":
    main()
