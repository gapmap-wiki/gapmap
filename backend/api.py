from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
import sqlite3
import os
import time
import array
import bisect
import threading

DB_PATH = os.path.join(os.path.dirname(__file__), 'data', 'gapmap.db')

app = FastAPI(title="GapMap API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_CACHE_TTL = 7200
_lang_cache = {"ts": 0, "langs": None}
_wiki_arrays = {}
_results_cache = {}
_wiki_lock = threading.Lock()

_item_qids = None
_item_langs = None
_items_loaded = False
_startup_done = False

# Minimum sitelinks to load into memory (saves huge RAM)
MIN_SITELINKS_LOAD = 5

NS_PREFIXES = [
    'Module:', 'Template:', 'Category:', 'Wikipedia:', 'Portal:',
    'MediaWiki:', 'Draft:', 'File:', 'Help:', 'User:', 'Talk:', 'Book:',
]


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA cache_size = -50000")  # 50MB instead of 200MB
    conn.execute("PRAGMA mmap_size = 100000000")  # 100MB instead of 500MB
    conn.row_factory = sqlite3.Row
    return conn


def load_items(conn):
    global _item_qids, _item_langs, _items_loaded
    if _items_loaded:
        return
    print(f"[startup] Loading items with num_sitelinks >= {MIN_SITELINKS_LOAD}...")
    t0 = time.time()
    rows = conn.execute(
        "SELECT qid, num_sitelinks FROM items WHERE num_sitelinks >= ? ORDER BY num_sitelinks DESC",
        (MIN_SITELINKS_LOAD,)
    ).fetchall()
    qids = array.array('I')
    langs = array.array('H')
    for r in rows:
        qids.append(int(r[0][1:]))
        langs.append(min(r[1], 65535))
    _item_qids = qids
    _item_langs = langs
    _items_loaded = True
    print(f"[startup] Loaded {len(qids)} items in {time.time()-t0:.1f}s (filtered >= {MIN_SITELINKS_LOAD} sitelinks)")


def get_wiki_array(conn, wiki):
    now = time.time()
    if wiki in _wiki_arrays:
        ts, arr = _wiki_arrays[wiki]
        if now - ts < _CACHE_TTL:
            return arr
    with _wiki_lock:
        # Double check after acquiring lock
        if wiki in _wiki_arrays:
            ts, arr = _wiki_arrays[wiki]
            if now - ts < _CACHE_TTL:
                return arr
        print(f"[load] Loading wiki array: {wiki}...")
        t0 = time.time()
        rows = conn.execute("SELECT qid FROM sitelinks WHERE wiki = ?", (wiki,)).fetchall()
        ints = sorted(int(r[0][1:]) for r in rows)
        arr = array.array('I', ints)
        _wiki_arrays[wiki] = (now, arr)
        print(f"[load] Loaded {wiki}: {len(arr)} entries in {time.time()-t0:.1f}s")
        return arr


def in_array(arr, val):
    idx = bisect.bisect_left(arr, val)
    return idx < len(arr) and arr[idx] == val


def _background_warmup():
    global _startup_done
    try:
        conn = get_db()
        load_items(conn)
        # Only pre-load 3 most common wikis to save RAM
        for wiki in ['enwiki', 'dewiki', 'frwiki']:
            try:
                get_wiki_array(conn, wiki)
            except Exception as e:
                print(f"[startup] Warning: {wiki}: {e}")
        conn.close()
        _startup_done = True
        print("[startup] Background warmup complete!")
    except Exception as e:
        print(f"[startup] Error: {e}")
        _startup_done = True


@app.on_event("startup")
def startup_event():
    t = threading.Thread(target=_background_warmup, daemon=True)
    t.start()


@app.get("/candidates")
def list_candidates(
    source: str = Query(default="en"),
    target: str = Query(default="it"),
    limit: int = Query(default=20, le=100),
    offset: int = Query(default=0),
    min_langs: int = Query(default=10),
    exclude_ns: bool = Query(default=True),
):
    source_wiki = f"{source}wiki"
    target_wiki = f"{target}wiki"

    # Enforce minimum to match our memory filter
    if min_langs < MIN_SITELINKS_LOAD:
        min_langs = MIN_SITELINKS_LOAD

    conn = get_db()

    has_sitelinks = conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE name='sitelinks'"
    ).fetchone()[0]

    if has_sitelinks and conn.execute("SELECT COUNT(*) FROM sitelinks LIMIT 1").fetchone()[0] > 0:
        # Check results cache
        cache_key = (source_wiki, target_wiki, min_langs, exclude_ns)
        now = time.time()
        if cache_key in _results_cache:
            ts, cached = _results_cache[cache_key]
            if now - ts < _CACHE_TTL:
                conn.close()
                page = cached[offset:offset+limit]
                return {
                    "source": source, "target": target, "total": len(cached),
                    "limit": limit, "offset": offset, "results": page
                }

        # Load data structures
        load_items(conn)
        source_arr = get_wiki_array(conn, source_wiki)
        target_arr = get_wiki_array(conn, target_wiki)

        # Fast iteration over compact arrays
        gap_qids = []
        n = len(_item_qids)
        for i in range(n):
            num_langs = _item_langs[i]
            if num_langs < min_langs:
                break
            qid_int = _item_qids[i]
            if not in_array(source_arr, qid_int):
                continue
            if in_array(target_arr, qid_int):
                continue
            gap_qids.append((f"Q{qid_int}", num_langs))
            if len(gap_qids) >= 500:
                break

        # Fetch titles
        titles = {}
        if gap_qids:
            qid_strs = [r[0] for r in gap_qids]
            for i in range(0, len(qid_strs), 100):
                batch = qid_strs[i:i+100]
                placeholders = ','.join(['?'] * len(batch))
                title_rows = conn.execute(
                    f"SELECT qid, title FROM sitelinks WHERE wiki = ? AND qid IN ({placeholders})",
                    [source_wiki] + batch
                ).fetchall()
                for r in title_rows:
                    titles[r[0]] = r[1]

        conn.close()

        # Build final results
        all_results = []
        for qid_str, num_langs in gap_qids:
            title = titles.get(qid_str, "")
            if exclude_ns and any(title.startswith(p) for p in NS_PREFIXES):
                continue
            all_results.append({"qid": qid_str, "title": title, "num_langs": num_langs})

        # Cache results (limit cache size to prevent memory growth)
        if len(_results_cache) > 50:
            # Remove oldest entries
            oldest_keys = sorted(_results_cache.keys(), key=lambda k: _results_cache[k][0])[:25]
            for k in oldest_keys:
                del _results_cache[k]
        _results_cache[cache_key] = (now, all_results)

        page = all_results[offset:offset+limit]
        return {
            "source": source, "target": target, "total": len(all_results),
            "limit": limit, "offset": offset, "results": page
        }
    else:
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
            "source": source, "target": target, "total": total,
            "limit": limit, "offset": offset, "results": [dict(r) for r in rows]
        }


