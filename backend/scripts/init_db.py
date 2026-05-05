import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'gapmap.db')

def init():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    c.execute('''
        CREATE TABLE IF NOT EXISTS candidates (
            qid TEXT PRIMARY KEY,
            title_en TEXT NOT NULL,
            num_langs INTEGER DEFAULT 0,
            category TEXT DEFAULT NULL,
            fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS pageviews (
            qid TEXT PRIMARY KEY,
            avg_monthly INTEGER DEFAULT 0,
            last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (qid) REFERENCES candidates(qid)
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS metrics (
            qid TEXT PRIMARY KEY,
            incoming_links INTEGER DEFAULT 0,
            length_bytes INTEGER DEFAULT 0,
            last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (qid) REFERENCES candidates(qid)
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS rankings (
            qid TEXT PRIMARY KEY,
            title_en TEXT NOT NULL,
            score REAL DEFAULT 0,
            score_traffic REAL DEFAULT 0,
            score_langs REAL DEFAULT 0,
            score_links REAL DEFAULT 0,
            score_quality REAL DEFAULT 0,
            last_computed TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (qid) REFERENCES candidates(qid)
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS run_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            step TEXT NOT NULL,
            started_at TIMESTAMP,
            finished_at TIMESTAMP,
            rows_affected INTEGER DEFAULT 0,
            status TEXT DEFAULT 'running'
        )
    ''')

    conn.commit()
    conn.close()
    print(f"Database creato: {DB_PATH}")

if __name__ == '__main__':
    init()
