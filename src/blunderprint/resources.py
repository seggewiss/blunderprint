"""The player's books, workbooks, courses and software: listed in the Plan tab, read by the coach."""
from __future__ import annotations

import sqlite3

KINDS = ["Book", "Workbook", "Course", "Video", "Software", "Other"]
STATUSES = ["Not started", "Working on it", "Paused", "Finished", "Not for now"]
NOT_FOR_NOW = "Not for now"  # the player doesn't want it in the plan
COLUMNS = ("title", "author", "kind", "status", "progress")


def all_rows(con: sqlite3.Connection) -> list[sqlite3.Row]:
    return con.execute("SELECT * FROM resources ORDER BY sort, id").fetchall()


def add(con: sqlite3.Connection, title: str, author: str = "", kind: str = "Book", status: str = "Not started",
        progress: str = "") -> int:
    title = " ".join(title.split())
    if not title:
        raise ValueError("A resource needs a title.")
    sort = con.execute("SELECT COALESCE(MAX(sort), 0) + 1 FROM resources").fetchone()[0]
    cur = con.execute("INSERT INTO resources(sort, title, author, kind, status, progress) VALUES (?,?,?,?,?,?)",
                      (sort, title, author.strip(), kind if kind in KINDS else "Other",
                       status if status in STATUSES else "Not started", progress.strip()))
    con.commit()
    return cur.lastrowid or 0


def update(con: sqlite3.Connection, resource_id: int, column: str, value: str) -> None:
    if column not in COLUMNS:
        raise ValueError(f"Unknown column '{column}'.")
    value = value.strip()
    if column == "title" and not value:
        raise ValueError("A resource needs a title.")
    if (column == "kind" and value not in KINDS) or (column == "status" and value not in STATUSES):
        raise ValueError(f"'{value}' isn't a valid {column}.")
    con.execute(f"UPDATE resources SET {column}=? WHERE id=?", (value, resource_id))
    con.commit()


def delete(con: sqlite3.Connection, resource_ids: list[int]) -> None:
    con.executemany("DELETE FROM resources WHERE id=?", [(i,) for i in resource_ids])
    con.commit()


def describe(r: sqlite3.Row) -> str:
    """One line for the coach."""
    status = ("NOT FOR NOW: the player doesn't want to work with it; don't put it in the plan or recommend it"
              if r["status"] == NOT_FOR_NOW else r["status"].lower())
    line = f"{r['title']}" + (f" by {r['author']}" if r["author"] else "") + f" ({r['kind'].lower()}): {status}"
    return line + (f"; where they are / notes: {r['progress']}" if r["progress"] else "")
