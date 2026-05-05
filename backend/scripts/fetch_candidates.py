import sqlite3
import requests
import time
import os

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'gapmap.db')
SPARQL_ENDPOINT = 'https://query.wikidata.org/sparql'
HEADERS = {
    'User-Agent': 'GapMap/1.0 (https://gapmap.wiki; info@gapmap.wiki)',
    'Accept': 'application/json'
}

SKIP_PREFIXES = (
    'Template:', 'Module:', 'Category:', 'Help:', 'Wikipedia:',
    'Portal:', 'MediaWiki:', 'Draft:', 'User:', 'Talk:', 'File:',
    'Book:', 'TimedText:', 'Gadget:', 'Topic:'
)

QUERY_ENWIKI_EXACT = '''
SELECT ?item ?itemLabel WHERE {{
  ?item wikibase:sitelinks {sl_count} .
  ?item ^schema:about [ schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?itemLabel ] .
}}
'''

QUERY_CHECK_IT = '''
SELECT ?item WHERE {{
  VALUES ?item {{ {qids} }}
  [] schema:about ?item ; schema:isPartOf <https://it.wikipedia.org/> .
}}
'''


def sparql_query(query, retries=3):
    for attempt in range(retries):
        try:
            resp = requests.get(
                SPARQL_ENDPOINT,
                params={'query': query},
                headers=HEADERS,
                timeout=90
            )
            if resp.status_code == 429:
                print(f"    Rate limited, aspetto 60s...")
                time.sleep(60)
                continue
            if resp.status_code in (500, 502, 503, 504):
                print(f"    Server error {resp.status_code}, tentativo {attempt+1}/{retries}, aspetto 30s...")
                time.sleep(30)
                continue
            if resp.status_code != 200:
                print(f"    Errore HTTP {resp.status_code}: {resp.text[:200]}")
                return None
            return resp.json()['results']['bindings']
        except requests.exceptions.ReadTimeout:
            print(f"    Timeout, tentativo {attempt+1}/{retries}, aspetto 30s...")
            time.sleep(30)
        except Exception as e:
            print(f"    Errore: {e}, tentativo {attempt+1}/{retries}")
            time.sleep(15)
    return None


def check_itwiki(qids):
    if not qids:
        return set()
    values = ' '.join(f'wd:{qid}' for qid in qids)
    query = QUERY_CHECK_IT.format(qids=values)
    results = sparql_query(query)
    if results is None:
        return set()
    return {row['item']['value'].split('/')[-1] for row in results}


def save_candidates(candidates):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    count = 0
    for qid, title, num_langs in candidates:
        c.execute('''
            INSERT OR REPLACE INTO candidates (qid, title_en, num_langs)
            VALUES (?, ?, ?)
        ''', (qid, title, num_langs))
        count += 1
    conn.commit()
    conn.close()
    return count


def main():
    print("=== Fetch candidates: enwiki senza itwiki ===")
    print("Strategia: query per sitelinks esatto (veloce)")
    print(f"Filtro: esclusi {len(SKIP_PREFIXES)} namespace non-articolo\n")

    grand_total = 0

    # Da 300 sitelinks a 10 (copre articoli importanti)
    for sl_count in range(300, 9, -1):
        query = QUERY_ENWIKI_EXACT.format(sl_count=sl_count)
        rows = sparql_query(query)

        if rows is None:
            print(f"  sl={sl_count}: FALLITO, salto")
            time.sleep(5)
            continue

        if len(rows) == 0:
            continue

        # Extract (skip non-articles)
        batch_data = {}
        skipped = 0
        for row in rows:
            qid = row['item']['value'].split('/')[-1]
            title = row['itemLabel']['value']
            if title.startswith(SKIP_PREFIXES):
                skipped += 1
                continue
            batch_data[qid] = title

        if not batch_data:
            if skipped > 0:
                print(f"  sl={sl_count}: {len(rows)} trovati, tutti non-articoli ({skipped} skippati)")
            continue

        # Check itwiki
        has_it = check_itwiki(list(batch_data.keys()))

        # Filter
        candidates = [(qid, title, sl_count) for qid, title in batch_data.items() if qid not in has_it]

        if candidates:
            saved = save_candidates(candidates)
            grand_total += saved
            print(f"  sl={sl_count}: {len(batch_data)} articoli, {len(has_it)} hanno it, +{saved} candidati (tot: {grand_total})")
        else:
            if len(batch_data) > 20:
                print(f"  sl={sl_count}: {len(batch_data)} articoli, tutti hanno it")

        # Pausa per non stressare il server
        if sl_count % 10 == 0:
            time.sleep(3)
        else:
            time.sleep(1)

    print(f"\n=== FINITO. Totale candidati: {grand_total} ===")


if __name__ == '__main__':
    main()
