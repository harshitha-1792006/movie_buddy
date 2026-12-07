from pathlib import Path

from src.ingest.build_index import (
    COLLECTION_NAME,
    DEFAULT_CHROMA_DIR,
    get_chroma_collection,
    search_chroma,
)


def test_chroma_persisted_count():
    assert Path(DEFAULT_CHROMA_DIR).exists()
    collection = get_chroma_collection(chroma_dir=DEFAULT_CHROMA_DIR, collection_name=COLLECTION_NAME)
    assert collection.count() == 3000


def test_family_thriller_search_returns_grounded_results():
    results = search_chroma("family thriller", n_results=5)
    assert len(results) == 5
    for item in results:
        assert item["title_id"].startswith(("m_", "tv_"))
        assert item["title"] != ""
        assert item["tmdb_url"].startswith("https://www.themoviedb.org/")
        assert 0.0 <= item["similarity"] <= 1.0
