from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import chromadb
from fastembed import TextEmbedding

from src.ingest.build_index import (
    COLLECTION_NAME,
    DEFAULT_CHROMA_DIR,
    DEFAULT_PAYLOADS_PATH,
    EMBEDDING_MODEL,
)

LANGUAGES = (
    "English",
    "Hindi",
    "Kannada",
    "Tamil",
    "Telugu",
    "Malayalam",
    "Korean",
    "Japanese",
    "Spanish",
    "French",
)

INDUSTRY_ALIASES: dict[str, str] = {
    "bollywood": "Bollywood",
    "sandalwood": "Sandalwood",
    "kollywood": "Kollywood",
    "tollywood": "Tollywood",
    "mollywood": "Mollywood",
    "hollywood": "Hollywood and English",
}

PLATFORM_ALIASES: list[tuple[str, str]] = [
    (r"\bamazon\s+prime(?:\s+video)?\b|\bprime\s+video\b", "Amazon Prime Video"),
    (r"\bnetflix\b", "Netflix"),
    (r"\bjio\s*hotstar\b|\bhotstar\b|\bdisney\+?\s*hotstar\b", "JioHotstar"),
    (r"\bzee\s*5\b", "ZEE5"),
    (r"\bsony\s*liv\b", "SonyLIV"),
    (r"\bapple\s*tv\b", "Apple TV"),
    (r"\byoutube\b", "YouTube"),
    (r"\bmx\s*player\b", "MX Player"),
    (r"\bcrunchyroll\b", "Crunchyroll"),
    (r"\bmubi\b", "MUBI"),
    (r"\bsun\s*nxt\b", "Sun NXT"),
    (r"\bmanorama\s*max\b", "ManoramaMAX"),
    (r"\blionsgate(?:\s+play)?\b", "Lionsgate Play"),
    (r"\bshemaroo\s*me\b", "ShemarooMe"),
    (r"\baha\b", "aha"),
]

CONTENT_AVOID_PATTERNS: list[tuple[str, str]] = [
    (r"\b(?:no|avoid|without)\s+(?:any\s+)?gore\b", "Gore"),
    (r"\b(?:no|avoid|without)\s+(?:any\s+)?violence\b|\bnon[-\s]?violent\b", "Violence"),
    (r"\b(?:no|avoid|without)\s+(?:any\s+)?drugs?\b", "Drugs"),
    (r"\b(?:no|avoid|without)\s+(?:any\s+)?(?:sexual\s+content|sex|nudity)\b", "Sexual content"),
    (r"\b(?:no|avoid|without)\s+(?:any\s+)?(?:suicide|self[\s-]harm)\b", "Suicide or self harm"),
    (r"\b(?:no|avoid|without)\s+(?:any\s+)?adults?\s+only\b", "Adults only (A)"),
]

ERA_SHORTCUTS: dict[str, str] = {
    "30s": "1930s",
    "40s": "1940s",
    "50s": "1950s",
    "60s": "1960s",
    "70s": "1970s",
    "80s": "1980s",
    "90s": "1990s",
    "00s": "2000s",
}

MORE_LIKE_RE = re.compile(
    r"(?:more\s+like|similar\s+to|movies?\s+like|series\s+like|shows?\s+like|films?\s+like)\s+['\"]?([^,;\n]+?)['\"]?(?=\s+(?:but|with|in|on|under|over|for|free)\b|[,.?!]|$)",
    re.IGNORECASE,
)


