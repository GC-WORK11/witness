#!/usr/bin/env python3
"""Verify shipped controlled-matrix/synthesis ranking artifacts end to end.

Checks, for each zstd-compressed artifact:
  1. compressed sha256 matches SHA256SUMS.artifacts;
  2. decompressed payload sha256 matches SHA256SUMS.artifact-payloads;
  3. the shared HotpotQA ranking validator accepts the payload;
  4. pytrec_eval mean metrics match the published controlled-matrix values.

This verifies measured artifact outcomes from shipped bytes. It does not regenerate
or prove the upstream generation path for those artifacts.

Run from anywhere with the benchmark environment Python, for example:
  benchmark/.venv/bin/python artifacts/verify_controlled_artifacts.py
"""
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
QRELS = ROOT / "benchmark/evidence/hotpotqa-frozen-rankings-v1/hotpotqa-dev-qrels.sha256-64160cccaccbd85b374a5c06d1f60e93f1f833098d7ff24720f58dc6af5bc439.parquet"
SCORER = ROOT / "benchmark/hotpotqa/score_pytrec.py"

EXPECTED = {
    "ctrlunion-full-ce.jsonl": {"ndcg_cut_10": 0.8452520885387886, "ndcg_cut_100": 0.8503806708726966, "ndcg_cut_2": 0.7971269652580238, "recall_10": 0.8474389572241601, "recall_100": 0.8653387185606756, "recall_2": 0.7573893886543052},
    "ctrlunion-full-sweep-a0.75.jsonl": {"ndcg_cut_10": 0.7685547471382494, "ndcg_cut_100": 0.7904796285570094, "ndcg_cut_2": 0.6979869438748832, "recall_10": 0.7797870387369195, "recall_100": 0.8653387185606756, "recall_2": 0.6431062970442445},
    "lexonlyfull-ce.jsonl": {"ndcg_cut_10": 0.8429669358842365, "ndcg_cut_100": 0.8479514185174758, "ndcg_cut_2": 0.7956770635568319, "recall_10": 0.8436754176610979, "recall_100": 0.861024417110336, "recall_2": 0.7554617220488342},
    "lexonlyfull-sweep-a0.75.jsonl": {"ndcg_cut_10": 0.7659411497958513, "ndcg_cut_100": 0.7875528911559914, "ndcg_cut_2": 0.6957732165042028, "recall_10": 0.776482467413255, "recall_100": 0.861024417110336, "recall_2": 0.6403524876078576},
    "lexsynth-ce.jsonl": {"ndcg_cut_10": 0.8539296730461756, "ndcg_cut_100": 0.8592534028549474, "ndcg_cut_2": 0.8037855555686841, "recall_10": 0.8594639250963834, "recall_100": 0.8779144483201763, "recall_2": 0.7658344042592252},
    "lexsynth-fs-full.jsonl": {"ndcg_cut_10": 0.7721613127658334, "ndcg_cut_100": 0.7937730541259733, "ndcg_cut_2": 0.6957732165042028, "recall_10": 0.7933724986230953, "recall_100": 0.8779144483201763, "recall_2": 0.6403524876078576},
    "synthesis-ce.jsonl": {"ndcg_cut_10": 0.8549967693787446, "ndcg_cut_100": 0.8605626606224192, "ndcg_cut_2": 0.8043832021410318, "recall_10": 0.8614833853497338, "recall_100": 0.8807600514044428, "recall_2": 0.7666605470901413},
    "synthesis-fs-full.jsonl": {"ndcg_cut_10": 0.7742354318030212, "ndcg_cut_100": 0.79616031322178, "ndcg_cut_2": 0.6979869438748832, "recall_10": 0.7952083715806866, "recall_100": 0.8807600514044428, "recall_2": 0.6431062970442445},
    "trivial-bi-fs-full.jsonl": {"ndcg_cut_10": 0.7794899896508666, "ndcg_cut_100": 0.8015475479457858, "ndcg_cut_2": 0.709645324411589, "recall_10": 0.7914448320176244, "recall_100": 0.8773636864328989, "recall_2": 0.6558656140995043},
    "trivial-uni-fs-full.jsonl": {"ndcg_cut_10": 0.7711509161270379, "ndcg_cut_100": 0.794540188644017, "ndcg_cut_2": 0.6997169791745007, "recall_10": 0.7829080227648246, "recall_100": 0.874150908757114, "recall_2": 0.644483201762438},
    "trivialbi-ins-ce.jsonl": {"ndcg_cut_10": 0.8583446665671116, "ndcg_cut_100": 0.8645721596701398, "ndcg_cut_2": 0.8062364832972425, "recall_10": 0.8671745915182669, "recall_100": 0.8889296860657242, "recall_2": 0.7686800073434918},
    "trivialbi-ins-fs-full.jsonl": {"ndcg_cut_10": 0.7837474726881838, "ndcg_cut_100": 0.8058050309831034, "ndcg_cut_2": 0.7096453244115888, "recall_10": 0.8030108316504498, "recall_100": 0.8889296860657242, "recall_2": 0.6558656140995043},
}


