# RAG 테스트용 합성 표본 코퍼스

**실제 법령·약관이 아닙니다.** 검색기 테스트를 위해 만든 합성 문장입니다 (`kind`·`license`에 표시).
형식은 `data/sources/<category>/<source_id>.json` 코퍼스 계약과 같습니다.

| 파일 | 시험하는 것 |
|---|---|
| laws/syn_installment_act.json | 현행 버전, 긴 조항의 항·호 분할 |
| laws/syn_installment_act_2025.json | 옛 버전 (effective_until로 끝남) |
| standard_terms/syn_pilates_terms.json | applies_to (pilates, yoga), claims |
| guides/syn_old_guide.json | 폐지(repealed) 문서 |
| dispute_criteria/syn_fitness_criteria.json | 아직 시행 전(미래 시행일), applies_to fitness |
