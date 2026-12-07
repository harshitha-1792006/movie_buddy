import json
from pathlib import Path

from src.ingest.chunk_data import DEFAULT_PROCESSED_DIR, run_phase2


def test_phase2_chunks_and_payloads_created():
    chunks = run_phase2()
    assert len(chunks) == 3000

    chunks_path = Path(DEFAULT_PROCESSED_DIR) / "chunks.json"
    payloads_path = Path(DEFAULT_PROCESSED_DIR) / "title_payloads.json"
    assert chunks_path.exists()
    assert payloads_path.exists()

    payloads = json.loads(payloads_path.read_text(encoding="utf-8"))
    assert len(payloads) == 3000


def test_phase2_chunk_schema_and_token_budget():
    chunks = json.loads(
        (Path(DEFAULT_PROCESSED_DIR) / "chunks.json").read_text(encoding="utf-8")
    )
    seen_ids = set()
    for chunk in chunks:
        cid = chunk["id"]
        assert cid.startswith(("m_", "tv_"))
        assert cid not in seen_ids
        seen_ids.add(cid)

        doc = chunk["document"]
        assert isinstance(doc, str) and len(doc.strip()) > 0
        assert len(doc.split()) <= 400

        meta = chunk["metadata"]
        for key, val in meta.items():
            assert isinstance(val, (str, int, float, bool)), (
                f"Invalid metadata type for {key}: {type(val)}"
            )
        assert meta["certification_in"] != ""

        payload = chunk["payload"]
        assert payload["tmdb_url"].startswith("https://www.themoviedb.org/")
        assert isinstance(payload["watch_options"], list)
