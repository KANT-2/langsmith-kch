"""법·규정 검색 (Advanced RAG). 담당: 데이터·도메인 (파트 data). 검색은 Kiwi BM25 + Dense Hybrid.

들어갈 것 (예정):
- ingest.py  data/sources/ 원문 적재 → 조항·표 단위 청킹 (문서 ID·조항·시행일 보존)
- index.py   임베딩 → pgvector 색인
- search.py  Dense + BM25, 업종·시점 필터
- tools.py   에이전트 도구: search_rules, read_source
"""