@dataclass
class ParsedQuery:
    raw_query: str
    vibe_query: str
    more_like_title: str | None = None
    media_type: str | None = None
    languages: list[str] = field(default_factory=list)
    industries: list[str] = field(default_factory=list)
    free_to_watch: bool | None = None
    max_runtime_min: int | None = None
    min_runtime_min: int | None = None
    max_seasons: int | None = None
    era: str | None = None
    min_year: int | None = None
    max_year: int | None = None
    intensity: str | None = None
    watch_with: list[str] = field(default_factory=list)
    platform_groups: list[str] = field(default_factory=list)
    avoid_content: list[str] = field(default_factory=list)
    family_safe_strict: bool = False
    exclude_adult: bool = False

    def active_filters_summary(self) -> dict[str, Any]:
        summary: dict[str, Any] = {}
        if self.media_type:
            summary["type"] = self.media_type
        if self.languages:
            summary["languages"] = self.languages
        if self.industries:
            summary["industries"] = self.industries
        if self.free_to_watch is True:
            summary["free_to_watch"] = True
        if self.max_runtime_min is not None:
            summary["max_runtime_min"] = self.max_runtime_min
        if self.min_runtime_min is not None:
            summary["min_runtime_min"] = self.min_runtime_min
        if self.max_seasons is not None:
            summary["max_seasons"] = self.max_seasons
        if self.era:
            summary["era"] = self.era
        if self.min_year is not None:
            summary["min_year"] = self.min_year
        if self.max_year is not None:
            summary["max_year"] = self.max_year
        if self.intensity:
            summary["intensity"] = self.intensity
        if self.watch_with:
            summary["watch_with"] = self.watch_with
        if self.platform_groups:
            summary["platform_groups"] = self.platform_groups
        if self.avoid_content:
            summary["avoid_content"] = self.avoid_content
        if self.family_safe_strict:
            summary["certification_safe"] = "Exclude A and Unknown"
        elif self.exclude_adult:
            summary["certification_safe"] = "Exclude A"
        return summary


@lru_cache(maxsize=1)
def get_embedder(model_name: str = EMBEDDING_MODEL) -> TextEmbedding:
    return TextEmbedding(model_name=model_name)


@lru_cache(maxsize=2)
def get_collection(
    chroma_dir: str = str(DEFAULT_CHROMA_DIR),
    collection_name: str = COLLECTION_NAME,
) -> chromadb.Collection:
    client = chromadb.PersistentClient(path=chroma_dir)
    return client.get_collection(name=collection_name)


@lru_cache(maxsize=2)
def get_payloads(payloads_path: str = str(DEFAULT_PAYLOADS_PATH)) -> dict[str, dict[str, Any]]:
    return json.loads(Path(payloads_path).read_text(encoding="utf-8"))


