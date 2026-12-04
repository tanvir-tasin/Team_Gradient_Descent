"""Reading upload and data-pack files into rows or documents."""

import csv
import io
import json
from pathlib import Path
from typing import Any


class FileFormatError(ValueError):
    pass


def decode(payload: bytes) -> str:
    try:
        return payload.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise FileFormatError("File is not valid UTF-8.") from exc


def csv_rows(text: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise FileFormatError("CSV file has no header row.")
    rows = []
    for row in reader:
        # Extra cells beyond the header land under the None key; drop them.
        rows.append({k: v for k, v in row.items() if k is not None})
    return rows


def json_document(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise FileFormatError(f"Invalid JSON: {exc.msg} at line {exc.lineno}.") from exc


def rows_from_bytes(payload: bytes, filename: str) -> list[dict[str, Any]]:
    """Rows from a CSV file, or from a JSON array (or single object)."""
    text = decode(payload)
    if filename.lower().endswith(".json"):
        document = json_document(text)
        return document if isinstance(document, list) else [document]
    return csv_rows(text)


def read_rows(path: Path) -> list[dict[str, Any]]:
    return rows_from_bytes(path.read_bytes(), path.name)


def read_document(path: Path) -> Any:
    return json_document(decode(path.read_bytes()))
