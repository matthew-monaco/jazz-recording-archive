"""Export scaffold. Extend joins to include credits, people, works, releases and source notes."""
import json, os
from datetime import datetime, timezone
import psycopg
def main():
    dsn=os.environ["DATABASE_URL"]
    with psycopg.connect(dsn,row_factory=psycopg.rows.dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT recording_id::text AS id, canonical_title AS title,
                recording_date_display, earliest_release_display, review_status
                FROM recording WHERE review_status='curated' ORDER BY canonical_title""")
            rows=cur.fetchall()
    payload={"schemaVersion":1,"generatedAt":datetime.now(timezone.utc).isoformat(),"recordings":rows,"people":[]}
    os.makedirs("public/data",exist_ok=True)
    with open("public/data/archive.json","w",encoding="utf-8") as f: json.dump(payload,f,ensure_ascii=False,indent=2)
    print(f"Exported {len(rows)} curated rows. Add relational joins before using as production data.")
if __name__ == "__main__": main()
