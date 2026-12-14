# Porting note (public-repo copy)

This directory is the public-repo port of the scaling harness. Scripts, config,
the rendered README, and the canonical small result files are included verbatim.
The bulky regenerable inputs (BEIR hotpotqa train parquets, extracted noun-phrase
tables, CSR graph binaries, per-query measurement rows) are NOT committed — they
regenerate deterministically: `python3 scripts/run_all.py` executes the full
pipeline end to end (acquisition → extraction → graph construction → measurement
→ validation → README render). Paths below refer to this directory as root;
result files cited as `data/results/...` are present under `data/results/` here.
