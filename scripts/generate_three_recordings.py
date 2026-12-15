#!/usr/bin/env python3
"""Generate exactly three curated-by-identity jazz recording candidates and merge them into the site archive."""
import json, os, re, time
from datetime import datetime, timezone
from pathlib import Path
import requests

MB="https://musicbrainz.org/ws/2"
UA="JazzRecordingArchive/0.5 (three-recording smoke test)"
TARGETS=[
    ("Black Bottom Stomp","Jelly Roll Morton"),
    ("West End Blues","Louis Armstrong"),
    ("Ko-Ko","Duke Ellington"),
]

def now(): return datetime.now(timezone.utc).isoformat()
def norm(s): return re.sub(r"[^a-z0-9]+"," ",(s or "").casefold()).strip()
_last_mb_request = 0.0

def get(session,url,params=None):
    """Polite MusicBrainz GET with pacing and retries for transient failures."""
    global _last_mb_request
    for attempt in range(6):
        # MusicBrainz asks clients to keep request rates around one per second.
        wait = 1.1 - (time.monotonic() - _last_mb_request)
        if wait > 0:
            time.sleep(wait)
        try:
            r = session.get(url, params=params, timeout=30)
            _last_mb_request = time.monotonic()
            if r.status_code == 429:
                delay = r.headers.get("Retry-After")
                try:
                    delay = max(1.0, float(delay)) if delay else min(60.0, 2.0 ** (attempt + 1))
                except (TypeError, ValueError):
                    delay = min(60.0, 2.0 ** (attempt + 1))
                print(f"  MusicBrainz rate limited; waiting {delay:.1f}s (attempt {attempt + 1}/6)", flush=True)
                if attempt == 5:
                    r.raise_for_status()
                time.sleep(delay)
                continue
            if r.status_code in (500, 502, 503, 504):
                if attempt == 5:
                    r.raise_for_status()
                delay = min(30.0, 2.0 ** (attempt + 1))
                print(f"  MusicBrainz HTTP {r.status_code}; retrying in {delay:.1f}s (attempt {attempt + 1}/6)", flush=True)
                time.sleep(delay)
                continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException as exc:
            if attempt == 5:
                raise
            delay = min(30.0, 2.0 ** (attempt + 1))
            print(f"  MusicBrainz request error: {exc}; retrying in {delay:.1f}s (attempt {attempt + 1}/6)", flush=True)
            time.sleep(delay)
    raise RuntimeError(f"MusicBrainz request failed after retries: {url}")
def spotify_ids_from_metabrainz(session, recordings):
    """Resolve Spotify IDs for a batch of MusicBrainz recording MBIDs."""
    url="https://labs.api.listenbrainz.org/spotify-id-from-mbid/json"
    payload=[{"recording_mbid": rec["id"]} for rec in recordings]
    try:
        response=session.post(url,json=payload,headers={"Content-Type":"application/json"},timeout=60)
        response.raise_for_status()
        rows=response.json()
        if not isinstance(rows,list):
            raise ValueError(f"Unexpected MetaBrainz response shape: {type(rows).__name__}")
        by_mbid={str(row.get("recording_mbid")): row for row in rows if isinstance(row,dict) and row.get("recording_mbid")}
        results={}
        for rec in recordings:
            mbid=rec["id"]
            row=by_mbid.get(mbid)
            if row is None:
                results[mbid]={"status":"lookup_error","trackId":None,"note":"MetaBrainz response did not include this recording MBID."}
                continue
            ids=list(dict.fromkeys(row.get("spotify_track_ids") or []))
            ids=[x for x in ids if isinstance(x,str) and re.fullmatch(r"[A-Za-z0-9]{22}",x)]
            if len(ids)==1:
                results[mbid]={"status":"matched","trackId":ids[0],"source":"MetaBrainz spotify-id-from-mbid"}
            elif len(ids)>1:
                results[mbid]={"status":"ambiguous","trackId":None,"candidateTrackIds":ids,"note":f"MetaBrainz returned {len(ids)} Spotify IDs; none selected automatically."}
            else:
                results[mbid]={"status":"not_found","trackId":None,"note":"MetaBrainz returned no Spotify track ID for this MusicBrainz recording MBID."}
        return results
    except (requests.RequestException, ValueError) as exc:
        status=getattr(getattr(exc,"response",None),"status_code",None)
        note=f"MetaBrainz Spotify-ID lookup failed{f' (HTTP {status})' if status else ''}: {str(exc)[:240]}"
        return {rec["id"]:{"status":"lookup_error","trackId":None,"note":note} for rec in recordings}

