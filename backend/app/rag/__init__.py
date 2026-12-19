"""법·규정 검색 (Advanced RAG). 담당: 데이터·도메인 (파트 data). 검색은 Kiwi BM25 + Dense Hybrid.

- ingest.py  data/sources/<category>/<source_id>.json 적재 → 조항(길면 항·호) 단위 청킹,
             문서 ID·조항·버전·시행일·폐지·claims·applies_to 보존
- index.py   Kiwi 형태소 BM25 + 임베딩(langchain-openai) → 벡터 저장소.
             지금은 메모리 저장소, VectorStore 인터페이스로 pgvector 교체 예정
- search.py  mode = bm25 | dense | hybrid(RRF), 필터 kinds · applies_to · as_of
- tools.py   에이전트 도구 search_rules · read_source, 변환 to_citation · to_grounding_rows

키(OPENAI_API_KEY)가 없으면 Dense는 '사용 불가'로 표시되고 BM25만 동작한다.
"""
