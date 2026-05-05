import json
import os
from datetime import datetime

STATUS_FILE = os.path.join(os.path.dirname(__file__), "data", "pipeline_status.json")

def set_status(state, message="", progress_bytes=0, total_bytes=0, error=None):
    data = {
        "state": state,
        "message": message,
        "progress_bytes": progress_bytes,
        "total_bytes": total_bytes,
        "error": error,
        "started_at": None,
        "last_completed": None
    }
    # Preserve last_completed from existing file
    try:
        with open(STATUS_FILE, 'r') as f:
            old = json.load(f)
            data["last_completed"] = old.get("last_completed")
    except:
        pass
    
    if state == "idle" and "complete" in message.lower():
        data["last_completed"] = datetime.utcnow().isoformat() + "Z"
    
    if state != "idle":
        data["started_at"] = datetime.utcnow().isoformat() + "Z"
    
    with open(STATUS_FILE, 'w') as f:
        json.dump(data, f)

def get_status():
    try:
        with open(STATUS_FILE, 'r') as f:
            return json.load(f)
    except:
        return {"state": "idle", "message": "Unknown"}

if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 3:
        set_status(sys.argv[1], sys.argv[2])
    else:
        print(json.dumps(get_status(), indent=2))
