from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_PROCESSED_DIR = ROOT / "data" / "processed"


def _build_document_text(row: dict[str, Any]) -> str:
    search_text = (row.get("search_text") or "").strip()
    if search_text:
        return search_text

    parts = [
        f"{row.get('title', '').strip()} ({row.get('release_year') or ''}).",
        f"{row.get('language', '').strip()} {row.get('type', '').strip()}.",
        f"Genres: {row.get('genres', '').strip()}." if row.get("genres") else "",
        row.get("hook", "").strip(),
    ]
    return " ".join(p for p in parts if p).strip()


def _build_metadata(row: dict[str, Any]) -> dict[str, str | int | float | bool]:
    """Build flat ChromaDB-compatible scalar metadata (no None or list values)."""
    metadata: dict[str, str | int | float | bool] = {
        "title_id": str(row["title_id"]),
        "type": str(row["type"]),
        "title": str(row.get("title", "")),
        "original_title": str(row.get("original_title", "")),
        "language": str(row.get("language", "")),
        "industry": str(row.get("industry", "")),
        "origin_country": str(row.get("origin_country", "")),
        "era": str(row.get("era", "")),
        "length_bucket": str(row.get("length_bucket", "")),
        "status": str(row.get("status", "")),
        "certification_in": str(row.get("certification_in") or "Unknown"),
        "genres": str(row.get("genres", "")),
        "mood": str(row.get("mood", "")),
        "themes": str(row.get("themes", "")),
        "intensity": str(row.get("intensity", "")),
        "watch_with": str(row.get("watch_with", "")),
        "content_notes": str(row.get("content_notes", "")),
        "platform_groups": ", ".join(row.get("platform_groups", [])),
        "free_to_watch": bool(row.get("free_to_watch", False)),
        "has_plot": bool(row.get("has_plot", False)),
    }

    numeric_fields = (
        "release_year",
        "runtime_min",
        "seasons",
        "episodes",
        "binge_hours",
        "rating",
        "vote_count",
        "popularity",
    )
    for field in numeric_fields:
        val = row.get(field)
        if val is not None:
            metadata[field] = val

    return metadata


def _build_payload(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "title_id": row["title_id"],
        "type": row["type"],
        "title": row.get("title", ""),
        "original_title": row.get("original_title", ""),
        "language": row.get("language", ""),
        "industry": row.get("industry", ""),
        "release_year": row.get("release_year"),
        "era": row.get("era", ""),
        "runtime_min": row.get("runtime_min"),
        "length_bucket": row.get("length_bucket", ""),
        "seasons": row.get("seasons"),
        "episodes": row.get("episodes"),
        "binge_hours": row.get("binge_hours"),
        "status": row.get("status", ""),
        "certification_in": row.get("certification_in") or "Unknown",
        "genres": row.get("genres", ""),
        "mood": row.get("mood", ""),
        "themes": row.get("themes", ""),
        "intensity": row.get("intensity", ""),
        "watch_with": row.get("watch_with", ""),
        "content_notes": row.get("content_notes", ""),
        "hook": row.get("hook", ""),
        "overview": row.get("overview", ""),
        "director_or_creator": row.get("director_or_creator", ""),
        "top_cast": row.get("top_cast", ""),
        "rating": row.get("rating"),
        "vote_count": row.get("vote_count"),
        "popularity": row.get("popularity"),
        "streaming_in": row.get("streaming_in", ""),
        "free_to_watch": bool(row.get("free_to_watch", False)),
        "platform_groups": row.get("platform_groups", []),
        "watch_options": row.get("watch_options", []),
        "watch_page_url": row.get("watch_page_url", ""),
        "poster_url": row.get("poster_url", ""),
        "tmdb_url": row.get("tmdb_url", ""),
        "imdb_url": row.get("imdb_url", ""),
        "data_as_of": row.get("data_as_of", ""),
    }


def run_phase2(processed_dir: Path = DEFAULT_PROCESSED_DIR) -> list[dict[str, Any]]:
    titles_path = processed_dir / "titles_cleaned.json"
    titles = json.loads(titles_path.read_text(encoding="utf-8"))

    chunks: list[dict[str, Any]] = []
    payloads_by_id: dict[str, dict[str, Any]] = {}

    for row in titles:
        title_id = str(row["title_id"])
        payload = _build_payload(row)
        chunk = {
            "id": title_id,
            "document": _build_document_text(row),
            "metadata": _build_metadata(row),
            "payload": payload,
        }
        chunks.append(chunk)
        payloads_by_id[title_id] = payload

    (processed_dir / "chunks.json").write_text(
        json.dumps(chunks, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (processed_dir / "title_payloads.json").write_text(
        json.dumps(payloads_by_id, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return chunks


if __name__ == "__main__":
    chunks = run_phase2()
    print(f"Total chunks created: {len(chunks)}")
    for idx, sample in enumerate(chunks[:2], start=1):
        print(f"\n--- Sample Chunk {idx} ---")
        print(json.dumps(sample, ensure_ascii=False, indent=2))
