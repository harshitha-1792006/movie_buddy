from src.app.retriever import parse_query, retrieve


def test_parse_query_facts_free_runtime():
    parsed = parse_query(
        "Something light about friendship, Kannada or Hindi, under 2 hours, free to watch"
    )
    assert parsed.intensity == "Light"
    assert parsed.languages == ["Hindi", "Kannada"] or set(parsed.languages) == {"Kannada", "Hindi"}
    assert parsed.max_runtime_min == 120
    assert parsed.free_to_watch is True


def test_retrieve_facts_free_and_runtime_filters():
    resp = retrieve("comedy movies under 2 hours free to watch", top_k=10)
    assert resp["status"] == "ok"
    assert len(resp["results"]) > 0
    for item in resp["results"]:
        assert item["type"] == "Movie"
        assert item["free_to_watch"] is True
        assert item["runtime_min"] is not None and item["runtime_min"] <= 120


def test_retrieve_platform_and_language_filter():
    resp = retrieve("thriller movies in Hindi on Netflix", top_k=5)
    assert resp["status"] == "ok"
    for item in resp["results"]:
        assert item["type"] == "Movie"
        assert item["language"] == "Hindi"
        assert "Netflix" in item["platform_groups"]


def test_retrieve_more_like_in_dataset_excludes_seed():
    resp = retrieve("more like Iron Man", top_k=5)
    assert resp["status"] == "ok"
    assert resp["seed_title"]["title_id"] == "m_1726"
    returned_ids = [item["title_id"] for item in resp["results"]]
    assert "m_1726" not in returned_ids
    assert len(returned_ids) == 5


def test_retrieve_more_like_not_in_dataset():
    resp = retrieve("more like CompletelyFakeNonExistentMovie9999", top_k=5)
    assert resp["status"] == "seed_not_found"
    assert resp["results"] == []


def test_retrieve_no_matches_returns_relaxation_advice():
    resp = retrieve("Kannada series from 1930s under 20 minutes free to watch on Crunchyroll", top_k=5)
    assert resp["status"] == "no_matches"
    assert resp["results"] == []
    assert len(resp["relaxation_suggestions"]) > 0


def test_retrieve_empty_query():
    resp = retrieve("   ")
    assert resp["status"] == "empty_query"
    assert resp["results"] == []
