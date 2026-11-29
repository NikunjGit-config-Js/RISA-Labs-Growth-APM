"""Workbook -> validated, de-duplicated, write-protected SQLite source database.

The workbook is never modified. Each imported workbook becomes its own source
database, so an evaluator can load a changed copy and switch back at any time.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from pathlib import Path

import pandas as pd

from src import config
from src.ingestion.schema import ENUMS, RELATIONSHIPS, SHEETS


class WorkbookError(ValueError):
    """Raised when a workbook does not satisfy the source contract."""


def file_hash(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _is_blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or (not isinstance(v, str) and pd.isna(v))


def _to_ist(series: pd.Series) -> pd.Series:
    """Excel dates are typed and naive-IST; CSV-style text may carry +05:30."""
    def one(v):
        if _is_blank(v):
            return pd.NaT
        t = pd.to_datetime(v, errors="coerce")
        if t is not pd.NaT and t.tzinfo is not None:
            t = t.tz_convert(config.TZ).tz_localize(None)
        return t

    if pd.api.types.is_datetime64_any_dtype(series):
        return series.dt.tz_convert(config.TZ).dt.tz_localize(None) if series.dt.tz is not None else series
    return pd.Series([one(v) for v in series], index=series.index, dtype="datetime64[ns]")


def _coerce(df: pd.DataFrame, cols: dict, sheet: str, issues: list) -> pd.DataFrame:
    out = {}
    for c, kind in cols.items():
        s = df[c]
        blank = s.map(_is_blank)
        if kind in ("datetime", "date"):
            t = _to_ist(s)
            bad = int((t.isna() & ~blank).sum())
            if bad:
                issues.append(f"{sheet}.{c}: {bad} unreadable date values set to NULL")
            fmt = "%Y-%m-%d" if kind == "date" else "%Y-%m-%d %H:%M:%S"
            out[c] = [None if pd.isna(v) else v.strftime(fmt) for v in t]
        elif kind == "int":
            n = pd.to_numeric(s, errors="coerce")
            bad = int((n.isna() & ~blank).sum())
            if bad:
                issues.append(f"{sheet}.{c}: {bad} non-numeric values set to NULL")
            out[c] = [None if pd.isna(v) else int(round(float(v))) for v in n]
        elif kind == "bool":
            out[c] = [int(str(v).strip().lower() in ("true", "1", "yes")) for v in s]
        else:
            out[c] = [None if b else str(v).strip() for v, b in zip(s, blank)]
    return pd.DataFrame({k: pd.Series(v, dtype=object) for k, v in out.items()})


def read_workbook(path) -> tuple[dict, dict]:
    """Return ({table: clean df}, report). Raises WorkbookError on contract breaks."""
    try:
        sheets = pd.read_excel(path, sheet_name=None)
    except Exception as exc:
        raise WorkbookError(f"Could not read this file as an Excel workbook ({type(exc).__name__}).") from exc
    missing = [s for s in SHEETS if s not in sheets]
    if missing:
        raise WorkbookError(f"Workbook is missing sheet(s): {', '.join(missing)}")
    tables: dict = {}
    report: dict = {"sheets": {}, "issues": [], "conflicts": [], "relationships": [],
                    "file_sha256": file_hash(path)}
    for sheet, (table, pk, cols) in SHEETS.items():
        raw = sheets[sheet].dropna(how="all")
        lost = [c for c in cols if c not in raw.columns]
        if lost:
            raise WorkbookError(f"Sheet '{sheet}' is missing column(s): {', '.join(lost)}")
        df = _coerce(raw, cols, sheet, report["issues"])
        n_raw, exact = len(df), int(df.duplicated().sum())
        df = df.drop_duplicates()
        n_conflict = 0
        if pk:
            n_null = int(df[pk].isna().sum())
            if n_null:
                report["issues"].append(f"{sheet}: {n_null} rows without {pk} rejected")
                df = df[df[pk].notna()]
            conflicts = df[df[pk].duplicated(keep=False)]
            n_conflict = len(conflicts)
            # Same ID, different content: keep the first, but record it for a human to resolve.
            for rid, g in conflicts.groupby(pk):
                diff = [c for c in cols if g[c].nunique(dropna=False) > 1]
                report["conflicts"].append({"table": table, "id": rid, "variants": len(g), "differs_in": diff})
            df = df.drop_duplicates(subset=pk, keep="first")
        report["sheets"][table] = {
            "sheet": sheet, "raw_rows": n_raw, "exact_duplicate_rows": exact,
            "conflicting_id_rows": n_conflict, "clean_rows": len(df), "primary_key": pk,
            "unique_ids": int(df[pk].nunique()) if pk else None,
            "nulls": {c: int(v) for c, v in df.isna().sum().items() if v},
            "date_ranges": {c: [df[c].dropna().min(), df[c].dropna().max()] for c, k in cols.items()
                            if k in ("datetime", "date") and df[c].notna().any()},
        }
        for (t, c), allowed in ENUMS.items():
            if t == table:
                bad = set(df[c].dropna()) - allowed
                if bad:
                    report["issues"].append(f"{sheet}.{c}: unexpected values {sorted(bad)}")
        tables[table] = df.reset_index(drop=True)
    for ct, cc, pt, pc in RELATIONSHIPS:
        child = tables[ct][cc].dropna()
        orphans = int((~child.isin(set(tables[pt][pc]))).sum())
        report["relationships"].append({"child": f"{ct}.{cc}", "parent": f"{pt}.{pc}",
                                        "rows": len(child), "orphans": orphans})
        if orphans:
            report["issues"].append(f"{ct}.{cc}: {orphans} value(s) not found in {pt}.{pc}")
    p = tables["people"]
    report["shared_display_names"] = int((p.groupby("person_name").person_id.nunique() > 1).sum())
    report["person_types"] = {k: int(v) for k, v in p.person_type.value_counts().items()}
    return tables, report


INDEXES = {
    "ix_hist": "registration_history(registration_id, effective_at)",
    "ix_reg_person": "registrations(person_id)",
    "ix_reg_campaign": "registrations(campaign_id)",
    "ix_chk_person": "checkins(person_id)",
    "ix_people_campaign": "people(first_campaign_id)",
    "ix_daily": "daily_marketing(campaign_id, activity_date)",
    "ix_int_campaign": "interactions(campaign_id, event_type)",
    "ix_int_person": "interactions(person_id)",
}


def build_source_db(xlsx, dataset_id: str, label: str) -> dict:
    tables, report = read_workbook(xlsx)
    try:
        fg = pd.read_excel(xlsx, sheet_name="Field guide").fillna("").astype(str).to_dict("records")
    except Exception:
        fg = []
    config.PROCESSED.mkdir(parents=True, exist_ok=True)
    final = config.source_db_path(dataset_id)
    tmp = final.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    try:
        for table, pk, cols in SHEETS.values():
            kinds = {"int": "INTEGER", "bool": "INTEGER"}
            spec = ", ".join(f"{c} {kinds.get(k, 'TEXT')}" + (" PRIMARY KEY" if c == pk else "")
                             for c, k in cols.items())
            con.execute(f"CREATE TABLE {table} ({spec})")
            con.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * len(cols))})",
                            tables[table][list(cols)].itertuples(index=False, name=None))
        for name, spec in INDEXES.items():
            con.execute(f"CREATE INDEX {name} ON {spec}")
        con.execute("CREATE TABLE load_meta (k TEXT PRIMARY KEY, v TEXT)")
        con.executemany("INSERT INTO load_meta VALUES (?,?)",
                        [("dataset_id", dataset_id), ("label", label), ("report", json.dumps(report)),
                         ("field_guide", json.dumps(fg))])
        # Defence in depth: the app opens this file read-only AND every table refuses writes.
        for table, _, _ in SHEETS.values():
            for op in ("INSERT", "UPDATE", "DELETE"):
                con.execute(f"CREATE TRIGGER lock_{table}_{op.lower()} BEFORE {op} ON {table} "
                            "BEGIN SELECT RAISE(ABORT, 'source records are immutable'); END")
        con.commit()
    finally:
        con.close()
    os.replace(tmp, final)
    return report


def _meta(dataset_id: str, key: str):
    con = sqlite3.connect(f"file:{config.source_db_path(dataset_id).as_posix()}?mode=ro", uri=True)
    try:
        return json.loads(con.execute("SELECT v FROM load_meta WHERE k=?", (key,)).fetchone()[0])
    finally:
        con.close()


def load_report(dataset_id: str) -> dict:
    return _meta(dataset_id, "report")


def field_guide(dataset_id: str) -> list[dict]:
    return _meta(dataset_id, "field_guide")


def ensure_original() -> None:
    """Build the original source database once; rebuild if the workbook hash differs."""
    if config.source_db_path("original").exists():
        try:
            if load_report("original")["file_sha256"] == file_hash(config.base_workbook()):
                return
        except Exception:
            pass
    build_source_db(config.base_workbook(), "original", config.base_label())