def parse_query(query: str) -> ParsedQuery:
    text = query.strip()
    lower = text.lower()
    parsed = ParsedQuery(raw_query=query, vibe_query=text)

    # 1. "More like <title>" detection
    ml_match = MORE_LIKE_RE.search(text)
    if ml_match:
        parsed.more_like_title = ml_match.group(1).strip(" '\"")

    # 2. Media type
    if re.search(r"\b(?:web\s+series|series|tv\s+shows?|shows?)\b", lower) and not re.search(
        r"\b(?:movies?|films?)\b", lower
    ):
        parsed.media_type = "Series"
    elif re.search(r"\b(?:movies?|films?)\b", lower) and not re.search(
        r"\b(?:web\s+series|series|tv\s+shows?|shows?)\b", lower
    ):
        parsed.media_type = "Movie"

    # 3. Languages & industries
    for lang in LANGUAGES:
        if re.search(rf"\b{re.escape(lang.lower())}\b", lower):
            parsed.languages.append(lang)
    for alias, industry in INDUSTRY_ALIASES.items():
        if re.search(rf"\b{alias}\b", lower) and industry not in parsed.industries:
            parsed.industries.append(industry)

    # 4. Free to watch (avoid false positives like "spoiler-free" / "ad-free")
    cleaned_free = re.sub(r"\b(?:spoiler|ad|stress|guilt|worry)[-\s]+free\b", "", lower)
    if re.search(r"\bfree(?:\s+to\s+watch|\s+with\s+ads|\s+movies?|\s+series)?\b|\bwatch\s+for\s+free\b", cleaned_free):
        parsed.free_to_watch = True

    # 5. Runtime & seasons
    under_hr = re.search(r"\b(?:under|less\s+than|below|within|max(?:imum)?)\s+(\d+(?:\.\d+)?)\s*(?:hrs?|hours?)\b", lower)
    under_min = re.search(r"\b(?:under|less\s+than|below|within|max(?:imum)?)\s+(\d+)\s*(?:mins?|minutes?)\b", lower)
    over_hr = re.search(r"\b(?:over|more\s+than|above|at\s+least|min(?:imum)?)\s+(\d+(?:\.\d+)?)\s*(?:hrs?|hours?)\b", lower)
    over_min = re.search(r"\b(?:over|more\s+than|above|at\s+least|min(?:imum)?)\s+(\d+)\s*(?:mins?|minutes?)\b", lower)

    if under_hr:
        parsed.max_runtime_min = int(round(float(under_hr.group(1)) * 60))
    elif under_min:
        parsed.max_runtime_min = int(under_min.group(1))
    elif re.search(r"\bshort\s+(?:movie|film)\b", lower):
        parsed.max_runtime_min = 95

    if over_hr:
        parsed.min_runtime_min = int(round(float(over_hr.group(1)) * 60))
    elif over_min:
        parsed.min_runtime_min = int(over_min.group(1))

    season_match = re.search(r"\b(?:under|max|only)?\s*(\d+)\s+seasons?\b", lower)
    if season_match:
        parsed.max_seasons = int(season_match.group(1))
    elif re.search(r"\bmini[-\s]?series\b", lower):
        parsed.max_seasons = 1

    # 6. Era & release year
    era_full = re.search(r"\b(19[3-9]0s|20[0-2]0s)\b", lower)
    if era_full:
        parsed.era = era_full.group(1)
    else:
        era_short = re.search(r"\b([3-9]0s|00s)\b", lower)
        if era_short:
            parsed.era = ERA_SHORTCUTS.get(era_short.group(1))

    after_yr = re.search(r"\b(?:after|since|from)\s+(19\d{2}|20[0-2]\d)\b", lower)
    before_yr = re.search(r"\b(?:before|until|pre[-\s]?)\s*(19\d{2}|20[0-2]\d)\b", lower)
    if after_yr:
        parsed.min_year = int(after_yr.group(1))
    if before_yr:
        parsed.max_year = int(before_yr.group(1))

    # 7. Intensity
    if re.search(r"\b(?:light|lighthearted|light-hearted|feel[-\s]?good|chill|easy\s+watch)\b", lower):
        parsed.intensity = "Light"
    elif re.search(r"\b(?:heavy|intense|gritty|dark)\b", lower):
        parsed.intensity = "Heavy"

    # 8. Watch with & certificate safety
    if re.search(r"\b(?:with\s+family|family[-\s]?friendly|family\s+watch|family)\b", lower):
        parsed.watch_with.append("Family")
        parsed.exclude_adult = True
    if re.search(r"\b(?:for\s+kids|kids|children|family\s+safe)\b", lower):
        if "Family" not in parsed.watch_with:
            parsed.watch_with.append("Family")
        parsed.family_safe_strict = True
        parsed.exclude_adult = True
    if re.search(r"\b(?:with\s+friends|friends)\b", lower):
        parsed.watch_with.append("Friends")
    if re.search(r"\b(?:date\s+night|on\s+a\s+date|with\s+partner)\b", lower):
        parsed.watch_with.append("Date")
    if re.search(r"\b(?:watch\s+alone|solo)\b", lower):
        parsed.watch_with.append("Alone")

    # 9. Platforms (platform_group)
    for pattern, group_name in PLATFORM_ALIASES:
        if re.search(pattern, lower) and group_name not in parsed.platform_groups:
            parsed.platform_groups.append(group_name)

    # 10. Content avoidance
    for pattern, note in CONTENT_AVOID_PATTERNS:
        if re.search(pattern, lower) and note not in parsed.avoid_content:
            parsed.avoid_content.append(note)

    return parsed


