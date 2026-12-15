"""Small API discovery sample. For bulk ingestion, use official PostgreSQL dumps."""
import argparse, json, requests
BASE = "https://musicbrainz.org/ws/2"
def main():
    p = argparse.ArgumentParser()
    p.add_argument("--query", default="tag:jazz")
    p.add_argument("--limit", type=int, default=100)
    p.add_argument("--output", default="musicbrainz_sample.json")
    a = p.parse_args()
    response = requests.get(f"{BASE}/recording/", params={"query":a.query,"fmt":"json","limit":min(a.limit,100)},
        headers={"User-Agent":"JazzRecordingArchive/0.1 (metadata research project)"}, timeout=30)
    response.raise_for_status()
    rows = response.json().get("recordings", [])
    with open(a.output,"w",encoding="utf-8") as f: json.dump(rows,f,ensure_ascii=False,indent=2)
    print(f"Wrote {len(rows)} raw search results. This is not a complete jazz archive.")
if __name__ == "__main__": main()
