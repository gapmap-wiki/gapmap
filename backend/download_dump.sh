#!/bin/bash
set -e
cd /home/gapmap/gapmap/backend
source /home/gapmap/gapmap/venv/bin/activate

DATA_DIR="./data"
STATUS_SCRIPT="./update_status.py"
SITELINKS_URL="https://dumps.wikimedia.org/wikidatawiki/latest/wikidatawiki-latest-wb_items_per_site.sql.gz"
OUTPUT_FILE="$DATA_DIR/wb_items_per_site.sql.gz"
LAST_MODIFIED_FILE="$DATA_DIR/.last_dump_modified"

# Check if dump is newer than what we have
echo "[$(date)] Checking for new dump..."
REMOTE_MODIFIED=$(curl -sI "$SITELINKS_URL" | grep -i "last-modified" | cut -d' ' -f2-)

if [ -f "$LAST_MODIFIED_FILE" ]; then
    LOCAL_MODIFIED=$(cat "$LAST_MODIFIED_FILE")
    if [ "$REMOTE_MODIFIED" = "$LOCAL_MODIFIED" ]; then
        echo "[$(date)] Dump hasn't changed since last download. Skipping."
        python3 $STATUS_SCRIPT idle "No new dump available"
        exit 0
    fi
fi

echo "[$(date)] New dump found! Starting download..."

# Set status: downloading
python3 $STATUS_SCRIPT downloading "Fetching wb_items_per_site.sql.gz..."

# Get total size
TOTAL_SIZE=$(curl -sI "$SITELINKS_URL" | grep -i content-length | awk '{print $2}' | tr -d '\r')
if [ -z "$TOTAL_SIZE" ] || [ "$TOTAL_SIZE" = "0" ]; then
    TOTAL_SIZE=3200000000
fi

python3 -c "
import json
STATUS_FILE = '$DATA_DIR/pipeline_status.json'
with open(STATUS_FILE, 'r') as f:
    d = json.load(f)
d['total_bytes'] = int('$TOTAL_SIZE')
d['state'] = 'downloading'
d['message'] = 'Downloading wb_items_per_site.sql.gz'
with open(STATUS_FILE, 'w') as f:
    json.dump(d, f)
"

# Remove old file
rm -f "$OUTPUT_FILE"

# Download with progress tracking
curl -L -o "$OUTPUT_FILE" "$SITELINKS_URL" 2>/dev/null &
CURL_PID=$!

# Monitor progress
while kill -0 $CURL_PID 2>/dev/null; do
    if [ -f "$OUTPUT_FILE" ]; then
        CURRENT_SIZE=$(stat -c%s "$OUTPUT_FILE" 2>/dev/null || echo 0)
        python3 -c "
import json
STATUS_FILE = '$DATA_DIR/pipeline_status.json'
with open(STATUS_FILE, 'r') as f:
    d = json.load(f)
d['progress_bytes'] = int('$CURRENT_SIZE')
with open(STATUS_FILE, 'w') as f:
    json.dump(d, f)
"
    fi
    sleep 5
done

wait $CURL_PID
EXIT_CODE=$?

if [ $EXIT_CODE -ne 0 ]; then
    python3 $STATUS_SCRIPT error "Download failed (exit code $EXIT_CODE)"
    exit 1
fi

# Save last-modified for next check
echo "$REMOTE_MODIFIED" > "$LAST_MODIFIED_FILE"

echo "[$(date)] Download complete. Processing..."

# Set status: processing
python3 $STATUS_SCRIPT processing "Parsing and loading into database..."

# Run the processing script (in scripts/ folder)
python3 scripts/process_dump.py

if [ $? -ne 0 ]; then
    python3 $STATUS_SCRIPT error "Processing failed"
    exit 1
fi

# Done - set idle with new timestamp
python3 -c "
import json
from datetime import datetime
STATUS_FILE = '$DATA_DIR/pipeline_status.json'
data = {
    'state': 'idle',
    'message': 'Pipeline complete',
    'progress_bytes': 0,
    'total_bytes': 0,
    'error': None,
    'started_at': None,
    'last_completed': datetime.utcnow().isoformat() + 'Z'
}
with open(STATUS_FILE, 'w') as f:
    json.dump(data, f)
"

echo "[$(date)] Pipeline finished successfully!"
