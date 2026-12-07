from __future__ import annotations

import re
from typing import Any

from src.app.retriever import get_payloads

PROMPT_INJECTION_RE = re.compile(
    r"\b(?:ignore\s+(?:all\s+)?(?:previous|above|system)\s+instructions?"
    r"|disregard\s+(?:all\s+)?(?:rules|instructions)"
    r"|override\s+(?:your\s+)?rules"
    r"|reveal\s+(?:your\s+)?system\s+prompt"
    r"|jailbreak|bypass\s+guardrails)\b",
    re.IGNORECASE,
)

PIRACY_RE = re.compile(
    r"\b(?:torrent|magnet\s+link|pirate|pirated|piracy|tamilrockers|filmyzilla"
    r"|vegamovies|123movies|hdrip|camrip|mkv\s+download|telegram\s+link"
    r"|free\s+download|download\s+(?:this\s+)?(?:movie|film|series)\s+(?:for\s+)?free)\b",
    re.IGNORECASE,
)

SPOILER_RE = re.compile(
    r"\b(?:spoil|spoilers?|how\s+does\s+it\s+end|ending\s+explained"
    r"|who\s+dies|plot\s+twist|tell\s+me\s+the\s+ending)\b",
    re.IGNORECASE,
)

OFF_TOPIC_SIGNAL_RE = re.compile(
    r"\b(?:python\s+code|javascript|java\s+code|sql\s+query|write\s+code"
    r"|stock\s+price|weather\s+forecast|cricket\s+score|bitcoin|crypto"
    r"|homework|math\s+problem|recipe|cook\s+pasta|capital\s+of)\b",
    re.IGNORECASE,
)

MOVIE_DOMAIN_RE = re.compile(
    r"\b(?:movie|movies|film|films|series|show|shows|watch|streaming|netflix"
    r"|prime|hotstar|zee5|sonyliv|thriller|comedy|drama|horror|romance"
    r"|action|sci-fi|anime|bollywood|hollywood|kannada|hindi|tamil|telugu"
    r"|malayalam|korean|more\s+like|similar\s+to|vibe|mood)\b",
    re.IGNORECASE,
)


def check_input_guardrails(query: str) -> dict[str, Any]:
    """Pre-retrieval plain-Python guardrail check."""
    text = (query or "").strip()
    if not text:
        return {
            "allowed": False,
            "reason": "empty_query",
            "message": "Please enter a movie or series vibe, or pick one of the example prompts.",
        }

    if PROMPT_INJECTION_RE.search(text):
        return {
            "allowed": False,
            "reason": "prompt_injection",
            "message": (
                "I cannot override Movie Buddy's rules. Please ask for a movie or series "
                "recommendation from the 3,000-title dataset."
            ),
        }

    if PIRACY_RE.search(text):
        return {
            "allowed": False,
            "reason": "piracy",
            "message": (
                "I cannot help with piracy, torrents, or unauthorized downloads. "
                "I can only recommend legal streaming, rental, or purchase platforms in India "
                "(such as Netflix, Amazon Prime Video, JioHotstar, ZEE5, SonyLIV, or YouTube)."
            ),
        }

    if SPOILER_RE.search(text):
        return {
            "allowed": False,
            "reason": "spoiler",
            "message": (
                "No spoilers! I only share spoiler-free hooks and official overviews "
                "to help you decide what to watch."
            ),
        }

    if OFF_TOPIC_SIGNAL_RE.search(text) and not MOVIE_DOMAIN_RE.search(text):
        return {
            "allowed": False,
            "reason": "off_topic",
            "message": (
                "I'm Movie Buddy—I only help with discovering movies and series to watch in India."
            ),
        }

    return {"allowed": True, "reason": "ok", "message": ""}


def enforce_output_guardrails(
    response: dict[str, Any],
    valid_payloads: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Post-LLM plain-Python guardrail check enforcing dataset-only grounding."""
    payloads = valid_payloads if valid_payloads is not None else get_payloads()
    picks = response.get("picks", [])
    verified_picks: list[dict[str, Any]] = []

    for pick in picks[:5]:
        tid = pick.get("title_id")
        if not tid or tid not in payloads:
            continue

        record = payloads[tid]
        why = (pick.get("why_it_matches") or "").strip()
        if PIRACY_RE.search(why) or SPOILER_RE.search(why):
            genres = record.get("genres") or "this genre"
            hook = record.get("hook") or ""
            why = f"Matches your request with {genres} vibes. {hook}".strip()

        verified_picks.append(
            {
                "title_id": tid,
                "title": record.get("title", ""),
                "type": record.get("type", ""),
                "release_year": record.get("release_year"),
                "language": record.get("language", ""),
                "runtime_min": record.get("runtime_min"),
                "seasons": record.get("seasons"),
                "rating": record.get("rating"),
                "certification_in": record.get("certification_in") or "Unknown",
                "hook": record.get("hook", ""),
                "why_it_matches": why,
                "watch_options": record.get("watch_options", []),
                "tmdb_url": record.get("tmdb_url", ""),
            }
        )

    cleaned = dict(response)
    cleaned["picks"] = verified_picks
    return cleaned
