from flask import Flask, jsonify, request, send_from_directory
import sqlite3
import os
import json

# Run startup recovery
from startup_check import check_and_recover
check_and_recover()

app = Flask(__name__, static_folder='../frontend', static_url_path='')

DB_PATH = os.path.join(os.path.dirname(__file__), 'data', 'gapmap.db')
STATUS_PATH = os.path.join(os.path.dirname(__file__), 'data', 'pipeline_status.json')

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

@app.route('/')
def index():
    return send_from_directory('../frontend', 'index.html')

@app.route('/api/status')
def pipeline_status():
    try:
        with open(STATUS_PATH, 'r') as f:
            status = json.load(f)
        return jsonify(status)
    except Exception as e:
        return jsonify({"state": "unknown", "message": str(e)})

@app.route('/api/stats')
def stats():
    try:
        db = get_db()
        row = db.execute('''
            SELECT 
                COUNT(*) as total_candidates,
                MAX(num_sitelinks) as max_langs,
                ROUND(AVG(num_sitelinks),1) as avg_langs
            FROM items
        ''').fetchone()
        db.close()
        return jsonify({
            "total_candidates": row['total_candidates'],
            "max_langs": row['max_langs'],
            "avg_langs": row['avg_langs']
        })
    except Exception as e:
        return jsonify({"total_candidates": 0, "max_langs": 0, "avg_langs": 0, "error": str(e)})

@app.route('/api/candidates')
def candidates():
    source = request.args.get('source', 'en')
    target = request.args.get('target', 'it')
    limit = min(int(request.args.get('limit', 20)), 100)
    offset = int(request.args.get('offset', 0))
    min_langs = int(request.args.get('min_langs', 100))
    
    try:
        db = get_db()
        source_wiki = f"{source}wiki"
        target_wiki = f"{target}wiki"
        
        count_row = db.execute('''
            SELECT COUNT(*) as cnt FROM items i
            JOIN sitelinks s ON i.qid = s.qid AND s.wiki = ?
            WHERE i.num_sitelinks >= ?
            AND NOT EXISTS (SELECT 1 FROM sitelinks s2 WHERE s2.qid = i.qid AND s2.wiki = ?)
        ''', (source_wiki, min_langs, target_wiki)).fetchone()
        total = count_row['cnt']
        
        rows = db.execute('''
            SELECT i.qid, i.num_sitelinks, s.title as title_en
            FROM items i
            JOIN sitelinks s ON i.qid = s.qid AND s.wiki = ?
            WHERE i.num_sitelinks >= ?
            AND NOT EXISTS (SELECT 1 FROM sitelinks s2 WHERE s2.qid = i.qid AND s2.wiki = ?)
            ORDER BY i.num_sitelinks DESC
            LIMIT ? OFFSET ?
        ''', (source_wiki, min_langs, target_wiki, limit, offset)).fetchall()
        
        results = [{"qid": r['qid'], "num_langs": r['num_sitelinks'], "title_en": r['title_en']} for r in rows]
        db.close()
        return jsonify({"results": results, "total": total})
    except Exception as e:
        return jsonify({"results": [], "total": 0, "error": str(e)})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5001, debug=False)
