from __future__ import annotations

"""내부 민원 유사사례 검색 — ChromaDB 기반, retrieval.py(외부 코퍼스)와 독립.

`retrieval.py::VectorStore`는 corpus_index.json(법령·금감원 분쟁조정 결정문, 외부
데이터)을 대상으로 한다. 이 모듈은 **우리 서비스가 과거에 실제로 접수·종결한
민원**(internal_cases_seed.json → build_internal_case_index.py 로 색인)을 대상으로
"지금 들어온 민원과 의미적으로 비슷한 우리 사례"를 찾는다 — 완전히 다른 용도·데이터.

이 모듈은 agent.py 의 처리 흐름에서 호출되지 않는다(이번 스코프는 검색 기능
자체까지만 — 에이전트/파이프라인 연결은 별도 작업).
"""

from pathlib import Path

import chromadb

from .build_internal_case_index import COLLECTION_NAME, PERSIST_DIR, _resolve_embedding_function
from .internal_case_schemas import InternalCaseHit, InternalSimilarCasesResult


class InternalCaseStore:
    """색인된 내부 민원 컬렉션 위에서 유사사례를 검색한다.

    embed_fn_kind 는 `build_internal_case_index.py --embed-fn` 과 반드시 일치해야
    한다 — 색인 때와 다른 임베딩으로 질의하면 벡터 공간이 어긋나 검색이 무의미해진다.
    """

    def __init__(
        self,
        *,
        persist_dir: Path = PERSIST_DIR,
        embed_fn_kind: str = "default",
    ) -> None:
        self._client = chromadb.PersistentClient(path=str(persist_dir))
        embedding_function = _resolve_embedding_function(embed_fn_kind)
        kwargs = {"name": COLLECTION_NAME}
        if embedding_function is not None:
            kwargs["embedding_function"] = embedding_function
        try:
            self._collection = self._client.get_collection(**kwargs)
        except Exception as exc:
            raise RuntimeError(
                f"내부 민원 컬렉션 '{COLLECTION_NAME}' 을 {persist_dir} 에서 찾을 수 없습니다. "
                "먼저 `python -m complaint_processing.build_internal_case_index` 를 실행하세요."
            ) from exc

    def search(
        self,
        facts: str,
        *,
        product_en: str | None = None,
        k: int = 3,
    ) -> InternalSimilarCasesResult:
        """사건 사실(facts)로 내부 민원 이력 중 유사사례를 검색한다.

        product_en 을 주면 메타데이터 완전일치로 먼저 좁힌 뒤 유사도 순으로 반환한다.
        """
        where = {"product_en": product_en} if product_en else None
        result = self._collection.query(
            query_texts=[facts],
            n_results=k,
            where=where,
        )

        ids = result.get("ids", [[]])[0]
        metadatas = result.get("metadatas", [[]])[0]
        distances = result.get("distances", [[]])[0]

        hits = [
            InternalCaseHit(
                case_id=meta["case_id"],
                classification=meta["classification"],
                outcome=meta["outcome"],
                resolution_summary=meta["resolution_summary"],
                business_days=meta["business_days"],
                closed_at=meta["closed_at"],
                similarity=max(0.0, 1.0 - dist),
            )
            for _id, meta, dist in zip(ids, metadatas, distances)
        ]

        if not hits:
            reasoning = f"내부 민원 이력 중 '{product_en or facts}' 유형의 유사사례를 찾지 못했습니다."
        else:
            avg_sim = sum(h.similarity for h in hits) / len(hits)
            reasoning = f"내부 민원 이력에서 유사 {len(hits)}건 검색 (평균 유사도 {avg_sim:.2f})."

        return InternalSimilarCasesResult(query=facts, hits=hits, reasoning=reasoning)
