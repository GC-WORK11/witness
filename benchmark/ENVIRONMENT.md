# Environment

Tested harness-side environment:

- Python 3.11+ (the pinned web/fastapi dependency tree declares requires-python >=3.11; 3.10 will fail dependency resolution)
- `numpy`
- `pyarrow`
- optional independent cross-check: `pytrec-eval-terrier`
- Java 11+ only for Anserini/Lucene retrieval reproduction
- `zstd` only for compressed artifact transport

Install Python scoring dependencies:

```bash
# from the repo root — creates benchmark/.venv with all pinned dependencies:
make -f benchmark/Makefile.hotpotqa-reproduce setup-python
# (or equivalently: python3.11 -m venv benchmark/.venv && benchmark/.venv/bin/pip install -r benchmark/requirements.txt)
```

Resource scale for full HotpotQA reproduction: about 11.2GB public parquet download, 21.4GB float32 memory-mapped dense cache, ~1.3GiB Anserini index, and CPU-only exact retrieval. No GPU or paid inference is used by the harness.

Smoke tests are synthetic and require no benchmark download.
