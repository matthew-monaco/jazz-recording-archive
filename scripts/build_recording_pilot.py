#!/usr/bin/env python3
"""Recording-centred MusicBrainz pilot; never modifies the live archive."""
from __future__ import annotations
import hashlib, json, re, sys, time, unicodedata, uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import requests
from recording_identity import compare_duration

BASE = "https://musicbrainz.org/ws/2"
UA = "JazzRecordingArchive/1.0 (https://github.com/matthew-monaco/jazz-recording-archive)"
CACHE, OUT = Path(".cache/musicbrainz"), Path("build-output")
PERSON_NS = uuid.UUID("e2dce5b1-c02c-47b6-9d4c-82dbf88f88c1")
GAP = 1.08
PERF_TYPES = {"instrument", "vocal", "performer", "conductor", "performing orchestra"}
ROLE_LABELS = {"instrument": "performer", "vocal": "performer", "performer": "performer",
               "conductor": "conductor", "performing orchestra": "performer"}
MODIFIERS = {"additional", "guest", "solo", "assistant", "associate", "co", "minor", "executive", "task", "other"}
TARGETS = [
 ("Black Bottom Stomp","Jelly Roll Morton"),("West End Blues","Louis Armstrong"),
 ("Ko-Ko","Duke Ellington"),("Ornithology","Charlie Parker"),("'Round Midnight","Thelonious Monk"),
 ("Strange Fruit","Billie Holiday"),("Sing, Sing, Sing","Benny Goodman"),("A Night in Tunisia","Dizzy Gillespie"),
 ("Lullaby of Birdland","Sarah Vaughan"),("Moanin'","Art Blakey"),("Take Five","The Dave Brubeck Quartet"),
 ("So What","Miles Davis"),("Giant Steps","John Coltrane"),("Goodbye Pork Pie Hat","Charles Mingus"),
 ("Lonely Woman","Ornette Coleman"),("Birdland","Weather Report"),("I Know You Know","Esperanza Spalding"),
 ("Misty","Erroll Garner"),("St. Thomas","Sonny Rollins"),("How High the Moon","Ella Fitzgerald")]

def now(): return datetime.now(timezone.utc).isoformat()
def norm(s):
    s=unicodedata.normalize("NFKD",s or "")
    return re.sub(r"[^a-z0-9]+"," ","".join(c for c in s if not unicodedata.combining(c)).casefold()).strip()
def pid(mbid): return str(uuid.uuid5(PERSON_NS,mbid))
def date_obj(value=None,note=None):
    if not value: return {"display":None,"start":None,"end":None,"precision":"unknown","status":"unknown","confidence":"unknown","sourceIds":[],"note":note}
    m=re.match(r"^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?",value)
    if not m: return {"display":value,"start":value,"end":value,"precision":"unknown","status":"documented","confidence":"medium","sourceIds":[]}
    y,mo,day=m.groups()
    return {"display":value[:10],"start":value[:10],"end":value[:10],"precision":"day" if day else "month" if mo else "year","status":"documented","confidence":"medium","sourceIds":[]}

class MB:
    def __init__(self):
        self.s=requests.Session(); self.s.headers.update({"User-Agent":UA,"Accept":"application/json"})
        self.last=0.; self.calls=0
    def get(self,entity,params=None):
        CACHE.mkdir(parents=True,exist_ok=True)
        key=hashlib.sha256(json.dumps([entity,params or {}],sort_keys=True).encode()).hexdigest()
        cache=CACHE/(key+".json")
        if cache.exists(): return json.loads(cache.read_text(encoding="utf-8"))
        url=f"{BASE}/{entity.lstrip('/')}"
        for attempt in range(5):
            wait=GAP-(time.monotonic()-self.last)
            if wait>0: time.sleep(wait)
            try:
                r=self.s.get(url,params=params,timeout=45); self.last=time.monotonic(); self.calls+=1
            except requests.RequestException as e:
                if attempt==4: raise RuntimeError(f"MusicBrainz network failure: {e}") from e
                delay=min(60,5*2**attempt); print(f"Network error; retry in {delay}s",flush=True); time.sleep(delay); continue
            if r.status_code==200:
                data=r.json(); cache.write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8"); return data
            if r.status_code==404: return None
            if r.status_code in (429,500,502,503,504):
                try: delay=max(5,float(r.headers.get("Retry-After"))) if r.headers.get("Retry-After") else min(180,10*2**attempt)
                except ValueError: delay=min(180,10*2**attempt)
                print(f"MusicBrainz HTTP {r.status_code}; backoff {delay:g}s ({attempt+1}/5)",flush=True)
                if attempt==4: raise RuntimeError(f"MusicBrainz remains unavailable (HTTP {r.status_code}); stopping safely.")
                time.sleep(delay); continue
            raise RuntimeError(f"MusicBrainz HTTP {r.status_code}: {r.text[:400]}")
        raise RuntimeError(f"Request failed: {entity}")

