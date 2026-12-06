"""Recompute retrieval metrics from raw result files, per split and per input
form, excluding cases where dense retrieval silently failed (all dense scores
0 in a dense/hybrid run) — those cases measured BM25, not the configuration.

    python eval/analyze.py eval/results/abl_*.jsonl
"""
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CASES = {json.loads(l)["id"]: json.loads(l) for l in open(ROOT / "eval" / "testset.jsonl", encoding="utf-8")}


def dense_failed(row, name):
    if not any(m in name for m in ("dense", "hybrid")):
        return False
    if "dense_failed_bm25_only" in row.get("flags", []):
        return True
    return bool(row["retrieval"]) and all(h.get("dense", 0) == 0 for h in row["retrieval"])


def metrics(rows):
    out = {}
    ans = [r for r in rows if r["type"] == "answer"]
    for label, sel in [("test", [r for r in ans if CASES[r["id"]].get("split") == "test"]),
                       ("dev", [r for r in ans if CASES[r["id"]].get("split") == "dev"])]:
        if sel:
            out[label] = {k: round(statistics.mean(float(r["score"][k]) for r in sel), 3)
                          for k in ("hit@1", "family@1", "hit@k", "rr") if k in sel[0]["score"]} | {"n": len(sel)}
            if "family@1" not in sel[0]["score"]:  # older runs: compute family from case data
                out[label]["family@1"] = round(statistics.mean(
                    float(bool(r["retrieval"]) and r["retrieval"][0]["id"] in CASES[r["id"]]["family"]) for r in sel), 3)
    forms = defaultdict(list)
    for r in ans:
        if CASES[r["id"]].get("split") == "test":
            forms[r["form"]].append(float(r["score"]["hit@1"]))
    out["test_hit@1_by_form"] = {f: round(statistics.mean(v), 2) for f, v in sorted(forms.items())}
    mt = [r for r in rows if r["type"] == "multi_turn"]
    if mt:
        out["multi_turn_hit@1"] = round(statistics.mean(float(r["score"]["hit@1"]) for r in mt), 3)
    nc = [r for r in rows if r["type"] == "not_covered"]
    if nc:
        out["not_covered_abstained"] = round(statistics.mean(float(r["score"]["abstained"]) for r in nc), 3)
    return out


def main(paths):
    table = {}
    for p in paths:
        name = Path(p).stem
        rows = [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]
        valid = [r for r in rows if not dense_failed(r, name)]
        m = metrics(valid)
        m["cases_total"], m["excluded_dense_failures"] = len(rows), len(rows) - len(valid)
        table[name] = m
        print(f"\n== {name}  (valid {len(valid)}/{len(rows)})")
        for k, v in m.items():
            print(f"   {k}: {v}")
    out = ROOT / "eval" / "results" / "ablation_table.json"
    out.write_text(json.dumps(table, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:])
