"""Constrained read-only SQL for the copilot.

Four independent barriers: the file is opened mode=ro, the statement is parsed
and must be one SELECT, a SQLite authorizer allows only approved views, and a
progress handler stops runaway queries. Results are capped.
"""
from __future__ import annotations

import re
import sqlite3

import sqlglot
from sqlglot import exp

from src.database import db

MAX_ROWS = 50
MAX_STEPS = 400  # progress callbacks of 20k VM steps
ALLOWED = set(db.VIEWS) | set(db.APP_TABLES_FOR_AI)
BLOCKED_FUNCTIONS = {"load_extension", "readfile", "writefile", "edit", "fts3_tokenizer", "randomblob", "zeroblob"}


class UnsafeSQL(ValueError):
    pass


def validate(sql: str) -> str:
    sql = (sql or "").strip().rstrip(";").strip()
    if not sql:
        raise UnsafeSQL("Empty query")
    if len(sql) > 4000:
        raise UnsafeSQL("Query is too long")
    try:
        parsed = sqlglot.parse(sql, read="sqlite")
    except Exception as exc:
        raise UnsafeSQL(f"Could not parse the query: {str(exc)[:160]}") from None
    if len(parsed) != 1 or parsed[0] is None:
        raise UnsafeSQL("Only one statement is allowed")
    tree = parsed[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.Except, exp.Intersect, exp.With)):
        raise UnsafeSQL("Only SELECT queries are allowed")
    for bad in (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command, exp.Pragma, exp.Attach, exp.Detach):
        if tree.find(bad):
            raise UnsafeSQL("Only SELECT queries are allowed")
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for t in tree.find_all(exp.Table):
        name = t.name.lower()
        if t.db and t.db.lower() not in ("temp",):
            raise UnsafeSQL(f"Schema-qualified access to '{t.db}.{t.name}' is not allowed. Use the approved views.")
        if name not in ALLOWED and name not in ctes:
            raise UnsafeSQL(f"Table '{t.name}' is not available. Approved: {', '.join(sorted(ALLOWED))}")
    return sql


def _authorizer(action, a1, a2, dbname, view):
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION:
        return sqlite3.SQLITE_DENY if (a2 or "").lower() in BLOCKED_FUNCTIONS else sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ:
        if view in db.VIEWS:          # base table reached through an approved, date-filtered view
            return sqlite3.SQLITE_OK
        if dbname in (None, "") or a1 == "" or a1 is None:
            return sqlite3.SQLITE_OK  # columns of sub-queries and CTEs
        if a1 in db.VIEWS and dbname == "temp":
            return sqlite3.SQLITE_OK
        if a1 in db.APP_TABLES_FOR_AI and dbname == "main":
            return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def run(sql: str, as_of: str, limit: int = MAX_ROWS) -> dict:
    sql = validate(sql)
    with db.snapshot(as_of) as con:
        steps = {"n": 0}

        def tick():
            steps["n"] += 1
            return 1 if steps["n"] > MAX_STEPS else 0
        con.set_progress_handler(tick, 20000)
        con.set_authorizer(_authorizer)
        try:
            cur = con.execute(sql)
            data = cur.fetchmany(limit + 1)
            cols = [c[0] for c in cur.description or []]
        except sqlite3.DatabaseError as exc:
            msg = re.sub(r"\s+", " ", str(exc))
            if "prohibited" in msg or "not authorized" in msg:
                raise UnsafeSQL("The query touches data outside the approved views") from None
            if "interrupted" in msg:
                raise UnsafeSQL("The query took too long and was stopped. Add filters or aggregate.") from None
            raise UnsafeSQL(f"SQL error: {msg[:200]}") from None
        finally:
            con.set_authorizer(None)
            con.set_progress_handler(None, 0)
    return {"sql": sql, "columns": cols, "rows": [dict(zip(cols, tuple(r))) for r in data[:limit]],
            "row_count": min(len(data), limit), "truncated": len(data) > limit}


def schema() -> dict:
    """Approved views with their columns, for the model to write queries against."""
    out = {}
    with db.snapshot() as con:
        for name, desc in {**db.VIEWS, **db.APP_TABLES_FOR_AI}.items():
            cols = [c[0] for c in con.execute(f"SELECT * FROM {name} LIMIT 0").description]
            out[name] = {"description": desc, "columns": cols}
    return out
