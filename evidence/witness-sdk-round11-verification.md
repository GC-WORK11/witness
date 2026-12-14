# Witness SDK round-11 verification

Date: 2026-12-13. Verdict: **release-candidate validation closure passes** on the exact round-11 bytes.

## Artifact identity and delta

- Wheel SHA256 verified exactly: `9b62746bbd14b9a7f6dee5b3484dba41567fb59a30cb1cec8aefe6c663b4d625`.
- Fresh clean-venv install succeeded.
- Zip-member comparison round-10 -> round-11 changed only `witness/client.py` and the generated `RECORD`; no other package members changed. This matches the claimed validation-only delta.

## Exact-provenance validation closure

`verify_round10_complete.py` plus the extended bool/float repro pass on round 11. Every rejection is pre-write and transactional (`post_counts=0`, `post_state_empty=true`):

- `quote=None`: explicit validation rejection (`missing quote`)
- non-string quote: explicit validation rejection (`quote is not a string`), not incidental `TypeError`
- both offsets missing: explicit validation rejection (`missing offsets`)
- half-specified offsets: rejected
- boolean or float offsets: explicit validation rejection (`offsets are not integers`)
- negative, inverted, zero-length, and span-length-mismatched offsets: rejected
- valid exact extraction remains accepted; valid/idempotent behavior in the round-8 transactional battery remains intact

The round-8 transactional battery also passes unchanged: empty quote, negative/inverted/half offsets, intrabatch conflict, sequential conflict transactionality, and byte-identical idempotent re-ingest.

## Overlay union verification

The round-10/11 maintenance overlay behavior remains correct:

- same relation asserted independently in two inputs unions two independent supports (`ev-a`, `ev-b`)
- byte-identical duplicate evidence dedupes to one support
- withdrawing one input leaves the other independent support and proof changes accordingly

## Quickstart and cache repros

- Clean-venv quickstart passes on the exact round-11 bytes.
- Cache-poison race repro: overlapping ingest invalidates impact freshness (`invalid-reads-span-mutation-boundary`), later cached baseline exactly matches replay (`replay_minus_cached=0`), no poisoned hit observed.
- Overlap/epoch repro: overlapping ingest invalidates cache, honest `invalid-reads-span-mutation-boundary` freshness is reported, and clean same-client operation retains the documented `same-client-writes-only` label.

No residual defect was found in round 11 under the previously failing round-10 repro classes.

## Evidence file SHAs

- complete validation repro: `06ae9604f737989e8a0316e3d333b7550e3e61429aaa50991a2649fd39d09d49`
- extended bool/float repro: `a6d069c06da67ec18455da3cce65a45e46e40abf2cf1400026acb4d56a80689f`
- transactional battery: `acea4096b9f24c3ec9d44aeb6d50085fd0d83db9264e8383c1cef60a265c52af`
- quickstart: `bc483e17587e259087a28830922a620ee1b4411ca04eb2cd5a83feef7ffceb51`
- cache-poison race: `ccb82d351e0df0c25d4ed3cfce33b9e9c1466b5a9bf134fb9a4d00412e4a634d`
- overlap/epoch repro: `a74c032743d552f739bfe8fcd5acc04a18b4a9f81c4e69d1536d99b6976b76b3`