def search(mb,title,artist):
    q=f'recording:"{title.replace(chr(34),chr(92)+chr(34))}" AND artist:"{artist.replace(chr(34),chr(92)+chr(34))}"'
    return (mb.get("recording",{"query":q,"limit":25,"fmt":"json"}) or {}).get("recordings",[])
def score(item,title,artist):
    t,a=norm(title),norm(item.get("title")); exact=t==a
    compatible=exact or bool(t and a and (t.startswith(a+" ") or a.startswith(t+" ")))
    names=[norm((x.get("artist") or {}).get("name") or x.get("name")) for x in item.get("artist-credit") or []]
    wanted=norm(artist)
    artist_ok=any(n==wanted or (len(n)>3 and len(wanted)>3 and (n in wanted or wanted in n)) for n in names)
    return (100 if exact else 55 if compatible else 0)+(45 if artist_ok else 0),{"exactTitle":exact,"titleCompatible":bool(compatible),"artistCreditMatches":artist_ok,"artistCredits":names,"musicbrainzSearchScore":item.get("score")}
def choose(items,title,artist):
    ranked=[]
    for x in items:
        s,e=score(x,title,artist); ranked.append((s,x,e))
    ranked.sort(key=lambda z:(-z[0],z[1].get("id","")))
    report=[]
    for s,x,e in ranked[:10]:
        report.append({"id":x.get("id"),"title":x.get("title"),"score":s,
                       "durationMs":x.get("length"),"durationComparison":compare_duration(x.get("length"), x.get("length")).band,
                       "firstReleaseDate":x.get("first-release-date"),**e})
    eligible=[z for z in ranked if z[2]["exactTitle"] and z[2]["artistCreditMatches"]]
    if not eligible: return None,report,"not_found"
    best=eligible[0]; near=[x for x in eligible if best[0]-x[0]<=8]
    # Near-tied title/artist matches are not interchangeable historical recordings.
    if len(near)>1: return None,report,"ambiguous"
    return best[1],report,"matched"

def register(people,a):
    if not a or not a.get("id"): return None
    mid=a["id"]; p=people.setdefault(mid,{"id":pid(mid),"name":a.get("name") or "Unknown","aliases":[],"identifiers":{"musicbrainz":mid}})
    if a.get("disambiguation"): p["disambiguation"]=a["disambiguation"]
    return mid
def add_credit(credits,mid,role,instruments=None,credited=None,source="MusicBrainz recording relationship"):
    if not mid: return
    row={"personId":pid(mid),"role":role,"instruments":sorted(set(instruments or [])),"status":"source_credit","source":source}
    if credited: row["creditedAs"]=credited
    if row not in credits: credits.append(row)

