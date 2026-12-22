| 설정 | dev Hit@3 | dev Hit@5 | dev MRR@3 | dev 무근거 오반환 | holdout Hit@3 | holdout Hit@5 | holdout 무근거 오반환 | 답변형 비워짐(all) |
|---|---|---|---|---|---|---|---|---|
| bm25|gate=False | 0.95 | 0.95 | 0.7667 | 0.75 | 0.6 | 0.7 | 1.0 | 0 |
| bm25|gate=raw | 0.75 | 0.75 | 0.5667 | 0.0 | 0.6 | 0.7 | 0.0 | 1 |
| bm25|gate=expanded | 0.95 | 0.95 | 0.7667 | 0.0 | 0.6 | 0.7 | 0.0 | 1 |
| small|base|gate=False | 0.75 | 0.9 | 0.6167 | 1.0 | 0.7 | 1.0 | 1.0 | 0 |
| small|base|gate=raw | 0.7 | 0.7 | 0.5333 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| small|base|gate=expanded | 0.85 | 0.9 | 0.65 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| small|dense_expand|gate=False | 0.9 | 0.9 | 0.7417 | 1.0 | 0.7 | 1.0 | 1.0 | 0 |
| small|dense_expand|gate=raw | 0.7 | 0.7 | 0.5417 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| small|dense_expand|gate=expanded | 0.9 | 0.9 | 0.7417 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| small|w_bm25=1.5|gate=False | 0.9 | 0.9 | 0.6667 | 1.0 | 0.7 | 1.0 | 1.0 | 0 |
| small|w_bm25=1.5|gate=raw | 0.7 | 0.7 | 0.5333 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| small|w_bm25=1.5|gate=expanded | 0.9 | 0.9 | 0.675 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| small|w_bm25=2.0|gate=False | 0.85 | 0.95 | 0.7167 | 1.0 | 0.7 | 0.9 | 1.0 | 0 |
| small|w_bm25=2.0|gate=raw | 0.65 | 0.75 | 0.5667 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| small|w_bm25=2.0|gate=expanded | 0.9 | 0.95 | 0.7333 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| small|dense_expand+w_bm25=1.5|gate=False | 0.9 | 0.9 | 0.7417 | 1.0 | 0.7 | 1.0 | 1.0 | 0 |
| small|dense_expand+w_bm25=1.5|gate=raw | 0.7 | 0.7 | 0.5417 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| small|dense_expand+w_bm25=1.5|gate=expanded | 0.9 | 0.9 | 0.7417 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| small|dense_expand+w_bm25=2.0|gate=False | 0.9 | 0.95 | 0.8167 | 1.0 | 0.7 | 0.9 | 1.0 | 0 |
| small|dense_expand+w_bm25=2.0|gate=raw | 0.7 | 0.75 | 0.6167 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| small|dense_expand+w_bm25=2.0|gate=expanded | 0.9 | 0.95 | 0.8167 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| large|base|gate=False | 0.75 | 0.95 | 0.6583 | 1.0 | 0.8 | 0.9 | 1.0 | 0 |
| large|base|gate=raw | 0.6 | 0.7 | 0.5083 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| large|base|gate=expanded | 0.8 | 0.95 | 0.6833 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| large|dense_expand|gate=False | 0.85 | 0.95 | 0.7333 | 1.0 | 0.8 | 0.9 | 1.0 | 0 |
| large|dense_expand|gate=raw | 0.65 | 0.75 | 0.5583 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| large|dense_expand|gate=expanded | 0.85 | 0.95 | 0.7333 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| large|w_bm25=1.5|gate=False | 0.8 | 0.95 | 0.675 | 1.0 | 0.7 | 0.9 | 1.0 | 0 |
| large|w_bm25=1.5|gate=raw | 0.7 | 0.75 | 0.5417 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| large|w_bm25=1.5|gate=expanded | 0.85 | 0.95 | 0.7 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| large|w_bm25=2.0|gate=False | 0.85 | 0.95 | 0.675 | 1.0 | 0.7 | 0.9 | 1.0 | 0 |
| large|w_bm25=2.0|gate=raw | 0.7 | 0.75 | 0.5333 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| large|w_bm25=2.0|gate=expanded | 0.85 | 0.95 | 0.6833 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| large|dense_expand+w_bm25=1.5|gate=False | 0.9 | 0.95 | 0.775 | 1.0 | 0.7 | 0.9 | 1.0 | 0 |
| large|dense_expand+w_bm25=1.5|gate=raw | 0.7 | 0.75 | 0.575 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| large|dense_expand+w_bm25=1.5|gate=expanded | 0.9 | 0.95 | 0.775 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| large|dense_expand+w_bm25=2.0|gate=False | 0.9 | 0.95 | 0.7583 | 1.0 | 0.7 | 0.9 | 1.0 | 0 |
| large|dense_expand+w_bm25=2.0|gate=raw | 0.7 | 0.75 | 0.5583 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |
| large|dense_expand+w_bm25=2.0|gate=expanded | 0.9 | 0.95 | 0.7583 | 0.0 | 0.7 | 0.7 | 0.0 | 1 |

임베딩 비용 $0.00317
