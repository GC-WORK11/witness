"""Cross-encoder re-ranking stage for witness retrieval cascades.

The measured cascade on HotpotQA dev (5,447 queries, frozen candidates,
byte-pinned evidence in benchmark/hotpotqa/ce/):

    vector RAG dense-only            72.33 nDCG@10
    dense + cross-encoder            82.27
    graph-on + cross-encoder         84.81
    union-pool + cross-encoder       84.93

The re-ranker re-orders existing retrieval candidates only. It never fetches
new text and never touches official test splits. torch/transformers are
optional runtime dependencies: the module imports without them and raises a
clear error only when inference is actually requested.
"""
from __future__ import annotations

import os

DEFAULT_MODEL = 'BAAI/bge-reranker-v2-m3'


def _load_torch():
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            'witness.rerank requires torch and transformers at inference time: '
            'pip install torch transformers'
        ) from exc
    import torch
    import transformers
    return torch, transformers


class CrossEncoder:
    """Batch cross-encoder re-ranker over (query, passage) pairs.

    device: 'cuda' when available unless overridden; fp16 on GPU, fp32 on CPU.
    """

    def __init__(self, model: str = DEFAULT_MODEL, device: str | None = None,
                 batch_size: int = 32, max_length: int = 512):
        torch, transformers = _load_torch()
        self._torch = torch
        if device is None:
            device = 'cuda' if torch.cuda.is_available() else 'cpu'
        self.device = device
        self.batch_size = batch_size
        self.max_length = max_length
        dtype = torch.float16 if device == 'cuda' else torch.float32
        self._tok = transformers.AutoTokenizer.from_pretrained(model)
        self._model = transformers.AutoModelForSequenceClassification.from_pretrained(
            model, torch_dtype=dtype)
        self._model.to(device).eval()
        self.model_name = model

    def score_pairs(self, pairs: list[tuple[str, str]]) -> list[float]:
        """Score (query, passage) pairs; higher is more relevant."""
        torch = self._torch
        scores: list[float] = []
        with torch.no_grad():
            for i in range(0, len(pairs), self.batch_size):
                chunk = pairs[i:i + self.batch_size]
                qs = [q for q, _ in chunk]
                ds = [d for _, d in chunk]
                enc = self._tok(qs, ds, padding=True, truncation=True,
                                max_length=self.max_length, return_tensors='pt').to(self.device)
                out = self._model(**enc).logits
                if out.dim() == 2 and out.size(-1) == 1:
                    out = out.squeeze(-1)
                scores.extend(float(x) for x in out.detach().float().cpu())
        return scores

    def rerank(self, query: str, candidates: list[tuple[str, str]],
               top_k: int | None = None) -> list[tuple[str, float]]:
        """Re-order (doc_id, passage_text) candidates for one query.

        Returns [(doc_id, score)] sorted by descending score. Exact ties order
        lexically by doc_id so fp16 nondeterminism never changes a ranking.
        """
        pairs = [(query, text) for _, text in candidates]
        scores = self.score_pairs(pairs)
        rows = list(zip((doc for doc, _ in candidates), scores))
        rows.sort(key=lambda x: (-round(x[1], 6), x[0]))
        if top_k is not None:
            rows = rows[:top_k]
        return rows
