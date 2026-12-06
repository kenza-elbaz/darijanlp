"""Central configuration. Every value can be overridden by an environment variable
(e.g. GEMINI_API_KEY, LLM_MAIN_MODEL). Nothing secret is ever hard-coded."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- LLM providers (free tiers) ---
    gemini_api_key: str = ""
    groq_api_key: str = ""
    # Main generation model and lighter model used for query analysis.
    llm_main_model: str = "gemini-3.8-flash"
    llm_analysis_model: str = "gemini-3.5-flash-lite"
    # Fallback provider used when Gemini fails or is rate-limited.
    llm_fallback_model: str = "openai/gpt-oss-120b"
    embedding_model: str = "gemini-embedding-001"
    embedding_dim: int = 768
    llm_timeout_s: float = 30.0
    llm_temperature: float = 0.2

    # --- Retrieval ---
    corpus_path: Path = ROOT / "data" / "corpus" / "procedures.jsonl"
    glossary_path: Path = ROOT / "data" / "glossary.json"
    embeddings_path: Path = ROOT / "data" / "index" / "embeddings.npy"
    top_k: int = 4
    rrf_k: int = 60
    # Retrieval mode: "bm25", "dense" or "hybrid" (used for ablations).
    retrieval_mode: str = "hybrid"
    # Query processing: "raw", "rules" or "llm" (used for ablations).
    query_mode: str = "llm"
    # Minimum BM25 score of the best hit before we consider abstaining
    # (only used when dense retrieval is unavailable).
    bm25_abstain_threshold: float = 1.0
    dense_abstain_threshold: float = 0.55

    # --- Conversation & platform ---
    history_turns: int = 6
    max_message_chars: int = 1000
    rate_limit_per_minute: int = 12
    database_url: str = f"sqlite:///{ROOT / 'darijanlp.db'}"
    admin_token: str = ""
    issues_url: str = "https://github.com/"


@lru_cache
def get_settings() -> Settings:
    return Settings()