@app.get("/stats")
def stats():
    conn = get_db()
    has_items = conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE name='items'"
    ).fetchone()[0]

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
    now = time.time()
    if _lang_cache["langs"] and now - _lang_cache["ts"] < _CACHE_TTL:
        return {"languages": _lang_cache["langs"]}

    conn = get_db()
    has_sitelinks = conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE name='sitelinks'"
    ).fetchone()[0]

    if has_sitelinks:
        rows = conn.execute("SELECT DISTINCT wiki FROM sitelinks ORDER BY wiki").fetchall()
        langs = [r[0].replace('wiki', '') for r in rows]
    else:
        langs = ["en", "it"]

    conn.close()
    _lang_cache["langs"] = langs
    _lang_cache["ts"] = now
    return {"languages": langs}


@app.get("/status")
def pipeline_status():
    conn = get_db()
    has_status = conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='pipeline_status'"
    ).fetchone()[0]

    if has_status:
        row = conn.execute(
            "SELECT state, message, error, progress_bytes, total_bytes, last_completed "
            "FROM pipeline_status WHERE id = 1"
        ).fetchone()
        conn.close()
        if row:
            return dict(row)

    conn.close()
    return {
        "state": "idle",
        "message": None,
        "error": None,
        "progress_bytes": 0,
        "total_bytes": 0,
        "last_completed": None
    }
