"""
Dataset access for the Digital Analysis Lab — safe loading, validation,
profiling and cleaning (Pandas).

Safety: dataset names are plain file names (letters, digits, '_', '-',
'.csv' or '.json') resolved inside data/datasets/ only. Absolute paths,
'..', sub-folders, symlinks out of the folder, other extensions and
oversized files are refused.

Determinism: CSVs are read as text and every conversion is explicit,
so results do not depend on pandas' type inference or version.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

import numpy as np
import pandas as pd

import config

NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]*\.(csv|json)$")
MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 100_000
COLUMN_TYPES = ("id", "datetime", "category", "text", "number", "ip", "date")
DEFAULT_FORMATS = ("%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d")


class DatasetError(ValueError):
    """Unsafe, missing or invalid dataset."""


# ---------------------------------------------------------------------------- loading
def resolve_dataset_path(name: Any, base: Optional[Path] = None) -> Path:
    base_dir = (base or config.DATASETS_DIR).resolve()
    if not isinstance(name, str) or not NAME_PATTERN.match(name):
        raise DatasetError(f"Unsafe dataset name: {name!r}")
    path = (base_dir / name).resolve()
    if path.parent != base_dir:
        raise DatasetError(f"Dataset outside the datasets folder: {name!r}")
    if not path.is_file():
        raise DatasetError(f"Dataset not found: {name}")
    if path.stat().st_size > MAX_BYTES:
        raise DatasetError(f"Dataset too large (> {MAX_BYTES // 1024 // 1024} MB): {name}")
    return path


def read_raw(name: str, base: Optional[Path] = None) -> pd.DataFrame:
    """Read a dataset as text columns; empty cells become missing values."""
    path = resolve_dataset_path(name, base)
    if path.suffix == ".json":
        frame = pd.read_json(path, dtype=False)
        frame = frame.astype(object).where(frame.notna(), None).astype(str).replace({"None": np.nan, "": np.nan})
    else:
        frame = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""], encoding="utf-8")
    if len(frame) > MAX_ROWS:
        raise DatasetError(f"Dataset has more than {MAX_ROWS} rows: {name}")
    return frame


# ---------------------------------------------------------------------------- schema
@dataclass(frozen=True)
class ColumnSpec:
    name: str
    type: str = "text"
    normalize: str = ""                # lower | upper | strip
    missing: Optional[str] = None      # placeholder for missing categorical values
    formats: Tuple[str, ...] = DEFAULT_FORMATS
    required: bool = True
    description: str = ""

    @classmethod
    def from_dict(cls, name: str, d: Mapping[str, Any]) -> "ColumnSpec":
        return cls(name=name, type=str(d.get("type", "text")), normalize=str(d.get("normalize", "")),
                   missing=d.get("missing"), formats=tuple(d.get("formats", DEFAULT_FORMATS)),
                   required=bool(d.get("required", True)), description=str(d.get("description", "")))


@dataclass(frozen=True)
class DatasetSpec:
    dataset_id: str
    file: str
    title: str
    description: str
    kind: str
    columns: Tuple[ColumnSpec, ...]
    id_column: Optional[str]
    time_column: Optional[str]
    requires: Optional[Mapping[str, Any]]
    locked_hint: str
    dedupe: bool = True
    params: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, dataset_id: str, d: Mapping[str, Any]) -> "DatasetSpec":
        cols = tuple(ColumnSpec.from_dict(n, c) for n, c in dict(d.get("columns", {})).items())
        return cls(dataset_id=dataset_id, file=str(d.get("file", "")), title=str(d.get("title", dataset_id)),
                   description=str(d.get("description", "")), kind=str(d.get("kind", "generic")), columns=cols,
                   id_column=d.get("id_column"), time_column=d.get("time_column"), requires=d.get("requires"),
                   locked_hint=str(d.get("locked_hint", "Unlocks when related evidence is discovered.")),
                   dedupe=bool(d.get("dedupe", True)), params=dict(d.get("params", {})))

    def column(self, name: str) -> Optional[ColumnSpec]:
        return next((c for c in self.columns if c.name == name), None)


@dataclass
class ValidationResult:
    ok: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    rows: int = 0


def validate_frame(raw: pd.DataFrame, spec: DatasetSpec) -> ValidationResult:
    """Structural checks against the declared schema (on the raw, uncleaned data)."""
    result = ValidationResult(ok=True, rows=len(raw))
    for col in spec.columns:
        if col.name not in raw.columns:
            if col.required:
                result.errors.append(f"{spec.dataset_id}: missing required column '{col.name}'")
            continue
        if col.type not in COLUMN_TYPES:
            result.errors.append(f"{spec.dataset_id}: column '{col.name}' has unknown type '{col.type}'")
            continue
        values = raw[col.name].dropna()
        if col.type in ("datetime", "date") and len(values):
            parsed = parse_datetime(values, col.formats)
            bad = int(parsed.isna().sum())
            if bad:
                result.warnings.append(f"{spec.dataset_id}: {bad} unparseable value(s) in '{col.name}'")
        if col.type == "number" and len(values):
            bad = int(pd.to_numeric(values.str.replace(",", "", regex=False), errors="coerce").isna().sum())
            if bad:
                result.warnings.append(f"{spec.dataset_id}: {bad} non-numeric value(s) in '{col.name}'")
    extra = [c for c in raw.columns if spec.column(c) is None]
    if extra:
        result.warnings.append(f"{spec.dataset_id}: undeclared column(s) {extra}")
    if spec.id_column and spec.id_column not in raw.columns:
        result.errors.append(f"{spec.dataset_id}: id_column '{spec.id_column}' not in data")
    if spec.time_column and spec.time_column not in raw.columns:
        result.errors.append(f"{spec.dataset_id}: time_column '{spec.time_column}' not in data")
    result.ok = not result.errors
    return result


def parse_datetime(values: pd.Series, formats: Tuple[str, ...] = DEFAULT_FORMATS) -> pd.Series:
    """Try each explicit format in order (deterministic; no format guessing)."""
    text = values.astype(object).where(values.notna(), None)
    out = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns]")
    for fmt in formats:
        missing = out.isna() & text.notna()
        if not missing.any():
            break
        out.loc[missing] = pd.to_datetime(text[missing], format=fmt, errors="coerce")
    return out


# ---------------------------------------------------------------------------- profiling
def missing_values(frame: pd.DataFrame) -> pd.DataFrame:
    counts = frame.isna().sum()
    total = max(len(frame), 1)
    return pd.DataFrame({"column": counts.index, "missing": counts.values.astype(int),
                         "missing_pct": np.round(counts.values * 100.0 / total, 2)})


def duplicate_mask(frame: pd.DataFrame, subset: Optional[List[str]] = None) -> pd.Series:
    """True for every row that repeats an earlier row exactly (or on `subset`)."""
    return frame.duplicated(subset=subset, keep="first")


def profile(frame: pd.DataFrame, spec: Optional[DatasetSpec] = None) -> pd.DataFrame:
    rows = []
    for name in frame.columns:
        series = frame[name]
        col = spec.column(name) if spec else None
        non_null = series.dropna()
        rows.append({
            "column": name, "type": col.type if col else str(series.dtype), "non_null": int(non_null.shape[0]),
            "missing": int(series.isna().sum()), "unique": int(non_null.nunique()),
            "example": str(non_null.iloc[0]) if len(non_null) else "",
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------- cleaning
@dataclass
class CleaningStep:
    step: str
    column: str
    affected: int
    detail: str


@dataclass
class CleaningReport:
    rows_before: int
    rows_after: int
    steps: List[CleaningStep] = field(default_factory=list)

    def add(self, step: str, column: str, affected: int, detail: str) -> None:
        if affected:
            self.steps.append(CleaningStep(step, column, int(affected), detail))


def clean(raw: pd.DataFrame, spec: DatasetSpec) -> Tuple[pd.DataFrame, CleaningReport]:
    """
    Deterministic cleaning pipeline driven by the schema:
      1. trim whitespace in text columns
      2. normalise case (e.g. usernames, results)
      3. parse timestamps (several explicit formats) and numbers
      4. fill declared placeholders for missing categorical values
      5. drop exact duplicate rows (SIEM double-ingest, export glitches)
      6. drop rows whose timestamp cannot be parsed
    The raw frame is never modified.
    """
    frame = raw.copy()
    report = CleaningReport(rows_before=len(raw), rows_after=len(raw))
    for col in spec.columns:
        if col.name not in frame.columns:
            continue
        s = frame[col.name]
        if col.type not in ("number",):
            stripped = s.str.strip()
            report.add("trim", col.name, int(((s != stripped) & s.notna()).sum()), "removed surrounding whitespace")
            s = stripped
        if col.normalize in ("lower", "upper"):
            normed = s.str.lower() if col.normalize == "lower" else s.str.upper()
            report.add("normalise case", col.name, int(((s != normed) & s.notna()).sum()), f"converted to {col.normalize} case")
            s = normed
        frame[col.name] = s
    # Duplicates are judged on the normalised text, before type conversion.
    if spec.dedupe:
        dup = duplicate_mask(frame)
        report.add("drop duplicates", "*", int(dup.sum()), "removed exact duplicate rows")
        frame = frame.loc[~dup]
    for col in spec.columns:
        if col.name not in frame.columns:
            continue
        s = frame[col.name]
        if col.type in ("datetime", "date"):
            alt = s.notna() & ~s.str.match(r"^\d{4}-\d{2}-\d{2}( \d{2}:\d{2}:\d{2})?$", na=False)
            report.add("standardise timestamps", col.name, int(alt.sum()), "converted alternative date formats")
            frame[col.name] = parse_datetime(s, col.formats)
        elif col.type == "number":
            frame[col.name] = pd.to_numeric(s.str.replace(",", "", regex=False), errors="coerce")
        elif col.missing is not None:
            report.add("fill missing", col.name, int(s.isna().sum()), f"filled with '{col.missing}'")
            frame[col.name] = s.fillna(col.missing)
    if spec.time_column and spec.time_column in frame.columns:
        bad = frame[spec.time_column].isna()
        report.add("drop invalid timestamps", spec.time_column, int(bad.sum()), "rows without a usable timestamp")
        frame = frame.loc[~bad]
        frame = frame.sort_values([spec.time_column] + ([spec.id_column] if spec.id_column else []), kind="mergesort")
    frame = frame.reset_index(drop=True)
    report.rows_after = len(frame)
    return frame, report
