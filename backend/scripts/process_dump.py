import gzip
import re
import sqlite3
import os
import time
from datetime import datetime, timezone

DUMP_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'wb_items_per_site.sql.gz')
DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'gapmap.db')

# Solo le wiki che ci interessano (le principali Wikipedia)
TARGET_WIKIS = {
    'enwiki', 'itwiki', 'dewiki', 'frwiki', 'eswiki', 'ruwiki', 'jawiki',
    'zhwiki', 'ptwiki', 'arwiki', 'nlwiki', 'plwiki', 'ukwiki', 'hewiki',
    'svwiki', 'kowiki', 'fiwiki', 'dawiki', 'nowiki', 'trwiki', 'idwiki',
    'huwiki', 'cswiki', 'rowiki', 'thwiki', 'viwiki', 'elwiki', 'bgwiki',
    'skwiki', 'hrwiki', 'srwiki', 'slwiki', 'etwiki', 'lvwiki', 'ltwiki',
    'hiwiki', 'bnwiki', 'tawiki', 'tewiki', 'mlwiki', 'kawiki', 'hywiki',
    'azwiki', 'uzwiki', 'kkwiki', 'mswiki', 'cawiki', 'euwiki', 'glwiki',
    'afwiki', 'bswiki', 'sqwiki', 'iswiki', 'mkwiki', 'bewiki', 'nnwiki',
}

# Regex: formato è (item_id, page_id, 'wiki', 'title')
INSERT_RE = re.compile(r"\(\d+,(\d+),'([^']+)','([^']*)'")


def set_pipeline_status(conn, state, message=None, error=None, progress_bytes=0, total_bytes=0, last_completed=None):
    """Aggiorna lo stato della pipeline nel DB."""
    conn.execute("""
        INSERT OR REPLACE INTO pipeline_status (id, state, message, error, progress_bytes, total_bytes, last_completed)
        VALUES (1, ?, ?, ?, ?, ?, ?)
    """, (state, message, error, progress_bytes, total_bytes, last_completed))
    conn.commit()


def process_dump():
    print(f"=== Processing Wikidata sitelinks dump ===")
    print(f"File: {DUMP_PATH}")
    print(f"Tracking {len(TARGET_WIKIS)} wikis\n")

    if not os.path.exists(DUMP_PATH):
        print("ERRORE: dump non trovato! Scaricalo prima.")
        return

    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=OFF")
    conn.execute("PRAGMA cache_size=-500000")  # 500MB cache
    c = conn.cursor()

    # Crea tabella pipeline_status se non esiste
    c.execute("""
        CREATE TABLE IF NOT EXISTS pipeline_status (
            id INTEGER PRIMARY KEY,
            state TEXT DEFAULT 'idle',
            message TEXT,
            error TEXT,
            progress_bytes INTEGER DEFAULT 0,
            total_bytes INTEGER DEFAULT 0,
            last_completed TEXT
        )
    """)
    conn.commit()

    # Dimensione file per tracking progresso
    file_size = os.path.getsize(DUMP_PATH)

    try:
        # Stato: processing
        set_pipeline_status(conn, 'processing', message='Cleaning tables...', total_bytes=file_size)

        # Pulisci tabelle
        c.execute("DELETE FROM sitelinks")
        c.execute("DELETE FROM items")
        conn.commit()

        start = time.time()
        total_rows = 0
        saved_rows = 0
        batch = []
        bytes_read = 0

        set_pipeline_status(conn, 'processing', message='Parsing dump...', total_bytes=file_size)
        print("Parsing dump (può richiedere 5-15 minuti)...")

        with gzip.open(DUMP_PATH, 'rt', encoding='utf-8', errors='replace') as f:
            for line_num, line in enumerate(f, 1):
                bytes_read += len(line.encode('utf-8'))

                if not line.startswith('INSERT INTO'):
                    continue

                matches = INSERT_RE.findall(line)
                for item_id, site_id, page_name in matches:
                    total_rows += 1

                    if site_id not in TARGET_WIKIS:
                        continue

                    # Skip non-articoli
                    if page_name.startswith(('Template:', 'Module:', 'Category:', 'Help:',
                                             'Wikipedia:', 'Portal:', 'MediaWiki:', 'Draft:',
                                             'User:', 'Talk:', 'File:', 'Book:')):
                        continue

                    qid = f"Q{item_id}"
                    batch.append((qid, site_id, page_name))
                    saved_rows += 1

                    # Salva in batch
                    if len(batch) >= 50000:
                        c.executemany("INSERT OR IGNORE INTO sitelinks (qid, wiki, title) VALUES (?, ?, ?)", batch)
                        conn.commit()
                        elapsed = time.time() - start
                        rate = total_rows / elapsed if elapsed > 0 else 0
                        print(f"  {total_rows:,} righe lette, {saved_rows:,} salvate, {rate:.0f} righe/s")

                        # Aggiorna stato ogni batch
                        set_pipeline_status(
                            conn, 'processing',
                            message=f'Parsed {saved_rows:,} sitelinks...',
                            progress_bytes=bytes_read,
                            total_bytes=file_size
                        )
                        batch = []

        # Salva ultimo batch
        if batch:
            c.executemany("INSERT OR IGNORE INTO sitelinks (qid, wiki, title) VALUES (?, ?, ?)", batch)
            conn.commit()

        # Calcola conteggi via SQL
        set_pipeline_status(conn, 'processing', message='Computing sitelink counts...', progress_bytes=file_size, total_bytes=file_size)
        print("\nCalcolo conteggi sitelinks via SQL...")
        c.execute("INSERT OR REPLACE INTO items (qid, num_sitelinks) SELECT qid, COUNT(*) FROM sitelinks GROUP BY qid")
        conn.commit()

        item_count = c.execute("SELECT COUNT(*) FROM items").fetchone()[0]

        elapsed = time.time() - start
        print(f"\n=== COMPLETATO in {elapsed:.0f}s ===")
        print(f"Righe totali nel dump: {total_rows:,}")
        print(f"Sitelinks salvati: {saved_rows:,}")
        print(f"Items unici: {item_count:,}")

        # Stato: completato
        now = datetime.now(timezone.utc).isoformat()
        set_pipeline_status(conn, 'idle', message='Done', last_completed=now, progress_bytes=file_size, total_bytes=file_size)

    except Exception as e:
        print(f"\nERRORE: {e}")
        set_pipeline_status(conn, 'error', error=str(e))
        raise
    finally:
        conn.close()


if __name__ == '__main__':
    process_dump()