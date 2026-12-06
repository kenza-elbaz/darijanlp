"""Rebuild data/corpus/procedures.jsonl from the raw sections collected by
collect_idarati.py. Kept separate from collection so that mapping fixes never
require hitting the portal again (and the raw file stays the source of truth).

    python scripts/normalize_corpus.py
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "corpus" / "raw_idarati.jsonl"
OUT = ROOT / "data" / "corpus" / "procedures.jsonl"

# Checked in this order; the first match wins. "delay" must come before
# "issuing" because its Arabic heading also contains "تسليم" (delivery).
FIELDS = [
    ("documents", ["الوثائق", "required documents", "pièces"]),
    ("delay", ["أجل", "آجال", "مدة", "time taken", "délai"]),
    ("receiving_office", ["استلام", "إيداع", "تلقي", "receiving", "dépôt"]),
    ("issuing_office", ["بمعالجة", "تسليم", "المسلمة", "issuing", "délivr", "traitement"]),
    ("cost", ["التكلفة", "الكلفة", "cost", "coût", "frais"]),
    ("legal_refs", ["النصوص", "قانوني", "legal", "juridique"]),
]
ADMIN = re.compile(r"^(وزارة|المديرية|الوكالة|المكتب|الصندوق|الجماعة|المندوبية|الأمانة|رئاسة|مجلس|الخزينة)")


def main(collected_at: str):
    procs, seen = [], set()
    for n, line in enumerate(RAW.read_text(encoding="utf-8").splitlines(), 1):
        raw = json.loads(line)
        if raw["url"] in seen:
            continue
        seen.add(raw["url"])
        f = {k: [] for k, _ in FIELDS}
        for sec in raw["sections"]:
            head = sec["heading"].lower()
            for field, keys in FIELDS:
                if any(k in head for k in keys):
                    f[field].extend(v.strip() for v in sec["values"] if v.strip())
                    break
        purpose = raw.get("purpose", "").strip()
        admin = raw.get("administration", "").strip()
        procs.append({
            "id": f"IDR-{len(procs) + 1:03d}", "title": raw["title"].strip(), "url": raw["url"],
            "purpose": "" if purpose == raw["title"].strip() else purpose,
            "administration": admin if ADMIN.match(admin) else "",
            "theme": "", "documents": f["documents"],
            "receiving_office": f["receiving_office"], "issuing_office": f["issuing_office"],
            "delay": " ".join(f["delay"]), "cost": " ".join(f["cost"]),
            "legal_refs": f["legal_refs"], "collected_at": collected_at,
        })
    OUT.write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in procs), encoding="utf-8")
    empty = {k: sum(1 for p in procs if not p[k]) for k in
             ("documents", "receiving_office", "issuing_office", "delay", "cost", "administration")}
    print(f"{len(procs)} procedures -> {OUT}\nempty fields: {empty}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "2026-12-06")
