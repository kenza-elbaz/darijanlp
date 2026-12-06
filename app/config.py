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
    # Main generation model and model used for query analysis.
    # Chosen from MEASURED free-tier quotas (06/12/2026, AI Studio):
    #   gemini-3.8-flash      5 RPM / 20 RPD   -> unusable for an app or an evaluation
    #   gemini-3.5-flash-lite 15 RPM / 500 RPD -> main model
    llm_main_model: str = "gemini-3.5-flash-lite"
    llm_analysis_model: str = "gemini-3.5-flash-lite"
    # Fallback chain (comma-separated), tried in order when the primary fails or
    # is rate-limited. Groq free tier is limited to ~8k tokens/min for the
    # 120B model, so a smaller Groq model with a higher limit comes last.
    llm_fallback_models: str = "openai/gpt-oss-120b,llama-3.1-8b-instant"
    llm_max_wait_s: float = 8.0       # max wait honoured on a 429/503 retry hint
    embedding_retries: int = 0        # 0 in production (latency); >0 in evaluation
    embedding_model: str = "gemini-embedding-001"
    embedding_dim: int = 768
    llm_timeout_s: float = 20.0
    llm_temperature: float = 0.2

    # --- Retrieval ---
    corpus_path: Path = ROOT / "data" / "corpus" / "procedures.jsonl"
    glossary_path: Path = ROOT / "data" / "glossary.json"
    embeddings_path: Path = ROOT / "data" / "index" / "embeddings.npy"
    top_k: int = 4
    rrf_k: int = 60
    # Retrieval mode: "bm25", "dense" or "hybrid". Default "dense": best Hit@1 in
    # the ablation (docs/CHANGELOG.md v0.4); BM25 remains the automatic fallback.
    retrieval_mode: str = "dense"
    # Query processing: "raw", "rules" or "llm" (used for ablations).
    query_mode: str = "llm"
    # Minimum BM25 score of the best hit before we consider abstaining
    # (only used when dense retrieval is unavailable).
    bm25_abstain_threshold: float = 1.0
    # Coarse pre-filter before the generator's own NOT_FOUND check. Errors are
    # asymmetric (a false abstention is unrecoverable, a false pass is caught by
    # the generator), so the threshold favours recall: lowest DEV score in "llm"
    # query mode (0.71) minus a 0.03 margin. See docs/CHANGELOG.md v0.6.
    dense_abstain_threshold: float = 0.68

    # --- Conversation & platform ---
    history_turns: int = 6
    max_message_chars: int = 1000
    rate_limit_per_minute: int = 12
    # Local default. In production set DATABASE_URL (Neon Postgres).
    database_url: str = f"sqlite:///{ROOT / 'darijanlp.db'}"
    admin_token: str = ""
    issues_url: str = "https://github.com/"


@lru_cache
def get_settings() -> Settings:
    return Settings()
