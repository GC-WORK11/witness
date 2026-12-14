"""Cross-check native engine vs pure-Python reference on randomized inputs."""
import random, sys
sys.path.insert(0, '.')
from witness.native import load_engine, make_posting, native_intersect

lib = load_engine()
print('abi ok')

def ref_intersect(a, pa, b, pb):
    sa, sb = set(a), set(b)
    out = sorted(x for x in sa & sb)
    proofs = []
    for x in out:
        proofs.append(pa[a.index(x)] + pb[b.index(x)])
    return out, proofs

random.seed(7)
fails = 0
for trial in range(200):
    na, nb = random.randint(0, 40), random.randint(0, 40)
    a = sorted(random.sample(range(200), na))
    b = sorted(random.sample(range(200), nb))
    pa = [[(random.randint(0, 999), random.randint(0, 999)) for _ in range(random.randint(1, 3))] for _ in a]
    pb = [[(random.randint(0, 999), random.randint(0, 999)) for _ in range(random.randint(1, 3))] for _ in b]
    pla, _ = make_posting(a, pa)
    plb, _ = make_posting(b, pb)
    surv, proofs = native_intersect(lib, pla, plb)
    esurv, eproofs = ref_intersect(a, pa, b, pb)
    if surv != esurv:
        fails += 1
        print('MISMATCH candidates', trial)
        continue
    ok = True
    for i, x in enumerate(surv):
        if sorted(proofs[i]) != sorted(eproofs[i]):
            ok = False
    if not ok:
        fails += 1
        print('MISMATCH proofs', trial)
print('intersect trials 200 fails', fails)
assert fails == 0
