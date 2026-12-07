import json
from pathlib import Path

from src.ingest.clean_data import DEFAULT_OUTPUT_DIR, run_phase1


def test_phase1_outputs_and_counts():
    results = run_phase1()

    assert len(results["titles"]) == 3000
    assert len(results["where_to_watch"]) == 8886
    assert len(results["data_dictionary"]) == 46
    assert len(results["sources_and_credits"]) == 5

    for filename in [
        "titles_cleaned.json",
        "where_to_watch_cleaned.json",
        "data_dictionary.json",
        "sources_and_credits.json",
    ]:
        path = Path(DEFAULT_OUTPUT_DIR) / filename
        assert path.exists(), f"Expected processed file missing: {path}"
        loaded = json.loads(path.read_text(encoding="utf-8"))
        assert len(loaded) > 0


def test_titles_cleaning_rules():
    titles = json.loads(
        (Path(DEFAULT_OUTPUT_DIR) / "titles_cleaned.json").read_text(encoding="utf-8")
    )
    assert len(titles) == 3000

    for row in titles:
        assert row["title_id"].startswith(("m_", "tv_"))
        assert row["type"] in {"Movie", "Series"}
        assert row["certification_in"] != ""
        assert isinstance(row["free_to_watch"], bool)
        assert isinstance(row["has_plot"], bool)
        assert isinstance(row["watch_options"], list)
        assert isinstance(row["platform_groups"], list)


def test_where_to_watch_cleaning_rules():
    wtw = json.loads(
        (Path(DEFAULT_OUTPUT_DIR) / "where_to_watch_cleaned.json").read_text(encoding="utf-8")
    )
    assert len(wtw) == 8886
    for row in wtw:
        assert row["region"] == "IN"
        assert row["platform_group"] != ""
        assert row["access_type"] != ""
        assert row["as_of"] != ""
