#!/bin/bash
cd /home/gapmap/gapmap/backend

echo "=== Pipeline started at $(date) ===" >> /tmp/pipeline.log

# Set status: downloading
sqlite3 data/gapmap.db "CREATE TABLE IF NOT EXISTS pipeline_status (id INTEGER PRIMARY KEY DEFAULT 1, state TEXT DEFAULT 'idle', message TEXT, error TEXT, progress_bytes INTEGER DEFAULT 0, total_bytes INTEGER DEFAULT 0, last_completed TEXT); INSERT OR REPLACE INTO pipeline_status (id, state, message) VALUES (1, 'downloading', 'Downloading dump');" 2>/dev/null

# Download
/bin/bash download_dump.sh >> /tmp/pipeline.log 2>&1
if [ $? -ne 0 ]; then
    echo "Download failed at $(date)" >> /tmp/pipeline.log
    sqlite3 data/gapmap.db "UPDATE pipeline_status SET state='error', error='Download failed' WHERE id=1;" 2>/dev/null
    exit 1
fi

# Set status: processing
sqlite3 data/gapmap.db "UPDATE pipeline_status SET state='processing', message='Processing dump' WHERE id=1;" 2>/dev/null

# Process
/home/gapmap/gapmap/venv/bin/python3 scripts/process_dump.py >> /tmp/pipeline.log 2>&1
if [ $? -ne 0 ]; then
    echo "Processing failed at $(date)" >> /tmp/pipeline.log
    sqlite3 data/gapmap.db "CREATE TABLE IF NOT EXISTS pipeline_status (id INTEGER PRIMARY KEY DEFAULT 1, state TEXT DEFAULT 'idle', message TEXT, error TEXT, progress_bytes INTEGER DEFAULT 0, total_bytes INTEGER DEFAULT 0, last_completed TEXT); INSERT OR REPLACE INTO pipeline_status (id, state, error) VALUES (1, 'error', 'Processing failed');" 2>/dev/null
    exit 1
fi

# Create indexes + pipeline_status + mark complete
sqlite3 data/gapmap.db << 'SQL'
CREATE TABLE IF NOT EXISTS pipeline_status (
    id INTEGER PRIMARY KEY DEFAULT 1,
    state TEXT DEFAULT 'idle',
    message TEXT,
    error TEXT,
    progress_bytes INTEGER DEFAULT 0,
    total_bytes INTEGER DEFAULT 0,
    last_completed TEXT
);
INSERT OR REPLACE INTO pipeline_status (id, state, message, last_completed)
VALUES (1, 'idle', 'Pipeline complete', datetime('now'));
CREATE INDEX IF NOT EXISTS idx_items_numsitelinks ON items(num_sitelinks);
CREATE INDEX IF NOT EXISTS idx_sitelinks_wiki_qid ON sitelinks(wiki, qid);
SQL

# Generate static stats.json for instant frontend loading
sqlite3 data/gapmap.db "SELECT json_object('total_candidates', (SELECT COUNT(*) FROM items), 'max_langs', (SELECT MAX(num_sitelinks) FROM items), 'avg_langs', ROUND((SELECT AVG(num_sitelinks) FROM items), 1), 'num_languages', (SELECT COUNT(DISTINCT wiki) FROM sitelinks));" > /home/gapmap/gapmap/frontend/stats.json

# Restart app
systemctl restart gapmap

echo "=== Pipeline complete at $(date) ===" >> /tmp/pipeline.log
