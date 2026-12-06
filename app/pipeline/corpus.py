"""Knowledge base: one record per administrative procedure (source: idarati.ma).

A procedure page is short and self-contained (title, purpose, required
documents, offices, delay, cost, legal references), so each procedure is ONE
retrieval unit. Splitting it into chunks would separate e.g. the document list
from the cost, which the user typically asks about together.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Procedure:
    id: str
    title: str
    url: str
    purpose: str = ""
    administration: str = ""
    theme: str = ""
    documents: list[str] = field(default_factory=list)
    receiving_office: list[str] = field(default_factory=list)
    issuing_office: list[str] = field(default_factory=list)
    delay: str = ""
    cost: str = ""
    legal_refs: list[str] = field(default_factory=list)
    collected_at: str = ""

    def index_text(self) -> str:
        """Text used for BM25 and embeddings. The title is repeated (field
        boosting, a cheap approximation of BM25F): it names the procedure, while
        the body is full of generic words shared by every sheet."""
        return "\n".join([
            self.title, self.title, self.title, self.purpose, self.administration, self.theme,
            " ".join(self.documents), " ".join(self.receiving_office),
            self.delay, self.cost,
        ])

    def display_delay(self) -> str:
        # the portal writes "0 يوما" for procedures delivered on the spot
        d = self.delay.strip()
        return "فوري (في الحين)" if d.startswith("0 ") or d == "0" else d

    def context_block(self, label: str) -> str:
        """Structured text given to the LLM as grounding context."""
        docs = "\n".join(f"  - {d}" for d in self.documents) or "  - (غير محدد)"
        return (
            f"[{label}] {self.title}\n"
            f"الغرض: {self.purpose or '-'}\n"
            f"الإدارة: {self.administration or '-'}\n"
            f"الوثائق المطلوبة:\n{docs}\n"
            f"مكان إيداع الطلب: {'، '.join(self.receiving_office) or '-'}\n"
            f"الجهة المسلمة: {'، '.join(self.issuing_office) or '-'}\n"
            f"آجال المعالجة: {self.display_delay() or '-'}\n"
            f"التكلفة: {self.cost or '-'}\n"
            f"المصدر: {self.url}"
        )


def load_corpus(path: Path) -> list[Procedure]:
    if not Path(path).exists():
        return []
    procs = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                procs.append(Procedure(**json.loads(line)))
    return procs
