# Installed-SDK/HydraDB repair benchmarks

These are the binding-fixed v2 benchmark scripts. They are correctness diagnostics, not product speed claims.

The scripts fail closed unless both provenance layers bind:

1. SDK provenance: installed dist-info `direct_url.json` identifies the originating wheel, whose digest is computed dynamically; installed `witness/` files are hashed and validated against `RECORD`.
2. Backend provenance: live HydraDB graph-node process parentage, mapped binary hash, listener socket ownership, Bolt port and bind-mounted store path are verified before benchmarking.

The repair correctness comparison uses actual selective `surviving_paths` canonicalized as complete assertion+evidence tuples and compares them exactly with independent full after-state execution for every affected collection. Skipped collections must have byte-equivalent canonical proof rows before/after. Counts and errors are retained in the machine JSON.

Run through the Makefile fragment:

```bash
make -f benchmark/Makefile.quest-trainfrozen sdk-repair-small \
  SDK_REPAIR_BOLT=bolt://127.0.0.1:7687 \
  SDK_REPAIR_TOKEN_FILE=/path/to/auth-token.user \
  SDK_REPAIR_CONTAINER=hydradb-verify \
  SDK_REPAIR_STORE=/path/to/hydradb/store

make -f benchmark/Makefile.quest-trainfrozen sdk-repair-scale ...
```

The Python environment must already have the exact witness SDK wheel installed. Do not use the withdrawn wheel with prefix `9d1a7804`. The verified successor wheel digest dynamically recovered in the v2 run was `ae8213b5e4924a737deb5ea2ec3e23273bb0b46cda7406bc5a776e195d48920d`; if a later final wheel changes installed files, rerun rather than treating this as binding to the new bytes.