def build_chroma_where(parsed: ParsedQuery, skip_filter: str | None = None) -> dict[str, Any] | None:
    conditions: list[dict[str, Any]] = []

    if parsed.media_type and skip_filter != "type":
        conditions.append({"type": {"$eq": parsed.media_type}})

    if parsed.languages and skip_filter != "languages":
        if len(parsed.languages) == 1:
            conditions.append({"language": {"$eq": parsed.languages[0]}})
        else:
            conditions.append({"language": {"$in": parsed.languages}})

    if parsed.industries and skip_filter != "industries":
        if len(parsed.industries) == 1:
            conditions.append({"industry": {"$eq": parsed.industries[0]}})
        else:
            conditions.append({"industry": {"$in": parsed.industries}})

    if parsed.free_to_watch is True and skip_filter != "free_to_watch":
        conditions.append({"free_to_watch": {"$eq": True}})

    if parsed.max_runtime_min is not None and skip_filter != "max_runtime_min":
        conditions.append({"runtime_min": {"$lte": parsed.max_runtime_min}})
    if parsed.min_runtime_min is not None and skip_filter != "min_runtime_min":
        conditions.append({"runtime_min": {"$gte": parsed.min_runtime_min}})

    if parsed.max_seasons is not None and skip_filter != "max_seasons":
        conditions.append({"seasons": {"$lte": parsed.max_seasons}})

    if parsed.era and skip_filter != "era":
        conditions.append({"era": {"$eq": parsed.era}})
    if parsed.min_year is not None and skip_filter != "min_year":
        conditions.append({"release_year": {"$gte": parsed.min_year}})
    if parsed.max_year is not None and skip_filter != "max_year":
        conditions.append({"release_year": {"$lte": parsed.max_year}})

    if parsed.intensity and skip_filter != "intensity":
        conditions.append({"intensity": {"$eq": parsed.intensity}})

    if parsed.family_safe_strict and skip_filter != "certification":
        conditions.append({"certification_in": {"$nin": ["A", "Unknown"]}})
    elif parsed.exclude_adult and skip_filter != "certification":
        conditions.append({"certification_in": {"$ne": "A"}})

    if not conditions:
        return None
    if len(conditions) == 1:
        return conditions[0]
    return {"$and": conditions}


def _passes_post_filters(
    payload: dict[str, Any],
    parsed: ParsedQuery,
    skip_filter: str | None = None,
) -> bool:
    if parsed.platform_groups and skip_filter != "platform_groups":
        title_platforms = set(payload.get("platform_groups", []))
        if not any(pg in title_platforms for pg in parsed.platform_groups):
            return False

    if parsed.watch_with and skip_filter != "watch_with":
        title_watch_with = {
            item.strip() for item in (payload.get("watch_with") or "").split(",") if item.strip()
        }
        # "Anyone" is compatible with any viewer group
        if "Anyone" not in title_watch_with and not any(
            ww in title_watch_with for ww in parsed.watch_with
        ):
            return False

    if parsed.avoid_content and skip_filter != "avoid_content":
        title_notes = {
            item.strip() for item in (payload.get("content_notes") or "").split(",") if item.strip()
        }
        if any(note in title_notes for note in parsed.avoid_content):
            return False

    if parsed.exclude_adult and skip_filter != "certification":
        title_notes = {
            item.strip() for item in (payload.get("content_notes") or "").split(",") if item.strip()
        }
        if "Adults only (A)" in title_notes:
            return False

    return True