def read_sums(path):
    out = {}
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        digest, name = line.split(None, 1)
        out[name.strip()] = digest.strip()
    return out


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    compressed_sums = read_sums(ARTIFACTS / "SHA256SUMS.artifacts")
    payload_sums = read_sums(ARTIFACTS / "SHA256SUMS.artifact-payloads")
    results = {}
    failures = []
    with tempfile.TemporaryDirectory(prefix="witness-controlled-artifacts-") as td:
        tmp = Path(td)
        for payload_name, expected_metrics in sorted(EXPECTED.items()):
            zname = payload_name + ".zst"
            zpath = ARTIFACTS / zname
            item = {"compressed_sha256": None, "payload_sha256": None, "queries": None, "metrics_exact": False}
            try:
                if not zpath.exists():
                    raise RuntimeError(f"missing {zname}")
                item["compressed_sha256"] = sha256_file(zpath)
                if item["compressed_sha256"] != compressed_sums.get(zname):
                    raise RuntimeError("compressed sha256 mismatch")

                payload_path = tmp / payload_name
                h = hashlib.sha256()
                with open(payload_path, "wb") as out:
                    proc = subprocess.Popen(["zstd", "-dc", str(zpath)], stdout=subprocess.PIPE)
                    assert proc.stdout is not None
                    for chunk in iter(lambda: proc.stdout.read(1024 * 1024), b""):
                        h.update(chunk)
                        out.write(chunk)
                    rc = proc.wait()
                if rc != 0:
                    raise RuntimeError(f"zstd decompress exited {rc}")
                item["payload_sha256"] = h.hexdigest()
                if item["payload_sha256"] != payload_sums.get(payload_name):
                    raise RuntimeError("payload sha256 mismatch")

                proc = subprocess.run(
                    [sys.executable, str(SCORER), "--qrels", str(QRELS), "--ranking", str(payload_path)],
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                if proc.returncode != 0:
                    raise RuntimeError("scorer failed: " + proc.stderr.strip()[:500])
                scored = json.loads(proc.stdout)
                means = scored["means"]
                item["queries"] = scored["queries"]
                diffs = {k: abs(float(means.get(k, -1)) - v) for k, v in expected_metrics.items()}
                item["metrics_exact"] = bool(scored["queries"] == 5447 and all(v <= 1e-15 for v in diffs.values()))
                item["max_abs_metric_delta"] = max(diffs.values())
                if not item["metrics_exact"]:
                    raise RuntimeError("metric mismatch: " + json.dumps(diffs, sort_keys=True))
                item["status"] = "pass"
            except Exception as e:
                item["status"] = "fail"
                item["error"] = str(e)
                failures.append({"artifact": payload_name, "error": str(e)})
            results[payload_name] = item
            payload_path = tmp / payload_name
            if payload_path.exists():
                payload_path.unlink()

    report = {
        "schema_version": "controlled-artifacts-verification-v1",
        "scope": "score-verifiable measured artifact outcomes; generation-path provenance not claimed",
        "artifacts_checked": len(results),
        "failures": failures,
        "results": results,
        "status": "pass" if not failures and len(results) == len(EXPECTED) else "fail",
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
