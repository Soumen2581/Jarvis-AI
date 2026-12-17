"""Deterministic-first complexity classifier for 3-tier JARVIS model routing.

Evaluates task complexity without calling an LLM first so simple greetings and
wake-word follow-ups stay fast on Tier 1 (fast) while multi-step reasoning,
coding, and multi-tool requests route to Tier 3 (reasoning).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.schemas.jarvis_platform import RoutingTier

# Maps logical JARVIS tiers to DevOS ModelRegistry performance_tier names.
TIER_TO_REGISTRY_TIER: dict[RoutingTier, str] = {
    RoutingTier.FAST: "economy",
    RoutingTier.STANDARD: "standard",
    RoutingTier.REASONING: "strong",
}

_GREETING_RE = re.compile(
    r"^(hi|hello|hey|yo|sup|good\s+(morning|afternoon|evening)|thanks|thank\s+you|ok|okay|yes|no|stop|cancel|never\s*mind|jarvis)[!.?,\s]*$",
    re.IGNORECASE,
)

_SIMPLE_QUERY_RE = re.compile(
    r"^(what\s+time|what('s|\s+is)\s+the\s+(time|date|status|weather)|ping|status|health|check\s+status|who\s+are\s+you)[?!.\s]*$",
    re.IGNORECASE,
)

_REASONING_KEYWORDS = (
    "architect",
    "architecture",
    "refactor",
    "debug",
    "implement",
    "migrate",
    "migration",
    "step by step",
    "step-by-step",
    "trade-off",
    "tradeoff",
    "root cause",
    "optimize",
    "benchmark",
    "security audit",
    "threat model",
    "design a ",
    "plan a ",
    "plan the ",
    "multi-step",
    "end-to-end",
    "full stack",
    "compare and contrast",
    "prove that",
    "write tests",
    "unit test",
    "integration test",
    "pull request",
    "code review",
    "sql query",
    "algorithm",
)

_CODE_SIGNAL_RE = re.compile(
    r"```|\b(def |class |async def |function |const |import |SELECT |INSERT |UPDATE |traceback|exception|stack\s*trace|pytest|npm run|docker compose)\b",
    re.IGNORECASE,
)

_STANDARD_KEYWORDS = (
    "summarize",
    "summary",
    "explain",
    "draft",
    "rewrite",
    "translate",
    "outline",
    "email",
    "research",
    "find out",
    "what does",
    "how do i",
    "how does",
    "list the",
)

_REASONING_TASKS = frozenset({"plan", "code", "architecture", "review"})
_FAST_TASKS = frozenset({"intent", "extract"})


@dataclass(frozen=True)
class ComplexityDecision:
    tier: RoutingTier
    registry_tier: str
    score: float  # 0.0 (trivial) .. 1.0 (heavy reasoning)
    rationale: str
    ambiguous: bool = False
    estimated_context_chars: int = 0


def classify_complexity(
    prompt: str,
    *,
    context_chars: int = 0,
    message_count: int = 1,
    requires_tools: bool = False,
    tool_count: int = 0,
    is_voice: bool = False,
    task_class: str | None = None,
    preferred_tier: RoutingTier | None = None,
) -> ComplexityDecision:
    """Classify a request into fast / standard / reasoning using cheap rules."""
    text = (prompt or "").strip()
    lower = text.lower()
    total_chars = len(text) + max(0, context_chars)

    if preferred_tier is not None:
        return ComplexityDecision(
            tier=preferred_tier,
            registry_tier=TIER_TO_REGISTRY_TIER[preferred_tier],
            score={"fast": 0.15, "standard": 0.5, "reasoning": 0.9}[preferred_tier.value],
            rationale=f"Explicit preferred tier: {preferred_tier.value}",
            ambiguous=False,
            estimated_context_chars=total_chars,
        )

    tc = (task_class or "").strip().lower()
    if tc in _REASONING_TASKS:
        return ComplexityDecision(
            tier=RoutingTier.REASONING,
            registry_tier=TIER_TO_REGISTRY_TIER[RoutingTier.REASONING],
            score=0.85,
            rationale=f"Task class '{tc}' requires reasoning tier",
            estimated_context_chars=total_chars,
        )
    if tc in _FAST_TASKS and not requires_tools and total_chars < 4000:
        return ComplexityDecision(
            tier=RoutingTier.FAST,
            registry_tier=TIER_TO_REGISTRY_TIER[RoutingTier.FAST],
            score=0.15,
            rationale=f"Task class '{tc}' maps to fast tier",
            estimated_context_chars=total_chars,
        )

    if not text or _GREETING_RE.match(text) or _SIMPLE_QUERY_RE.match(text):
        return ComplexityDecision(
            tier=RoutingTier.FAST,
            registry_tier=TIER_TO_REGISTRY_TIER[RoutingTier.FAST],
            score=0.1,
            rationale="Greeting or trivial status query",
            estimated_context_chars=total_chars,
        )

    score = 0.25
    reasons: list[str] = []

    has_code = bool(_CODE_SIGNAL_RE.search(text))
    has_tools = requires_tools or tool_count > 0

    if is_voice and len(text) <= 80 and not has_tools and not has_code:
        score -= 0.1
        reasons.append("short voice utterance")

    if len(text) <= 50 and message_count <= 2 and not has_tools and not has_code:
        score -= 0.1
        reasons.append("very short prompt")
    elif len(text) >= 600:
        score += 0.25
        reasons.append("long prompt")
    elif len(text) >= 220:
        score += 0.12
        reasons.append("moderate prompt")

    if total_chars >= 12_000:
        score += 0.3
        reasons.append(f"large context ({total_chars} chars)")
    elif total_chars >= 4_000:
        score += 0.12
        reasons.append(f"medium context ({total_chars} chars)")

    if tool_count >= 2:
        score += 0.42
        reasons.append(f"multiple tools requested ({tool_count})")
    elif has_tools:
        score += 0.2
        reasons.append("tool access required")

    if has_code:
        score += 0.45
        reasons.append("code/technical syntax detected")

    matched_reasoning = [kw for kw in _REASONING_KEYWORDS if kw in lower]
    if matched_reasoning:
        score += min(0.45, 0.25 + 0.1 * (len(matched_reasoning) - 1))
        reasons.append(f"reasoning signals: {', '.join(matched_reasoning[:3])}")

    matched_standard = [kw for kw in _STANDARD_KEYWORDS if kw in lower]
    if matched_standard and not matched_reasoning:
        score = max(score, 0.42)
        reasons.append(f"standard signals: {', '.join(matched_standard[:2])}")

    if text.count("?") >= 2 or len(text.splitlines()) >= 6:
        score += 0.18
        reasons.append("multi-part prompt")

    score = max(0.0, min(1.0, round(score, 3)))

    if score >= 0.65:
        tier = RoutingTier.REASONING
    elif score >= 0.32:
        tier = RoutingTier.STANDARD
    else:
        tier = RoutingTier.FAST

    ambiguous = (0.28 <= score <= 0.36) or (0.60 <= score <= 0.68)
    rationale = "; ".join(reasons) if reasons else "default deterministic score"
    return ComplexityDecision(
        tier=tier,
        registry_tier=TIER_TO_REGISTRY_TIER[tier],
        score=score,
        rationale=rationale,
        ambiguous=ambiguous,
        estimated_context_chars=total_chars,
    )