def parse_recording(rec,people):
    credits=[]; works=[]; workids=[]
    for x in rec.get("artist-credit") or []:
        a=x.get("artist") or {}; mid=register(people,a)
        add_credit(credits,mid,"artist_credit",credited=a.get("name") or x.get("name"),source="MusicBrainz recording artist credit")
    for rel in rec.get("relations") or []:
        if rel.get("target-type")=="artist" and rel.get("artist") and rel.get("type") in PERF_TYPES:
            a=rel["artist"]; mid=register(people,a)
            attrs=[v for v in rel.get("attributes") or [] if v.casefold() not in MODIFIERS]
            add_credit(credits,mid,ROLE_LABELS[rel["type"]],attrs if rel["type"]=="instrument" else [],a.get("name"))
        if rel.get("target-type")=="work" and rel.get("work"):
            w=rel["work"]; wid=w.get("id")
            if wid and wid not in workids:
                workids.append(wid); works.append({"id":wid,"title":w.get("title") or "Unknown work","composerIds":[],"lyricistIds":[],"compositionDate":date_obj(note="A work first-release date is not a verified composition date."),"firstReleaseDate":w.get("first-release-date")})
    return credits,works
def enrich_works(mb,works,people,credits,sources):
    for w in works:
        wid=w["id"]; data=mb.get(f"work/{wid}",{"inc":"artist-rels+aliases+tags+genres","fmt":"json"})
        if not data: continue
        sources.append({"source":"MusicBrainz work relationships","sourceId":wid,"url":f"https://musicbrainz.org/work/{wid}","note":"Work-level relationships used for composer and lyricist credits."})
        for rel in data.get("relations") or []:
            if rel.get("target-type")!="artist" or not rel.get("artist") or rel.get("type") not in {"composer","writer","lyricist"}: continue
            a=rel["artist"]; mid=register(people,a)
            if not mid: continue
            role="lyricist" if rel["type"]=="lyricist" else "composer"
            target=w["lyricistIds"] if role=="lyricist" else w["composerIds"]
            if pid(mid) not in target: target.append(pid(mid))
            add_credit(credits,mid,role,credited=a.get("name"),source="MusicBrainz work relationship")
def life_dates(mb,people):
    ids=list(people)
    for i in range(0,len(ids),40):
        chunk=ids[i:i+40]; q="arid:("+" OR ".join(chunk)+")"
        data=mb.get("artist",{"query":q,"limit":100,"fmt":"json"}) or {}
        found={a.get("id"):a for a in data.get("artists",[])}
        for mid in chunk:
            a=found.get(mid)
            if not a: continue
            ls=a.get("life-span") or {}; p=people[mid]
            p["birthDate"]=ls.get("begin") or None; p["deathDate"]=ls.get("end") or None
            if a.get("disambiguation"): p["disambiguation"]=a["disambiguation"]
            if a.get("aliases"): p["aliases"]=list(dict.fromkeys(x.get("name") for x in a["aliases"] if x.get("name")))
            if a.get("type"): p["artistType"]=a["type"]
def release_data(rec):
    releases=[]; candidates=[]; seen=set()
    for r in rec.get("releases") or []:
        rid=r.get("id")
        if not rid or rid in seen: continue
        seen.add(rid); d=r.get("date") or None; rg=r.get("release-group") or {}
        precision="day" if d and len(d)==10 else "month" if d and len(d)==7 else "year" if d else "unknown"
        releases.append({"releaseId":rid,"title":r.get("title") or "Unknown release","date":d,"datePrecision":precision,"releaseGroupId":rg.get("id"),"releaseGroupFirstReleaseDate":rg.get("first-release-date"),"country":r.get("country"),"status":r.get("status")})
        if d: candidates.append({"date":d,"releaseGroupId":rg.get("id"),"releaseGroupTitle":rg.get("title"),"status":"candidate_only","source":"MusicBrainz release date; not proof of earliest historical issue"})
    releases.sort(key=lambda x:(x.get("date") or "9999",x["title"])); candidates.sort(key=lambda x:x["date"])
    return releases,candidates

