"""DataFrame -> JSON-ready Python objects. NaN becomes None (JSON null):
an empty value means "undefined or unknown", never 0."""

import math

import numpy as np
import pandas as pd


def clean_value(value):
    if value is None:
        return None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return None if math.isnan(value) else float(value)
    if isinstance(value, np.bool_):
        return bool(value)
    if value is pd.NaT:
        return None
    return value


def records(frame: pd.DataFrame, columns: list[str] | None = None) -> list[dict]:
    if frame is None or frame.empty:
        return []
    if columns is not None:
        frame = frame[[c for c in columns if c in frame.columns]]
    return [{k: clean_value(v) for k, v in row.items()} for row in frame.to_dict("records")]


def record(mapping: dict) -> dict:
    return {k: clean_value(v) for k, v in mapping.items()}


def page(items: list[dict], total: int, limit: int | None = None, offset: int | None = None) -> dict:
    body = {"items": items, "total": int(total)}
    if limit is not None:
        body.update(limit=limit, offset=offset)
    return body
