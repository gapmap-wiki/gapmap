"""
Runs on Flask startup.
- Resets stuck states (downloading/processing) after a crash/reboot
- Cleans up partial downloads
"""
import json
import os
from datetime import datetime

STATUS_FILE = os.path.join(os.path.dirname(__file__), "data", "pipeline_status.json")
DUMP_FILE = os.path.join(os.path.dirname(__file__), "data", "wb_items_per_site.sql.gz")

def check_and_recover():
    try:
        with open(STATUS_FILE, 'r') as f:
            status = json.load(f)
    except:
        return
    
    # If state is downloading or processing, it means we crashed mid-pipeline
    if status.get('state') in ('downloading', 'processing'):
        print(f"[startup_check] Found stuck state: {status['state']}. Resetting to idle.")
        status['state'] = 'idle'
        status['message'] = 'Recovered after interruption'
        status['error'] = f"Pipeline was interrupted ({status.get('message', '')})"
        status['progress_bytes'] = 0
        status['total_bytes'] = 0
        status['started_at'] = None
        # Don't touch last_completed
        with open(STATUS_FILE, 'w') as f:
            json.dump(status, f)
        
        # Remove partial download if exists and is suspiciously small
        if os.path.exists(DUMP_FILE):
            size = os.path.getsize(DUMP_FILE)
            # If less than 100MB, probably incomplete
            if size < 100_000_000:
                os.remove(DUMP_FILE)
                print(f"[startup_check] Removed partial download ({size} bytes)")

if __name__ == "__main__":
    check_and_recover()
