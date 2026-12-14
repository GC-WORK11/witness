/* Witness native engine — versioned C ABI.
 * ABI contract: caller reads witness_abi_version() and passes exactly the
 * struct layout for that version. All integer ids are interned by the caller;
 * the engine performs pure algebra over sorted id arrays.
 */
#ifndef WITNESS_NATIVE_H
#define WITNESS_NATIVE_H

#include <stdint.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

#define WITNESS_ABI_VERSION 1u

uint32_t witness_abi_version(void);

/* A posting list: parallel arrays of candidate ids and proof spans.
 * candidates must be sorted ascending by id.
 * proof_index has length n+1: proofs for candidate i are
 * proof_rows[proof_index[i] .. proof_index[i+1]).
 * Each proof row references assertion/evidence/source ids interned as int64.
 */
typedef struct {
    const int64_t *candidates;   /* length n, sorted ascending */
    size_t n;
    const int64_t *proof_index;  /* length n+1 (int64 for ABI simplicity) */
    const int64_t *proof_assertions; /* length proof_index[n] */
    const int64_t *proof_rows;   /* proof step row ids, same length as assertions */
} WnPostingList;

typedef struct {
    int64_t *candidates;
    size_t n;
    int64_t *proof_index;
    int64_t *proof_assertions;
    int64_t *proof_rows;
    size_t proof_cap_assertions; /* allocated capacity of proof arrays */
} WnPostingListOut;

/* Intersect two posting lists. Survivors carry the concatenated proof rows of
 * both inputs (a-rows then b-rows per survivor, preserving order). Caller
 * provides out buffers sized for the worst case; returns 0 on success,
 * negative on capacity/ordering errors; *written holds survivor count. */
int32_t wn_intersect(const WnPostingList *a, const WnPostingList *b,
                     WnPostingListOut *out, size_t *written);

/* Difference: candidates of base absent from excl, proofs copied from base. */
int32_t wn_difference(const WnPostingList *base, const int64_t *excl, size_t excl_n,
                      WnPostingListOut *out, size_t *written);

/* Affected saved-query selection: given per-collection dependency id lists
 * (concatenated, with index) and the correction key ids (interned the same
 * way), mark collections intersecting the correction set.
 * deps_index length = n_collections+1; affected is caller-allocated n_collections bytes. */
int32_t wn_select_affected(const int64_t *deps, const int64_t *deps_index,
                           size_t n_collections,
                           const int64_t *keys, size_t n_keys,
                           uint8_t *affected);

/* Support delta: before/after sorted assertion-id arrays for one entity.
 * Writes added/lost counts; ids into caller buffers (capacity bounded). */
int32_t wn_support_delta(const int64_t *before, size_t n_before,
                         const int64_t *after, size_t n_after,
                         int64_t *added, size_t *n_added, size_t cap_added,
                         int64_t *lost, size_t *n_lost, size_t cap_lost);

#ifdef __cplusplus
}
#endif
#endif
