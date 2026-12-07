from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

import openpyxl

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_EXCEL_PATH = ROOT / "data" / "movie_buddy_starter_3000.xlsx"
DEFAULT_OUTPUT_DIR = ROOT / "data" / "processed"

TMDB_URL_PATTERN = re.compile(r"themoviedb\.org/(movie|tv)/(\d+)")


def _clean_str(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = _clean_str(value).lower()
    return text in {"true", "1", "yes"}


def _to_int(value: Any) -> int | None:
    if value is None or _clean_str(value) == "":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _to_float(value: Any) -> float | None:
    if value is None or _clean_str(value) == "":
        return None
    try:
        return round(float(value), 4)
    except (TypeError, ValueError):
        return None


def _derive_id_and_type(tmdb_url: str) -> tuple[str, str]:
    match = TMDB_URL_PATTERN.search(tmdb_url)
    if not match:
        raise ValueError(f"Cannot derive title_id and type from tmdb_url: {tmdb_url!r}")
    kind, tmdb_id = match.groups()
    if kind == "movie":
        return f"m_{tmdb_id}", "Movie"
    return f"tv_{tmdb_id}", "Series"


def _iter_non_empty_rows(ws: openpyxl.worksheet.worksheet.Worksheet) -> list[tuple[Any, ...]]:
    return [
        row
        for row in ws.iter_rows(values_only=True)
        if any(cell is not None and str(cell).strip() != "" for cell in row)
    ]


def _load_simple_sheet(ws: openpyxl.worksheet.worksheet.Worksheet) -> list[dict[str, str]]:
    rows = _iter_non_empty_rows(ws)
    if not rows:
        return []
    headers = [_clean_str(h) for h in rows[0]]
    records: list[dict[str, str]] = []
    for row in rows[1:]:
        record = {
            headers[idx]: _clean_str(row[idx] if idx < len(row) else "")
            for idx in range(len(headers))
            if headers[idx]
        }
        records.append(record)
    return records


def clean_where_to_watch(ws: openpyxl.worksheet.worksheet.Worksheet) -> list[dict[str, str]]:
    raw_rows = _load_simple_sheet(ws)
    cleaned: list[dict[str, str]] = []
    for row in raw_rows:
        region = row.get("region", "") or "IN"
        if region != "IN":
            continue
        platform = row.get("platform", "")
        platform_group = row.get("platform_group", "") or platform
        cleaned.append(
            {
                "title_id": row.get("title_id", ""),
                "title": row.get("title", ""),
                "platform": platform,
                "platform_group": platform_group,
                "access_type": row.get("access_type", ""),
                "region": region,
                "as_of": row.get("as_of", ""),
            }
        )
    return cleaned


def clean_titles(
    ws: openpyxl.worksheet.worksheet.Worksheet,
    watch_by_id: dict[str, list[dict[str, str]]],
) -> list[dict[str, Any]]:
    rows = _iter_non_empty_rows(ws)
    if not rows:
        return []

    raw_headers = [_clean_str(h) for h in rows[0]]
    # Columns 0 and 1 in the starter workbook contain overview notes instead of
    # title_id/type headers; reconstruct title_id and type from tmdb_url.
    col_indices = {
        name: idx
        for idx, name in enumerate(raw_headers)
        if idx >= 2 and name
    }

    int_fields = {"release_year", "runtime_min", "seasons", "episodes", "vote_count"}
    float_fields = {"binge_hours", "rating", "popularity"}
    bool_fields = {"free_to_watch", "has_plot"}

    cleaned: list[dict[str, Any]] = []
    for row in rows[1:]:
        tmdb_url = _clean_str(row[col_indices["tmdb_url"]])
        title_id, media_type = _derive_id_and_type(tmdb_url)

        record: dict[str, Any] = {
            "title_id": title_id,
            "type": media_type,
        }

        for field, idx in col_indices.items():
            val = row[idx] if idx < len(row) else None
            if field in int_fields:
                record[field] = _to_int(val)
            elif field in float_fields:
                record[field] = _to_float(val)
            elif field in bool_fields:
                record[field] = _to_bool(val)
            else:
                record[field] = _clean_str(val)

        # Data dictionary rule: empty certification_in must be treated as Unknown.
        if not record.get("certification_in"):
            record["certification_in"] = "Unknown"

        watch_options = watch_by_id.get(title_id, [])
        record["watch_options"] = watch_options
        record["platform_groups"] = sorted(
            {opt["platform_group"] for opt in watch_options if opt.get("platform_group")}
        )
        cleaned.append(record)

    return cleaned


def run_phase1(
    excel_path: Path = DEFAULT_EXCEL_PATH,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> dict[str, list[dict[str, Any]]]:
    wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    try:
        where_to_watch = clean_where_to_watch(wb["Where to watch"])
        watch_by_id: dict[str, list[dict[str, str]]] = defaultdict(list)
        for item in where_to_watch:
            watch_by_id[item["title_id"]].append(item)

        titles = clean_titles(wb["Titles"], watch_by_id)
        data_dictionary = _load_simple_sheet(wb["Data dictionary"])
        sources_and_credits = _load_simple_sheet(wb["Sources and credits"])
    finally:
        wb.close()

    output_dir.mkdir(parents=True, exist_ok=True)
    outputs = {
        "titles": titles,
        "where_to_watch": where_to_watch,
        "data_dictionary": data_dictionary,
        "sources_and_credits": sources_and_credits,
    }
    file_map = {
        "titles": "titles_cleaned.json",
        "where_to_watch": "where_to_watch_cleaned.json",
        "data_dictionary": "data_dictionary.json",
        "sources_and_credits": "sources_and_credits.json",
    }
    for key, filename in file_map.items():
        (output_dir / filename).write_text(
            json.dumps(outputs[key], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    return outputs


if __name__ == "__main__":
    results = run_phase1()
    for sheet_key, records in results.items():
        print(f"{sheet_key}: {len(records)} rows")
    print("\nSample Titles (first 3):")
    for sample in results["titles"][:3]:
        print(
            {
                "title_id": sample["title_id"],
                "type": sample["type"],
                "title": sample["title"],
                "language": sample["language"],
                "release_year": sample["release_year"],
                "certification_in": sample["certification_in"],
                "platform_groups": sample["platform_groups"],
                "free_to_watch": sample["free_to_watch"],
            }
        )
