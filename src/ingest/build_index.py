from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import chromadb
from fastembed import TextEmbedding

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CHUNKS_PATH = ROOT / "data" / "processed" / "chunks.json"
DEFAULT_PAYLOADS_PATH = ROOT / "data" / "processed" / "title_payloads.json"
DEFAULT_CHROMA_DIR = ROOT / "data" / "chroma"
COLLECTION_NAME = "movie_buddy_titles"
EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"


def get_embedding_model(model_name: str = EMBEDDING_MODEL) -> TextEmbedding:
    return TextEmbedding(model_name=model_name)


def get_chroma_collection(
    chroma_dir: Path = DEFAULT_CHROMA_DIR,
    collection_name: str = COLLECTION_NAME,
) -> chromadb.Collection:
    chroma_dir.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(chroma_dir))
    return client.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"},
    )


def build_index(
    chunks_path: Path = DEFAULT_CHUNKS_PATH,
    chroma_dir: Path = DEFAULT_CHROMA_DIR,
    collection_name: str = COLLECTION_NAME,
    model_name: str = EMBEDDING_MODEL,
    batch_size: int = 128,
) -> int:
    chunks: list[dict[str, Any]] = json.loads(chunks_path.read_text(encoding="utf-8"))
    model = get_embedding_model(model_name)
    collection = get_chroma_collection(chroma_dir=chroma_dir, collection_name=collection_name)

    documents = [chunk["document"] for chunk in chunks]
    embeddings = [vec.tolist() for vec in model.embed(documents, batch_size=64)]

    total = len(chunks)
    for start in range(0, total, batch_size):
        end = min(start + batch_size, total)
        batch = chunks[start:end]
        collection.upsert(
            ids=[c["id"] for c in batch],
            embeddings=embeddings[start:end],
            documents=[c["document"] for c in batch],
            metadatas=[c["metadata"] for c in batch],
        )

    return collection.count()


def search_chroma(
    query: str,
    n_results: int = 5,
    where: dict[str, Any] | None = None,
    chroma_dir: Path = DEFAULT_CHROMA_DIR,
    payloads_path: Path = DEFAULT_PAYLOADS_PATH,
    collection_name: str = COLLECTION_NAME,
    model_name: str = EMBEDDING_MODEL,
) -> list[dict[str, Any]]:
    model = get_embedding_model(model_name)
    collection = get_chroma_collection(chroma_dir=chroma_dir, collection_name=collection_name)
    payloads = json.loads(payloads_path.read_text(encoding="utf-8"))

    query_vec = next(model.embed([query])).tolist()
    query_kwargs: dict[str, Any] = {
        "query_embeddings": [query_vec],
        "n_results": n_results,
        "include": ["metadatas", "distances"],
    }
    if where:
        query_kwargs["where"] = where

    raw = collection.query(**query_kwargs)
    ids = raw["ids"][0] if raw.get("ids") else []
    distances = raw["distances"][0] if raw.get("distances") else []

    results: list[dict[str, Any]] = []
    for title_id, dist in zip(ids, distances):
        payload = payloads.get(title_id, {})
        results.append(
            {
                "title_id": title_id,
                "similarity": round(1.0 - float(dist), 4),
                "title": payload.get("title", ""),
                "type": payload.get("type", ""),
                "release_year": payload.get("release_year"),
                "language": payload.get("language", ""),
                "genres": payload.get("genres", ""),
                "certification_in": payload.get("certification_in", "Unknown"),
                "watch_with": payload.get("watch_with", ""),
                "intensity": payload.get("intensity", ""),
                "rating": payload.get("rating"),
                "hook": payload.get("hook", ""),
                "watch_options": payload.get("watch_options", []),
                "tmdb_url": payload.get("tmdb_url", ""),
            }
        )
    return results


if __name__ == "__main__":
    count = build_index()
    print(f"ChromaDB collection '{COLLECTION_NAME}' persisted at {DEFAULT_CHROMA_DIR} with {count} items.")
