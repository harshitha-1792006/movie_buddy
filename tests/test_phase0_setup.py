from importlib.util import find_spec
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent


def test_project_structure_exists():
    for rel_path in [
        "src",
        "src/ingest",
        "src/app",
        "tests",
        "data",
        "docs",
        "requirements.txt",
        ".gitignore",
        ".env.example",
        "data/movie_buddy_starter_3000.xlsx",
    ]:
        assert (ROOT / rel_path).exists(), f"Missing expected path: {rel_path}"


def test_gitignore_hides_env_and_venv():
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    entries = {line.strip() for line in gitignore if line.strip() and not line.startswith("#")}
    assert ".env" in entries
    assert ".venv/" in entries


def test_no_heavy_paid_or_pytorch_dependencies():
    reqs = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "torch" not in reqs
    assert "sentence-transformers" not in reqs
    assert find_spec("torch") is None
    assert find_spec("sentence_transformers") is None


def test_core_packages_importable():
    for module_name in ["fastembed", "chromadb", "groq", "openpyxl", "dotenv", "fastapi"]:
        assert find_spec(module_name) is not None, f"Package not installed: {module_name}"


def test_dataset_sheets_readable():
    wb = openpyxl.load_workbook(ROOT / "data" / "movie_buddy_starter_3000.xlsx", read_only=True)
    try:
        assert set(wb.sheetnames) == {
            "Titles",
            "Where to watch",
            "Data dictionary",
            "Sources and credits",
        }
    finally:
        wb.close()