def build_one(mb,title,artist,people):
    print(f"Searching: {title} — {artist}",flush=True)
    found=search(mb,title,artist); chosen,candidates,status=choose(found,title,artist)
    report={"requestedTitle":title,"requestedArtist":artist,"searchCandidateCount":len(found),"candidates":candidates,"selectionStatus":status}
    if not chosen: return None,report
    mid=chosen["id"]; inc="artists+artist-credits+isrcs+releases+work-rels+artist-rels+tags+genres"
    rec=mb.get(f"recording/{mid}",{"inc":inc,"fmt":"json"})
    if not rec:
        report["selectionStatus"]="lookup_error"; report["error"]="Selected recording lookup returned no record."; return None,report
    credits,works=parse_recording(rec,people)
    sources=[{"source":"MusicBrainz recording lookup","sourceId":mid,"url":f"https://musicbrainz.org/recording/{mid}","note":"Recording identity, artist credits, ISRCs, release appearances and recording relationships."}]
    enrich_works(mb,works,people,credits,sources)
    releases,release_candidates=release_data(rec)
    row={"id":mid,"title":rec.get("title") or title,"disambiguation":rec.get("disambiguation") or "","durationMs":rec.get("length"),
      "recordingDate":date_obj(note="No verified recording/session date was established by this MusicBrainz lookup."),
      "recordingDateCandidates":[],"earliestReleaseDate":date_obj(note="Release dates below are catalogue candidates, not independently verified earliest historical issues."),
      "earliestReleaseCandidates":release_candidates,"credits":credits,"works":works,"genres":[x.get("name") for x in rec.get("genres") or [] if x.get("name")],
      "styles":[x.get("name") for x in rec.get("tags") or [] if x.get("name")],"releases":releases,
      "identifiers":{"musicbrainz":mid,"isrcs":rec.get("isrcs") or []},"sources":sources,
      "reviewStatus":"needs_review" if status=="ambiguous" else "unreviewed",
      "spotify":{"status":"not_checked","note":"Spotify matching is a separate stage; availability has not been assessed."}}
    report.update({"selectedRecordingId":mid,"selectedRecordingTitle":row["title"],"creditCount":len(credits),"workCount":len(works),"releaseAppearanceCount":len(releases)})
    return row,report

def main():
    OUT.mkdir(parents=True,exist_ok=True); mb=MB(); people={}; recordings=[]; reports=[]
    for i,(title,artist) in enumerate(TARGETS,1):
        print(f"[{i}/{len(TARGETS)}]",flush=True)
        row,report=build_one(mb,title,artist,people)
        if row: recordings.append(row)
        reports.append(report)
        (OUT/"progress.json").write_text(json.dumps({"completedSeeds":i,"recordingCount":len(recordings),"seeds":reports,"updatedAt":now()},ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"Fetching life dates for {len(people)} linked artists/persons",flush=True); life_dates(mb,people)
    archive={"schemaVersion":3,"generatedAt":now(),"sourceDataset":"musicbrainz-recording-centred-pilot","recordings":recordings,"people":sorted(people.values(),key=lambda x:x["name"].casefold())}
    report={"generatedAt":archive["generatedAt"],"method":"direct recording search + recording/work relationship enrichment","seedCount":20,"recordingCount":len(recordings),
      "unresolvedSeeds":[x for x in reports if not x.get("selectedRecordingId")],"ambiguousSeeds":[x for x in reports if x["selectionStatus"]=="ambiguous"],
      "totalPeople":len(people),"totalCredits":sum(len(x["credits"]) for x in recordings),"totalWorks":sum(len(x["works"]) for x in recordings),
      "totalReleaseAppearances":sum(len(x["releases"]) for x in recordings),"musicbrainzRequests":mb.calls,"seeds":reports,
      "limitations":["20-seed validation pilot, not a complete jazz-wide database","Recording/session dates remain unknown unless separately documented",
      "MusicBrainz release dates are candidates, not verified earliest historical issues","Spotify matching is separate","Ambiguous identity selections require review"]}
    (OUT/"archive-candidate.json").write_text(json.dumps(archive,ensure_ascii=False,indent=2),encoding="utf-8")
    (OUT/"build-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({k:report[k] for k in ("recordingCount","totalPeople","totalCredits","totalWorks","totalReleaseAppearances","musicbrainzRequests")},indent=2),flush=True)
    if len(recordings)!=20:
        print(f"Pilot incomplete: {len(recordings)}/20. Live archive untouched.",file=sys.stderr); return 2
    return 0
if __name__=="__main__":
    try: raise SystemExit(main())
    except Exception as e:
        print(f"FATAL: {e}",file=sys.stderr,flush=True); raise