def _normalize_title_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def find_seed_title(
    seed_name: str,
    payloads: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    target = _normalize_title_key(seed_name)
    if not target:
        return None

    exact_matches: list[dict[str, Any]] = []
    partial_matches: list[dict[str, Any]] = []

    for payload in payloads.values():
        t_norm = _normalize_title_key(payload.get("title", ""))
        orig_norm = _normalize_title_key(payload.get("original_title", ""))
        if target == t_norm or (orig_norm and target == orig_norm):
            exact_matches.append(payload)
        elif target in t_norm or (orig_norm and target in orig_norm):
            partial_matches.append(payload)

    if exact_matches:
        return max(exact_matches, key=lambda p: float(p.get("popularity") or 0.0))
    if partial_matches:
        return max(partial_matches, key=lambda p: float(p.get("popularity") or 0.0))
    return None


def _compute_composite_score(similarity: float, payload: dict[str, Any]) -> float:
    rating = float(payload.get("rating") or 5.0)
    popularity = float(payload.get("popularity") or 0.0)
    rating_norm = max(0.0, min(rating / 10.0, 1.0))
    pop_norm = max(0.0, min(math.log1p(max(popularity, 0.0)) / 8.0, 1.0))
    return round(0.80 * similarity + 0.15 * rating_norm + 0.05 * pop_norm, 4)


def _query_candidates(
    query_vec: list[float],
    parsed: ParsedQuery,
    collection: chromadb.Collection,
    payloads: dict[str, dict[str, Any]],
    exclude_id: str | None = None,
    skip_filter: str | None = None,
    n_fetch: int = 150,
) -> list[dict[str, Any]]:
    where_clause = build_chroma_where(parsed, skip_filter=skip_filter)
    query_kwargs: dict[str, Any] = {
        "query_embeddings": [query_vec],
        "n_results": n_fetch,
        "include": ["distances"],
    }
    if where_clause:
        query_kwargs["where"] = where_clause

    raw = collection.query(**query_kwargs)
    ids = raw["ids"][0] if raw.get("ids") else []
    distances = raw["distances"][0] if raw.get("distances") else []

    candidates: list[dict[str, Any]] = []
    for title_id, dist in zip(ids, distances):
        if exclude_id and title_id == exclude_id:
            continue
        payload = payloads.get(title_id)
        if not payload:
            continue
        if not _passes_post_filters(payload, parsed, skip_filter=skip_filter):
            continue

        similarity = round(max(0.0, 1.0 - float(dist)), 4)
        composite = _compute_composite_score(similarity, payload)
        candidates.append(
            {
                "title_id": title_id,
                "score": composite,
                "similarity": similarity,
                "title": payload.get("title", ""),
                "original_title": payload.get("original_title", ""),
                "type": payload.get("type", ""),
                "release_year": payload.get("release_year"),
                "language": payload.get("language", ""),
                "runtime_min": payload.get("runtime_min"),
                "seasons": payload.get("seasons"),
                "certification_in": payload.get("certification_in", "Unknown"),
                "intensity": payload.get("intensity", ""),
                "watch_with": payload.get("watch_with", ""),
                "genres": payload.get("genres", ""),
                "rating": payload.get("rating"),
                "popularity": payload.get("popularity"),
                "free_to_watch": payload.get("free_to_watch", False),
                "platform_groups": payload.get("platform_groups", []),
                "watch_options": payload.get("watch_options", []),
                "hook": payload.get("hook", ""),
                "overview": payload.get("overview", ""),
                "tmdb_url": payload.get("tmdb_url", ""),
                "data_as_of": payload.get("data_as_of", ""),
            }
        )

    candidates.sort(key=lambda item: (item["score"], item["similarity"]), reverse=True)
    return candidates


def _suggest_relaxations(
    query_vec: list[float],
    parsed: ParsedQuery,
    collection: chromadb.Collection,
    payloads: dict[str, dict[str, Any]],
    exclude_id: str | None = None,
) -> list[dict[str, Any]]:
    probe_keys = [
        ("free_to_watch", "Remove 'free to watch' requirement"),
        ("platform_groups", "Allow any streaming/rental platform"),
        ("max_runtime_min", "Remove or widen maximum runtime limit"),
        ("languages", "Allow any language"),
        ("era", "Remove decade/era restriction"),
        ("min_year", "Remove minimum release year"),
        ("intensity", "Allow any intensity (Light/Medium/Heavy)"),
        ("watch_with", "Remove 'watch with' restriction"),
        ("avoid_content", "Relax content-avoidance filter"),
        ("certification", "Allow broader India certificates"),
        ("type", "Allow both Movies and Series"),
    ]

    active = parsed.active_filters_summary()
    suggestions: list[dict[str, Any]] = []
    for key, label in probe_keys:
        if key == "certification" and "certification_safe" not in active:
            continue
        if key != "certification" and key not in active:
            continue

        unlocked = _query_candidates(
            query_vec=query_vec,
            parsed=parsed,
            collection=collection,
            payloads=payloads,
            exclude_id=exclude_id,
            skip_filter=key,
            n_fetch=100,
        )
        if unlocked:
            suggestions.append(
                {
                    "relax_filter": key,
                    "suggestion": label,
                    "unlocked_count": len(unlocked),
                }
            )

    suggestions.sort(key=lambda item: item["unlocked_count"], reverse=True)
    if suggestions:
        return suggestions

    # Fallback when multiple conflicting filters are active simultaneously:
    # test keeping only one core constraint at a time.
    broad_probes = [
        ("languages", "Keep language filter only and relax other constraints"),
        ("type", "Keep Movie/Series type only and relax other constraints"),
        ("free_to_watch", "Keep free-to-watch filter only and relax other constraints"),
    ]
    for key, label in broad_probes:
        if key not in active:
            continue
        broad_parsed = ParsedQuery(raw_query=parsed.raw_query, vibe_query=parsed.vibe_query)
        if key == "languages":
            broad_parsed.languages = list(parsed.languages)
        elif key == "type":
            broad_parsed.media_type = parsed.media_type
        elif key == "free_to_watch":
            broad_parsed.free_to_watch = parsed.free_to_watch

        unlocked = _query_candidates(
            query_vec=query_vec,
            parsed=broad_parsed,
            collection=collection,
            payloads=payloads,
            exclude_id=exclude_id,
            n_fetch=100,
        )
        if unlocked:
            suggestions.append(
                {
                    "relax_filter": f"all_except_{key}",
                    "suggestion": label,
                    "unlocked_count": len(unlocked),
                }
            )

    suggestions.sort(key=lambda item: item["unlocked_count"], reverse=True)
    return suggestions


def retrieve(
    query: str,
    top_k: int = 5,
    chroma_dir: Path = DEFAULT_CHROMA_DIR,
    payloads_path: Path = DEFAULT_PAYLOADS_PATH,
    collection_name: str = COLLECTION_NAME,
    model_name: str = EMBEDDING_MODEL,
) -> dict[str, Any]:
    """Run deterministic 3-stage hybrid retrieval on ChromaDB (no LLM)."""
    if not query or not query.strip():
        return {
            "status": "empty_query",
            "query": query,
            "parsed_filters": {},
            "results": [],
            "relaxation_suggestions": [],
            "message": "Please describe a movie or series vibe, or try one of the example prompts.",
        }

    parsed = parse_query(query)
    collection = get_collection(str(chroma_dir), collection_name)
    payloads = get_payloads(str(payloads_path))

    exclude_id: str | None = None
    seed_info: dict[str, Any] | None = None

    if parsed.more_like_title:
        seed = find_seed_title(parsed.more_like_title, payloads)
        if seed is None:
            return {
                "status": "seed_not_found",
                "query": query,
                "parsed_filters": parsed.active_filters_summary(),
                "seed_title": parsed.more_like_title,
                "results": [],
                "relaxation_suggestions": [],
                "message": (
                    f"'{parsed.more_like_title}' is not in the 3,000-title dataset. "
                    "Describe the vibe, genres, or themes you liked so I can find matches from the dataset."
                ),
            }
        exclude_id = seed["title_id"]
        seed_info = {
            "title_id": seed["title_id"],
            "title": seed["title"],
            "release_year": seed.get("release_year"),
        }
        stored = collection.get(ids=[exclude_id], include=["embeddings"])
        embeddings = stored.get("embeddings")
        query_vec = list(embeddings[0]) if embeddings is not None and len(embeddings) > 0 else next(
            get_embedder(model_name).embed([parsed.vibe_query])
        ).tolist()
    else:
        embedder = get_embedder(model_name)
        query_vec = next(embedder.embed([parsed.vibe_query])).tolist()

    candidates = _query_candidates(
        query_vec=query_vec,
        parsed=parsed,
        collection=collection,
        payloads=payloads,
        exclude_id=exclude_id,
        n_fetch=150,
    )

    if not candidates:
        suggestions = _suggest_relaxations(
            query_vec=query_vec,
            parsed=parsed,
            collection=collection,
            payloads=payloads,
            exclude_id=exclude_id,
        )
        return {
            "status": "no_matches",
            "query": query,
            "seed_title": seed_info,
            "parsed_filters": parsed.active_filters_summary(),
            "results": [],
            "relaxation_suggestions": suggestions,
            "message": (
                "No titles in the 3,000-title dataset match all of your filters. "
                + (
                    f"Try relaxing: {suggestions[0]['suggestion']} ({suggestions[0]['unlocked_count']} matches)."
                    if suggestions
                    else "Try broadening your query or removing some filters."
                )
            ),
        }

    return {
        "status": "ok",
        "query": query,
        "seed_title": seed_info,
        "parsed_filters": parsed.active_filters_summary(),
        "total_matched_in_pool": len(candidates),
        "results": candidates[:top_k],
        "relaxation_suggestions": [],
        "message": f"Found {min(len(candidates), top_k)} grounded match(es) from the dataset.",
    }
