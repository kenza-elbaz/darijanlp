"""Pre-compute document embeddings for dense retrieval (run once per corpus).

    GEMINI_API_KEY=... python scripts/build_index.py

Embeddings are stored next to the corpus and committed, so the deployed
service never re-embeds the corpus at start-up (saves free-tier quota and
start-up time) and every run uses the exact same index (reproducibility).
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import get_settings  # noqa: E402
from app.pipeline.corpus import load_corpus  # noqa: E402
from app.pipeline.llm import LLMClient  # noqa: E402


def main():
    s = get_settings()
    procs = load_corpus(s.corpus_path)
    if not procs:
        sys.exit(f"No corpus at {s.corpus_path}")
    vecs = LLMClient(s).embed([p.index_text() for p in procs], task="RETRIEVAL_DOCUMENT")
    s.embeddings_path.parent.mkdir(parents=True, exist_ok=True)
    np.save(s.embeddings_path, vecs)
    print(f"Saved {vecs.shape} embeddings to {s.embeddings_path}")


if __name__ == "__main__":
    main()
