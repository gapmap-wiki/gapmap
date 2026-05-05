from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), 'data', 'gapmap.db')

app = FastAPI(title="GapMap API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


@app.get("/candidates")
def list_candidates(
    source: str = Query(default="en"),
    target: str = Query(default="it"),
    limit: int = Query(default=20, le=100),
    offset: int = Query(default=0),
    min_langs: int = Query(default=10),
):
    source_wiki = f"{source}wiki"
    target_wiki = f"{target}wiki"

    conn = get_db()

    # Check if we have sitelinks data (new system)
    has_sitelinks = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='sitelinks'").fetchone()[0]

    if has_sitelinks and conn.execute("SELECT COUNT(*) FROM sitelinks LIMIT 1").fetchone()[0] > 0:
        # New system: query from sitelinks table
        query = """
            SELECT s.qid, s.title, i.num_sitelinks as num_langs
            FROM sitelinks s
            JOIN items i ON s.qid = i.qid
            WHERE s.wiki = ?
            AND i.num_sitelinks >= ?
            AND NOT EXISTS (
                SELECT 1 FROM sitelinks s2 WHERE s2.qid = s.qid AND s2.wiki = ?
            )
            ORDER BY i.num_sitelinks DESC
            LIMIT ? OFFSET ?
        """
        rows = conn.execute(query, (source_wiki, min_langs, target_wiki, limit, offset)).fetchall()

        count_query = """
            SELECT COUNT(*)
            FROM sitelinks s
            JOIN items i ON s.qid = i.qid
            WHERE s.wiki = ?
            AND i.num_sitelinks >= ?
            AND NOT EXISTS (
                SELECT 1 FROM sitelinks s2 WHERE s2.qid = s.qid AND s2.wiki = ?
            )
        """
        total = conn.execute(count_query, (source_wiki, min_langs, target_wiki)).fetchone()[0]

        conn.close()
        return {
            "source": source,
            "target": target,
            "total": total,
            "limit": limit,
            "offset": offset,
            "results": [{"qid": r["qid"], "title_en": r["title"], "num_langs": r["num_langs"]} for r in rows]
        }
    else:
        # Fallback: old candidates table (EN→IT only)
        rows = conn.execute(
            "SELECT qid, title_en, num_langs FROM candidates WHERE num_langs >= ? ORDER BY num_langs DESC LIMIT ? OFFSET ?",
            (min_langs, limit, offset)
        ).fetchall()
        total = conn.execute(
            "SELECT COUNT(*) FROM candidates WHERE num_langs >= ?",
            (min_langs,)
        ).fetchone()[0]
        conn.close()
        return {
            "source": source,
            "target": target,
            "total": total,
            "limit": limit,
            "offset": offset,
            "results": [dict(r) for r in rows]
        }


@app.get("/stats")
def stats():
    conn = get_db()

    has_items = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='items'").fetchone()[0]

    if has_items and conn.execute("SELECT COUNT(*) FROM items LIMIT 1").fetchone()[0] > 0:
        total = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        avg_langs = conn.execute("SELECT AVG(num_sitelinks) FROM items").fetchone()[0]
        max_langs = conn.execute("SELECT MAX(num_sitelinks) FROM items").fetchone()[0]
    else:
        total = conn.execute("SELECT COUNT(*) FROM candidates").fetchone()[0]
        avg_langs = conn.execute("SELECT AVG(num_langs) FROM candidates").fetchone()[0]
        max_langs = conn.execute("SELECT MAX(num_langs) FROM candidates").fetchone()[0]

    conn.close()
    return {
        "total_candidates": total,
        "avg_langs": round(avg_langs, 1) if avg_langs else 0,
        "max_langs": max_langs or 0,
    }


@app.get("/languages")
def languages():
    """List available language pairs"""
    conn = get_db()
    has_sitelinks = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='sitelinks'").fetchone()[0]

    if has_sitelinks:
        rows = conn.execute("SELECT DISTINCT wiki FROM sitelinks ORDER BY wiki").fetchall()
        langs = [r[0].replace('wiki', '') for r in rows]
    else:
        langs = ["en", "it"]

    conn.close()
    return {"languages": langs}
