import json
from types import SimpleNamespace

from src.app.generator import GROQ_MODEL, MAX_TOKENS, TEMPERATURE, generate_response


class _FakeCompletions:
    def __init__(self):
        self.last_kwargs = None

    def create(self, **kwargs):
        self.last_kwargs = kwargs
        payload = json.dumps(
            {
                "m_38365": {
                    "why_it_matches": "A lighthearted comedy about longtime friends reuniting."
                }
            }
        )
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=payload))]
        )


class _FakeGroqClient:
    def __init__(self):
        self.chat = SimpleNamespace(completions=_FakeCompletions())


def test_generate_response_uses_gpt_oss_20b_and_deterministic_cards():
    fake_client = _FakeGroqClient()
    retrieval_result = {
        "status": "ok",
        "results": [
            {
                "title_id": "m_38365",
                "title": "Grown Ups",
                "type": "Movie",
                "release_year": 2010,
                "language": "English",
                "runtime_min": 102,
                "seasons": None,
                "rating": 6.4,
                "certification_in": "Unknown",
                "genres": "Comedy",
                "hook": "Boys will be boys. . . some longer than others.",
                "overview": "After their high school basketball coach passes away, five friends reunite.",
                "watch_options": [
                    {
                        "platform": "SonyLIV",
                        "platform_group": "SonyLIV",
                        "access_type": "Subscription",
                        "as_of": "2026-11-21",
                    }
                ],
                "tmdb_url": "https://www.themoviedb.org/movie/38365",
            }
        ],
    }

    resp = generate_response("light comedy with friends", retrieval_result, client=fake_client)
    call_kwargs = fake_client.chat.completions.last_kwargs

    assert call_kwargs["model"] == GROQ_MODEL == "openai/gpt-oss-20b"
    assert call_kwargs["temperature"] == TEMPERATURE == 0.2
    assert call_kwargs["max_tokens"] == MAX_TOKENS == 500
    assert resp["status"] == "ok"
    assert len(resp["picks"]) == 1
    pick = resp["picks"][0]
    assert pick["title"] == "Grown Ups"
    assert pick["tmdb_url"] == "https://www.themoviedb.org/movie/38365"
    assert "longtime friends" in pick["why_it_matches"]


def test_generate_response_no_matches_skips_llm():
    fake_client = _FakeGroqClient()
    retrieval_result = {
        "status": "no_matches",
        "message": "No titles in the 3,000-title dataset match all of your filters.",
        "results": [],
        "relaxation_suggestions": [{"relax_filter": "free_to_watch", "unlocked_count": 10}],
    }
    resp = generate_response("impossible query", retrieval_result, client=fake_client)
    assert resp["status"] == "no_matches"
    assert resp["picks"] == []
    assert fake_client.chat.completions.last_kwargs is None
