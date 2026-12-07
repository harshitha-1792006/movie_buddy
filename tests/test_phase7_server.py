from fastapi.testclient import TestClient

from src.app import server

client = TestClient(server.app)


def test_serve_ui_returns_html():
    res = client.get("/")
    assert res.status_code == 200
    assert "Movie Buddy" in res.text
    assert "/api/chat" in res.text
    assert (
        "This product uses the TMDB API but is not endorsed or certified by TMDB. "
        "Streaming availability by JustWatch."
    ) in res.text


def test_health_endpoint():
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_api_chat_returns_guarded_picks(monkeypatch):
    def fake_chat(query: str, top_k: int = 5):
        return {
            "status": "ok",
            "query": query,
            "model": "openai/gpt-oss-20b",
            "message": "Here are 1 grounded pick(s) from the dataset:",
            "picks": [
                {
                    "title_id": "m_1726",
                    "title": "Iron Man",
                    "type": "Movie",
                    "release_year": 2008,
                    "language": "English",
                    "runtime_min": 126,
                    "seasons": None,
                    "rating": 7.7,
                    "certification_in": "UA",
                    "hook": "Heroes aren't born. They're built.",
                    "why_it_matches": "Classic superhero action.",
                    "watch_options": [],
                    "tmdb_url": "https://www.themoviedb.org/movie/1726",
                }
            ],
            "relaxation_suggestions": [],
        }

    monkeypatch.setattr(server, "chat", fake_chat)
    res = client.post("/api/chat", json={"query": "superhero movie", "top_k": 5})
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert len(data["picks"]) == 1
    assert data["picks"][0]["title"] == "Iron Man"
