#include "witness_native.h"
#include <algorithm>
#include <cstring>

uint32_t witness_abi_version(void) { return WITNESS_ABI_VERSION; }

static bool sorted_ok(const int64_t *p, size_t n) {
    for (size_t i = 1; i < n; ++i) if (p[i] < p[i-1]) return false;
    return true;
}

int32_t wn_intersect(const WnPostingList *a, const WnPostingList *b,
                     WnPostingListOut *out, size_t *written) {
    if (!a || !b || !out || !written) return -1;
    if (!sorted_ok(a->candidates, a->n) || !sorted_ok(b->candidates, b->n)) return -2;
    size_t ia = 0, ib = 0, w = 0;
    int64_t pi = 0;
    while (ia < a->n && ib < b->n) {
        int64_t ca = a->candidates[ia], cb = b->candidates[ib];
        if (ca < cb) { ++ia; continue; }
        if (cb < ca) { ++ib; continue; }
        if (w >= out->proof_cap_assertions && out->proof_cap_assertions == 0) return -3;
        int64_t a0 = a->proof_index[ia], a1 = a->proof_index[ia+1];
        int64_t b0 = b->proof_index[ib], b1 = b->proof_index[ib+1];
        int64_t na = a1 - a0, nb = b1 - b0;
        if ((size_t)(pi + na + nb) > out->proof_cap_assertions) return -3;
        std::memcpy(out->proof_assertions + pi, a->proof_assertions + a0, sizeof(int64_t) * (size_t)na);
        std::memcpy(out->proof_assertions + pi + na, b->proof_assertions + b0, sizeof(int64_t) * (size_t)nb);
        if (out->proof_rows) {
            std::memcpy(out->proof_rows + pi, a->proof_rows + a0, sizeof(int64_t) * (size_t)na);
            std::memcpy(out->proof_rows + pi + na, b->proof_rows + b0, sizeof(int64_t) * (size_t)nb);
        }
        out->candidates[w] = ca;
        out->proof_index[w] = pi;
        pi += na + nb;
        ++w; ++ia; ++ib;
    }
    out->proof_index[w] = pi;
    out->n = w;
    *written = w;
    return 0;
}

int32_t wn_difference(const WnPostingList *base, const int64_t *excl, size_t excl_n,
                      WnPostingListOut *out, size_t *written) {
    if (!base || !out || !written) return -1;
    if (!sorted_ok(base->candidates, base->n)) return -2;
    if (excl_n && !sorted_ok(excl, excl_n)) return -2;
    size_t i = 0, j = 0, w = 0;
    int64_t pi = 0;
    while (i < base->n) {
        int64_t c = base->candidates[i];
        while (j < excl_n && excl[j] < c) ++j;
        bool hit = (j < excl_n && excl[j] == c);
        int64_t p0 = base->proof_index[i], p1 = base->proof_index[i+1];
        if (!hit) {
            int64_t npr = p1 - p0;
            if ((size_t)(pi + npr) > out->proof_cap_assertions) return -3;
            std::memcpy(out->proof_assertions + pi, base->proof_assertions + p0, sizeof(int64_t) * (size_t)npr);
            if (out->proof_rows)
                std::memcpy(out->proof_rows + pi, base->proof_rows + p0, sizeof(int64_t) * (size_t)npr);
            out->candidates[w] = c;
            out->proof_index[w] = pi;
            pi += npr;
            ++w;
        }
        ++i;
    }
    out->proof_index[w] = pi;
    out->n = w;
    *written = w;
    return 0;
}

int32_t wn_select_affected(const int64_t *deps, const int64_t *deps_index,
                           size_t n_collections,
                           const int64_t *keys, size_t n_keys,
                           uint8_t *affected) {
    if (!deps_index || !keys || !affected) return -1;
    if (n_keys && !sorted_ok(keys, n_keys)) return -2;
    std::memset(affected, 0, n_collections);
    for (size_t c = 0; c < n_collections; ++c) {
        int64_t d0 = deps_index[c], d1 = deps_index[c+1];
        /* deps per collection must be sorted ascending for binary search */
        for (int64_t k = d0; k < d1; ++k) {
            if (std::binary_search(keys, keys + n_keys, deps[k])) { affected[c] = 1; break; }
        }
    }
    return 0;
}

int32_t wn_support_delta(const int64_t *before, size_t n_before,
                         const int64_t *after, size_t n_after,
                         int64_t *added, size_t *n_added, size_t cap_added,
                         int64_t *lost, size_t *n_lost, size_t cap_lost) {
    if (!n_added || !n_lost) return -1;
    size_t i = 0, j = 0, na = 0, nl = 0;
    while (i < n_before || j < n_after) {
        if (i < n_before && (j >= n_after || before[i] < after[j])) {
            if (nl >= cap_lost) return -3;
            lost[nl++] = before[i++];
        } else if (j < n_after && (i >= n_before || after[j] < before[i])) {
            if (na >= cap_added) return -3;
            added[na++] = after[j++];
        } else { ++i; ++j; }
    }
    *n_added = na; *n_lost = nl;
    return 0;
}