def main():
    s=requests.Session(); s.headers.update({"User-Agent":UA,"Accept":"application/json"})
    existing_path=Path("src/data/archive.json")
    archive=json.loads(existing_path.read_text(encoding="utf-8"))
    people={p["id"]:p for p in archive.get("people",[])}
    records={r["id"]:r for r in archive.get("recordings",[])}
    new_ids=[]
    pending_spotify=[]
    for title,artist_name in TARGETS:
        print(f"Finding {title} — {artist_name}",flush=True)
        search=get(s,f"{MB}/recording/",{"query":f'recording:"{title}" AND artist:"{artist_name}"',"fmt":"json","limit":15,"inc":"artist-credits"})
        exact=[]
        for row in search.get("recordings",[]):
            ac=[x for x in row.get("artist-credit",[]) if isinstance(x,dict)]
            credited={norm((x.get("artist") or {}).get("name")) for x in ac}
            if norm(row.get("title"))==norm(title) and norm(artist_name) in credited: exact.append(row)
        if not exact: raise RuntimeError(f"No exact MusicBrainz identity found for {title} / {artist_name}")
        exact.sort(key=lambda x:(not bool(x.get("first-release-date")),x.get("first-release-date") or "9999"))
        # Keep the oldest MusicBrainz recording entity only if its title and credited artist are exact.
        row=exact[0]; mbid=row["id"]
        detail=get(s,f"{MB}/recording/{mbid}",{"fmt":"json","inc":"artists+artist-credits+releases+work-rels+artist-rels"})
        credits=[]; sources=[{"source":"MusicBrainz","sourceId":mbid,"url":f"https://musicbrainz.org/recording/{mbid}","note":"Recording identity and relationship data; source credits are not assumed to be complete session personnel."}]
        for ac in detail.get("artist-credit",[]):
            if not isinstance(ac,dict): continue
            ar=ac.get("artist") or {}; pid=ar.get("id")
            if not pid: continue
            if pid not in people:
                bio=get(s,f"{MB}/artist/{pid}",{"fmt":"json"})
                life=bio.get("life-span") or {}
                people[pid]={"id":pid,"name":ar.get("name") or bio.get("name"),"aliases":[x.get("name") for x in bio.get("aliases",[]) if x.get("name")],"birthDate":life.get("begin"),"deathDate":life.get("end"),"disambiguation":bio.get("disambiguation"),"identifiers":{"musicbrainz":pid}}
            credits.append({"personId":pid,"role":"artist_credit","instruments":[],"creditedAs":ac.get("name") or ar.get("name"),"status":"source_credit","source":"MusicBrainz"})
        # Recording artist relationships: retain explicit role/instrument links as candidate credits.
        for rel in detail.get("relations",[]):
            if rel.get("target-type")!="artist": continue
            ar=rel.get("artist") or {}; pid=ar.get("id")
            if not pid: continue
            if pid not in people:
                bio=get(s,f"{MB}/artist/{pid}",{"fmt":"json"}); life=bio.get("life-span") or {}
                people[pid]={"id":pid,"name":ar.get("name") or bio.get("name"),"aliases":[x.get("name") for x in bio.get("aliases",[]) if x.get("name")],"birthDate":life.get("begin"),"deathDate":life.get("end"),"disambiguation":bio.get("disambiguation"),"identifiers":{"musicbrainz":pid}}
            reltype=(rel.get("type") or "").lower()
            attrs=rel.get("attributes") or []
            if reltype=="instrument":
                credits.append({"personId":pid,"role":"instrument","instruments":attrs,"status":"candidate","source":"MusicBrainz recording relationship"})
            elif reltype:
                credits.append({"personId":pid,"role":reltype.replace("-","_"),"instruments":[],"status":"candidate","source":"MusicBrainz recording relationship"})
        works=[]
        for rel in detail.get("relations",[]):
            if rel.get("target-type")!="work": continue
            work=rel.get("work") or {}; wid=work.get("id")
            if not wid: continue
            work_title=work.get("title") or "Untitled work"
            works.append({"id":wid,"title":work_title})
            # Work artist relationships are a separate MusicBrainz lookup.
            work_detail=get(s,f"{MB}/work/{wid}",{"fmt":"json","inc":"artist-rels"})
            for wr in work_detail.get("relations",[]):
                if wr.get("target-type")!="artist": continue
                ar=wr.get("artist") or {}; pid=ar.get("id")
                if not pid: continue
                if pid not in people:
                    bio=get(s,f"{MB}/artist/{pid}",{"fmt":"json"}); life=bio.get("life-span") or {}
                    people[pid]={"id":pid,"name":ar.get("name") or bio.get("name"),"aliases":[x.get("name") for x in bio.get("aliases",[]) if x.get("name")],"birthDate":life.get("begin"),"deathDate":life.get("end"),"disambiguation":bio.get("disambiguation"),"identifiers":{"musicbrainz":pid}}
                role=(wr.get("type") or "").lower().replace("-","_")
                if role in ("composer","lyricist","writer"):
                    credits.append({"personId":pid,"role":"composer" if role=="writer" else role,"instruments":[],"workTitle":work_title,"status":"candidate","source":"MusicBrainz work relationship"})
        releases=[]
        for rel in detail.get("releases",[]):
            rg=rel.get("release-group") or {}
            releases.append({"releaseId":rel.get("id"),"title":rel.get("title") or "Untitled release","date":rel.get("date"),"datePrecision":"day" if len(rel.get("date") or "")==10 else "year" if len(rel.get("date") or "")==4 else "unknown","releaseGroupId":rg.get("id"),"releaseGroupFirstReleaseDate":rg.get("first-release-date"),"country":rel.get("country"),"status":rel.get("status")})
        duration=detail.get("length")
        sp={"status":"lookup_pending","trackId":None}
        def unknown(note): return {"display":None,"start":None,"end":None,"precision":"unknown","status":"unknown","confidence":"unknown","sourceIds":[],"note":note}
        rec={"id":mbid,"title":detail.get("title") or title,"disambiguation":detail.get("disambiguation"),"durationMs":duration,"recordingDate":unknown("No verified recording/session date established in this three-recording test."),"recordingDateCandidates":[],"earliestReleaseDate":unknown("Earliest historical issue not established; MusicBrainz release entries are retained as evidence, not proof."),"earliestReleaseCandidates":[{"date":x["releaseGroupFirstReleaseDate"],"releaseGroupId":x.get("releaseGroupId"),"releaseGroupTitle":x["title"],"status":"candidate","source":"MusicBrainz release-group first-release-date"} for x in releases if x.get("releaseGroupFirstReleaseDate")],"credits":credits,"works":works,"genres":[],"styles":[],"releases":releases,"identifiers":{"musicbrainz":mbid},"sources":sources,"reviewStatus":"unreviewed","spotify":{"status":sp["status"],"trackId":sp.get("trackId"),"note":sp.get("note")}}
        records[mbid]=rec; new_ids.append(mbid); pending_spotify.append(rec)
        print(f"  Metadata gathered; {len(credits)} credit rows; {len(releases)} release entries",flush=True)
    if len(new_ids)!=3: raise RuntimeError(f"Expected exactly three generated recordings; got {len(new_ids)}")
    print("Looking up Spotify IDs for all three MBIDs in one MetaBrainz batch request",flush=True)
    spotify_results=spotify_ids_from_metabrainz(s,pending_spotify)
    for rec in pending_spotify:
        sp=spotify_results[rec["id"]]
        rec["spotify"]={"status":sp["status"],"trackId":sp.get("trackId"),"note":sp.get("note"),"source":sp.get("source"),"candidateTrackIds":sp.get("candidateTrackIds",[])}
        print(f"  {rec['title']}: Spotify {sp['status']}",flush=True)
    archive.update({"schemaVersion":2,"generatedAt":now(),"sourceDataset":"combined-archive-plus-three-recording-test"})
    archive["people"]=list(people.values()); archive["recordings"]=list(records.values())
    existing_path.write_text(json.dumps(archive,ensure_ascii=False,indent=2),encoding="utf-8")
    print("Added exactly three recordings:",", ".join(new_ids),flush=True)

if __name__=="__main__": main()
