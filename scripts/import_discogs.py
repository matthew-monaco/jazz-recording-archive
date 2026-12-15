"""Streaming Discogs release XML staging parser; check current terms before use."""
import argparse, gzip, json, xml.etree.ElementTree as ET
def get(parent, path):
    n = parent.find(path)
    return n.text.strip() if n is not None and n.text else None
def main():
    p=argparse.ArgumentParser()
    p.add_argument("dump", help="Discogs releases XML gzip file")
    p.add_argument("--output",default="discogs_release_tracks.jsonl")
    a=p.parse_args(); count=0
    with gzip.open(a.dump,"rb") as src, open(a.output,"w",encoding="utf-8") as out:
        for _, elem in ET.iterparse(src,events=("end",)):
            if elem.tag != "release": continue
            rid=elem.get("id"); title=get(elem,"title"); date=get(elem,"released")
            artists=[{"name":get(x,"name"),"id":x.get("id")} for x in elem.findall("./artists/artist")]
            for track in elem.findall("./tracklist/track"):
                row={"source":"discogs","release_id":rid,"release_title":title,"release_date":date,
                     "artists":artists,"position":get(track,"position"),"track_title":get(track,"title"),
                     "duration":get(track,"duration")}
                out.write(json.dumps(row,ensure_ascii=False)+"\\n"); count+=1
            elem.clear()
    print(f"Wrote {count} release-track rows. These are release appearances, not canonical recordings.")
if __name__ == "__main__": main()
