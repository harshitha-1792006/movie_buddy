from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from src.app.generator import chat

ROOT = Path(__file__).resolve().parent.parent.parent
UI_HTML_PATH = ROOT / "UI" / "index.html"

app = FastAPI(title="Movie Buddy API", version="1.0.0")


class ChatRequest(BaseModel):
    query: str
    top_k: int = 5


@app.get("/")
def serve_ui() -> FileResponse:
    return FileResponse(UI_HTML_PATH)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/chat")
def api_chat(req: ChatRequest) -> JSONResponse:
    top_k = max(1, min(req.top_k, 5))
    try:
        result: dict[str, Any] = chat(req.query, top_k=top_k)
        return JSONResponse(content=result)
    except Exception as exc:
        return JSONResponse(
            status_code=503,
            content={
                "status": "error",
                "query": req.query,
                "message": "Movie Buddy is momentarily busy. Please try again in a few seconds.",
                "detail": str(exc),
                "picks": [],
                "relaxation_suggestions": [],
            },
        )


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("src.app.server:app", host="0.0.0.0", port=port, reload=False)
