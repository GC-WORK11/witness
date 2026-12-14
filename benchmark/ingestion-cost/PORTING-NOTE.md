# Porting note

Public-repo port of the ingestion-cost measurement. Scripts, README, and the
analysis artifacts are verbatim, but the 317MB input corpus sample and raw
per-run result JSON are not present in this checkout. `measure_cost.py` does not
regenerate them: it consumes an already prepared `--sample` and
`--sample-manifest`. The missing `prepare_sample.py`, `summarize_results.py`,
`validate_outputs.py`, input custody, raw result JSONL, validation files, and
SHA256SUMS must be committed before the README numbers are outsider-reproducible.
