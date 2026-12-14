# MuSiQue acquisition pins

The lightweight frozen verifier does not download these inputs. These pins are for full regeneration and custody audit.

## Official benchmark

- Upstream repository: https://github.com/StonyBrookNLP/musique
- License: CC BY 4.0
- Official archive Google Drive id: `1tGdADlNjWFaHLeZZGShh2IRcpO6Lv24h`
- Archive SHA256: `98f839bf2fd5319f5c688aed77901a6d5c30b3b9f9f691ab9a8ecafb045ee0cd` (272,049,578 bytes)
- Member `data/musique_ans_v1.0_dev.jsonl` SHA256: `15fa63794d18a94ce12411aca6e2327e65b6e83b0b1490efab3f1962e48abf3b` (30,439,728 bytes)

## TreeHop precomputed embedding mirror

- Repository: https://github.com/allen-li1231/treehop-rag
- License: MIT
- Commit: `73ded88436970b09f29c54cfcc46dc5877ee688f`
- LFS media base used during acquisition: `https://media.githubusercontent.com/media/allen-li1231/treehop-rag/main/`

| path | SHA256 | bytes |
|---|---|---:|
| `eval_data/musique_dev_processed.jsonl` | `98b38ef2d3590bef7f1bdc480c96679d76f0b317d3cea2092e53cd869ea9ed45` | 28,788,657 |
| `embedding_data/musique/eval_passages.jsonl` | `d755bbb3c1c09f4102b20bf3e2ad90902101001d1832c7f582a56e9b102dfeee` | 11,257,517 |
| `embedding_data/musique/eval_dense.npy` | `96800aa64203050d41b6effd8366ff59d4d95c6dd96e9fab3895aadbb171649c` | 96,325,760 |
| `embedding_data/musique/eval_content_dense.npy` | `22f6b4edb1e5955b0db5546a6a26236c985aa3184258e7c7ee90cc676de8ed6b` | 86,425,728 |
| `embedding_data/musique/index.faiss` | `b5aa97d04d7b4506dea449b174867d9489522e5e4a8dd49c29f154884bb6d89e` | 86,425,645 |
| `embedding_data/musique/index_meta.faiss` | `11098711b1638b1143a413939dbf8cb593df867e4554a6a2d8069ba036334e85` | 63,102 |

Test split policy: never fetch, open, retrieve, score, or use any test split.
