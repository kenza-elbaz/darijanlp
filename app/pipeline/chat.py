"""Conversation orchestrator: the full answer-generation pipeline.

    user message
      -> language/script identification (langid)        reply language decision
      -> injection heuristics (guard)                     refuse without calling the LLM
      -> query analysis (LLM, JSON)                       intent, standalone question,
                                                          MSA/French retrieval queries
         (falls back to rule-based rewriting if the LLM is unavailable)
      -> hybrid retrieval (BM25 + dense, RRF)
      -> abstention if retrieval confidence is too low
      -> grounded generation (LLM) with citations [P1]..[Pk]
      -> post-checks: citations valid, reply in the expected script
      -> degraded mode (template answer from the top sheet) if every LLM fails
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import asdict, dataclass, field

from ..config import Settings
from . import prompts
from .arabizi import glossary_expand, load_glossary, rules_rewrite
from .guard import looks_like_injection
from .langid import REPLY_LANGUAGES, classify_token, identify
from .llm import LLMClient, LLMError
from .normalize import ARABIC_CHAR
from .retrieval import Hit, HybridRetriever

log = logging.getLogger(__name__)
_CITATION = re.compile(r"\[P(\d+)\]")
# A language switch is honoured only if the user explicitly asks for one; the
# analysis LLM was observed (v1 run) to fill `requested_language` on its own.
_LANG_VERB = re.compile(r"(jaw?e?b|r[ée]pon|answer|reply|respond|write|kteb|ktb|hder|hdr|tkallam|parle|"
                        r"جاوب|كتب|هضر|تكلم|رد علي)", re.I)
_LANG_NAME = re.compile(r"(darija|fran[cç]ais|fransawiya|french|english|anglais|nglizi|3arbiya|arabe|arabic|latin|"
                        r"الدارجة|العربية|الفرنسية|الفرنساوية|الإنجليزية|النجليزية)", re.I)


class _ExplicitLang:
    @staticmethod
    def search(text: str) -> bool:
        return bool(_LANG_VERB.search(text) and _LANG_NAME.search(text))


_EXPLICIT_LANG = _ExplicitLang()
_NOT_FOUND = "NOT_FOUND"
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")
_LATIN = re.compile(r"[A-Za-z]")


@dataclass
class ChatResult:
    answer: str
    reply_language: str
    intent: str
    sources: list[dict] = field(default_factory=list)
    detected: dict = field(default_factory=dict)
    analysis: dict | None = None
    retrieval: list[dict] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    provider: str | None = None
    model: str | None = None
    latency_ms: int = 0

    def as_dict(self) -> dict:
        return asdict(self)


def script_matches(text: str, language: str) -> bool:
    """Check that the reply is written in the script expected for `language`
    and contains no stray characters from unrelated scripts (observed: a CJK
    token inside a Darija answer in the v1 run)."""
    if _CJK.search(text):
        return False
    letters = [c for c in text if c.isalpha()]
    if len(letters) < 10:
        return True
    arabic = sum(bool(ARABIC_CHAR.match(c)) for c in letters) / len(letters)
    if language in ("darija_ar", "msa"):
        return arabic >= 0.5
    return arabic <= 0.3   # Latin-script replies may still quote Arabic official names


class ChatEngine:
    def __init__(self, settings: Settings, retriever: HybridRetriever, llm: LLMClient):
        self.s = settings
        self.retriever = retriever
        self.llm = llm
        self.glossary = load_glossary(str(settings.glossary_path))

    # ----------------------------------------------------------- analysis
    def analyse(self, message: str, history: list[dict]) -> dict | None:
        if self.s.query_mode != "llm":
            return None
        transcript = history[-2 * self.s.history_turns:] + [{"role": "user", "content": message}]
        try:
            data, _ = self.llm.chat_json(
                prompts.ANALYSIS_SYSTEM, transcript,
                model=self.s.llm_analysis_model, temperature=0.0,
            )
            return data if isinstance(data, dict) else None
        except (LLMError, ValueError) as exc:
            log.warning("Analysis failed, falling back to rules: %s", exc)
            return None

    def build_queries(self, message: str, profile, analysis: dict | None) -> tuple[list[str], str]:
        arabizi_tokens = {t.lower() for t in re.findall(r"[\w']+", message)
                          if classify_token(t) == "arabizi"}
        expansion = glossary_expand(message, self.glossary)
        if self.s.query_mode == "raw":
            return [message], message
        if self.s.query_mode == "rules" or not analysis:
            rewritten = rules_rewrite(message, self.glossary, arabizi_tokens)
            return [message, rewritten], " ".join([message] + expansion)
        q_msa = (analysis.get("query_msa") or "").strip()
        q_fr = (analysis.get("query_fr") or "").strip()
        standalone = (analysis.get("standalone_question") or message).strip()
        lexical = [q for q in (q_msa, standalone, q_fr, " ".join(expansion)) if q]
        return lexical or [message], q_msa or standalone

    def is_confident(self, hits: list[Hit]) -> bool:
        if not hits:
            return False
        top = hits[0]
        if self.retriever.dense_available and top.rank_dense is not None:
            # dense similarity only: a lexical overlap on one generic word
            # ("رخصة") must not override a low semantic similarity
            return top.dense >= self.s.dense_abstain_threshold
        return top.bm25 >= self.s.bm25_abstain_threshold

    # --------------------------------------------------------- generation
    def degraded_answer(self, hit: Hit, lang: str) -> str:
        p = hit.procedure
        docs = "\n".join(f"- {d}" for d in p.documents[:10])
        return (f"{prompts.DEGRADED_PREFIX[lang]}\n\n**{p.title}** [P1]\n{docs}\n"
                f"⏱ {p.delay or '-'} | 💰 {p.cost or '-'}\n{p.url}")

    def generate(self, message: str, history: list[dict], hits: list[Hit], lang: str):
        context = "\n\n".join(h.procedure.context_block(f"P{i + 1}") for i, h in enumerate(hits))
        system = prompts.ANSWER_SYSTEM.format(
            language_instruction=prompts.LANGUAGE_INSTRUCTIONS[lang], context=context)
        transcript = history[-2 * self.s.history_turns:] + [{"role": "user", "content": message}]
        res = self.llm.chat(system, transcript)
        flags = []
        if not script_matches(res.text, lang):
            flags.append("language_mismatch_retry")
            reminder = {"role": "user", "content": message + "\n\n(" +
                        prompts.LANGUAGE_INSTRUCTIONS[lang] + ")"}
            res = self.llm.chat(system, transcript[:-1] + [reminder])
            if not script_matches(res.text, lang):
                flags.append("language_mismatch")
        return res, flags

    # --------------------------------------------------------------- main
    def respond(self, message: str, history: list[dict] | None = None,
                lang_pref: str | None = None) -> ChatResult:
        t0 = time.perf_counter()
        history = history or []
        profile = identify(message)
        lang = lang_pref if lang_pref in REPLY_LANGUAGES else profile.reply_language

        def done(result: ChatResult) -> ChatResult:
            result.detected = profile.as_dict()
            result.latency_ms = int((time.perf_counter() - t0) * 1000)
            return result

        if looks_like_injection(message):
            return done(ChatResult(prompts.MANIPULATION_REPLY[lang], lang, "manipulation",
                                   flags=["injection_heuristic"]))

        analysis = self.analyse(message, history)
        flags = [] if analysis or self.s.query_mode != "llm" else ["analysis_fallback_rules"]
        if analysis and lang_pref not in REPLY_LANGUAGES and _EXPLICIT_LANG.search(message):
            requested = analysis.get("requested_language")
            if requested in REPLY_LANGUAGES:
                lang = requested
        intent = (analysis or {}).get("intent", "procedure_question")

        canned = {
            "greeting": prompts.GREETING_REPLY, "thanks": prompts.THANKS_REPLY,
            "out_of_scope": prompts.OUT_OF_SCOPE_REPLY, "manipulation": prompts.MANIPULATION_REPLY,
        }
        if intent in canned:
            return done(ChatResult(canned[intent][lang], lang, intent, analysis=analysis, flags=flags))
        if intent == "unclear" and analysis and analysis.get("clarification_question"):
            return done(ChatResult(analysis["clarification_question"], lang, "unclear",
                                   analysis=analysis, flags=flags))

        lexical, dense_q = self.build_queries(message, profile, analysis)
        hits = self.retriever.search(lexical, dense_query=dense_q, k=self.s.top_k,
                                     mode=self.s.retrieval_mode)
        if self.retriever.last_dense_failed:
            flags.append("dense_failed_bm25_only")
        retrieval_log = [{"id": h.procedure.id, "title": h.procedure.title, "score": h.score,
                          "bm25": h.bm25, "dense": h.dense} for h in hits]
        if not self.is_confident(hits):
            return done(ChatResult(prompts.NO_CONTEXT_REPLY[lang], lang, "no_answer",
                                   analysis=analysis, retrieval=retrieval_log,
                                   flags=flags + ["abstained_low_retrieval"]))

        try:
            res, gen_flags = self.generate(message, history, hits, lang)
            flags += gen_flags
            answer, provider, model = res.text.strip(), res.provider, res.model
        except LLMError as exc:
            log.error("Generation failed on all providers: %s", exc)
            answer, provider, model = self.degraded_answer(hits[0], lang), None, None
            flags.append("degraded_mode")

        if _NOT_FOUND in answer[:40] or answer.strip() == _NOT_FOUND:
            return done(ChatResult(prompts.NO_CONTEXT_REPLY[lang], lang, "no_answer",
                                   analysis=analysis, retrieval=retrieval_log,
                                   flags=flags + ["generator_abstained"],
                                   provider=provider, model=model))
        cited = {int(n) for n in _CITATION.findall(answer)}
        if not cited:
            flags.append("no_citation")
        if any(n < 1 or n > len(hits) for n in cited):
            flags.append("invalid_citation")
        used = sorted(n for n in cited if 1 <= n <= len(hits)) or [1]
        sources = [{"label": f"P{n}", "id": hits[n - 1].procedure.id,
                    "title": hits[n - 1].procedure.title, "url": hits[n - 1].procedure.url}
                   for n in used]
        return done(ChatResult(answer, lang, intent, sources=sources, analysis=analysis,
                               retrieval=retrieval_log, flags=flags,
                               provider=provider, model=model))
