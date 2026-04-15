"""LLM-based intent router — classifies a prompt into a route with a confidence score."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from backend.app.services.llm import llm_service
from backend.app.services.rest_service import _load_endpoints

VALID_ROUTES = {"chat", "sql", "rest", "ingest"}

_TOOL = {
    "type": "function",
    "function": {
        "name": "classify_intent",
        "description": "Classify the user message into the correct DocuChat route.",
        "parameters": {
            "type": "object",
            "properties": {
                "route": {
                    "type": "string",
                    "enum": ["chat", "sql", "rest", "ingest"],
                    "description": "Primary destination route",
                },
                "confidence": {
                    "type": "number",
                    "description": "Confidence score between 0.0 and 1.0",
                },
                "reason": {
                    "type": "string",
                    "description": "One-sentence explanation",
                },
                "augment": {
                    "type": "string",
                    "enum": ["rest"],
                    "description": "Optional secondary source to enrich the primary answer. Only set when genuinely useful.",
                },
            },
            "required": ["route", "confidence", "reason"],
        },
    },
}


def _endpoint_summary() -> str:
    """Return a bullet list of available REST endpoint descriptions from the current registry."""
    endpoints = _load_endpoints()
    if not endpoints:
        return "  (no endpoints configured)"
    return "\n".join(f"  - {name}: {meta.get('description', 'no description')}"
                     for name, meta in endpoints.items())


def _build_system_prompt() -> str:
    return f"""\
You are a routing assistant for DocuChat. Classify the user's message into exactly one primary route,
and optionally suggest a secondary augment source when combining two sources would give a better answer.

Primary routes:
- chat: Answer from indexed documents (RAG). Use for informational questions, explanations,
  "what is X", "tell me about Y", or anything not clearly covered by sql/rest/ingest.
- sql: Query the SQL database. Use when the user wants to list, count, aggregate, or filter data —
  e.g. "show all users", "how many orders", "average price", "list products".
- rest: Explicitly call one of the registered API endpoints. ONLY route here when the user is
  clearly asking to fetch, get, retrieve, or call an API — not just asking what something is.
  Available endpoints:
{_endpoint_summary()}
  Key distinction: "get pikachu" or "fetch the weather in London" → rest.
  "what is pikachu?" or "tell me about jazz music" → chat.
- ingest: Index new content — user provides a URL or says "ingest / add to my docs".

Augment (optional, default null):
  Set augment="rest" when chat is the primary route AND a live API call would meaningfully enrich the answer
  with real-time or detailed factual data not likely in the indexed documents.

  When to set augment="rest":
  - User asks about a movie or TV show (title, plot, cast, rating) → OMDb can provide real data
  - User asks about a music artist, song, or album → MusicBrainz can provide real data
  - User asks about a Pokémon (stats, abilities, type) → PokeAPI can provide real data
  - User asks about weather or air quality for a city → Open-Meteo can provide real data
  - In general: if the topic matches one of the available endpoints above, set augment="rest"

  Do NOT set augment="rest" for:
  - Database/SQL questions (route to sql instead)
  - Generic questions about topics not covered by any endpoint
  - Ingestion requests

  Examples:
  - "tell me about the movie inception" → route=chat, augment=rest
  - "what are pikachu's abilities?" → route=chat, augment=rest
  - "who sings Yukon?" → route=chat, augment=rest
  - "what's the weather like in Toronto?" → route=rest (explicit fetch, no augment)
  - "get pikachu data" → route=rest (explicit fetch, no augment)
  - "tell me about jazz music in general" → route=chat, augment=null (no matching endpoint)

Return JSON with: route, confidence (0.0–1.0), reason, augment (null or "rest").\
"""


def _build_fallback_prompt() -> str:
    return f"""\
Classify this message into one of: chat, sql, rest, ingest.
Reply with ONLY valid JSON: {{"route": "<route>", "confidence": <0.0-1.0>, "reason": "<one sentence>"}}

Routes:
- chat: informational questions, explanations, "what is X", "tell me about Y"
- sql: listing/counting/filtering database records (users, orders, products, aggregates)
- rest: explicitly fetching/calling an API resource — available endpoints:
{_endpoint_summary()}
  Only use rest for explicit fetch/get requests, not for informational questions.
- ingest: adding a URL to the knowledge base

Message: """


@dataclass
class RouteResult:
    route: str
    confidence: float
    reason: str
    augment: str | None = None   # optional secondary source, e.g. "rest" to enrich a chat answer


class RouterService:
    CONFIDENCE_THRESHOLD = 0.80

    def classify(self, prompt: str) -> RouteResult:
        system_prompt = _build_system_prompt()
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]

        # Try function calling first (Groq and Ollama models that support it)
        result = llm_service.chat_with_tools(messages, [_TOOL])
        if result and isinstance(result, dict) and result.get("route") in VALID_ROUTES:
            return RouteResult(
                route=result["route"],
                confidence=float(result.get("confidence", 0.5)),
                reason=result.get("reason", ""),
                augment=result.get("augment") or None,
            )

        # Fallback: ask for JSON response without tools
        fallback_messages = [
            {"role": "user", "content": _build_fallback_prompt() + prompt},
        ]
        try:
            raw = llm_service.chat(fallback_messages).strip()
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE).strip()
            data = json.loads(raw)
            if data.get("route") in VALID_ROUTES:
                return RouteResult(
                    route=data["route"],
                    confidence=float(data.get("confidence", 0.5)),
                    reason=data.get("reason", ""),
                    augment=data.get("augment") or None,
                )
        except Exception:
            pass

        return RouteResult(route="chat", confidence=0.4, reason="Could not classify intent, defaulting to chat.")


router_service = RouterService()
