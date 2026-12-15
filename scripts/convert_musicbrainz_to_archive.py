#!/usr/bin/env python3
"""Convert a MusicBrainz pilot/artist-browse artifact to the website JSON schema."""
import json, sys
from pathlib import Path

def main():
    if len(sys.argv)<2:
        raise SystemExit("Usage: python scripts/convert_musicbrainz_to_archive.py input.json [output.json]")
    raw=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    output=Path(sys.argv[2]) if len(sys.argv)>2 else Path("src/data/archive.json")
    people={}
    recordings=[]
    def add_person(mbid,name,birth=None,death=None,aliases=None,disambiguation=None):
        if not name: return None
        key=mbid or ("name:"+name.casefold())
        if key not in people:
            people[key]={"id":key,"name":name,"aliases":[],"birthDate":birth,"deathDate":death,
                         "disambiguation":disambiguation,"identifiers":{"musicbrainz":mbid} if mbid else {}}
        p=people[key]
        p["birthDate"]=p["birthDate"] or birth
        p["deathDate"]=p["deathDate"] or death
        p["disambiguation"]=p["disambiguation"] or disambiguation
        for a in aliases or []:
            if a and a.casefold()!=name.casefold() and a not in p["aliases"]: p["aliases"].append(a)
        return key
    for rawrec in raw.get("records",[]):
        credits=[]
        for a in rawrec.get("artistCredits",[]):
            pid=add_person(a.get("musicbrainzArtistId"),a.get("name"),a.get("birthDate"),a.get("deathDate"),a.get("personAliases"),a.get("disambiguation"))
            if pid: credits.append({"personId":pid,"role":"artist_credit","instruments":[],"creditedAs":a.get("creditedAs"),"status":"source_credit"})
        for g in rawrec.get("groupedPersonnelCandidates",[]):
            pid=add_person(g.get("musicbrainzArtistId"),g.get("personName"),g.get("birthDate"),g.get("deathDate"),g.get("personAliases"),g.get("personDisambiguation"))
            if not pid: continue
            for instrument in g.get("instrumentCandidates",[]):
                credits.append({"personId":pid,"role":"instrument","instruments":[instrument],"status":"candidate","source":"MusicBrainz recording relationship"})
            for role in g.get("otherRelationshipTypes",[]):
                credits.append({"personId":pid,"role":role,"instruments":[],"status":"candidate","source":"MusicBrainz recording relationship"})
        for rel in rawrec.get("recordingPersonRelationshipCandidates",[]):
            pid=add_person(rel.get("musicbrainzArtistId"),rel.get("personName"),rel.get("birthDate"),rel.get("deathDate"),rel.get("personAliases"),rel.get("personDisambiguation"))
            if pid:
                role="instrument" if (rel.get("relationshipType") or "").lower()=="instrument" else (rel.get("relationshipType") or "other")
                credits.append({"personId":pid,"role":role,"instruments":rel.get("attributes",[]) if role=="instrument" else [],"status":"candidate","source":rel.get("source")})
        works=[]
        for w in rawrec.get("workRelationshipCandidates",[]):
            if w.get("targetId") and not any(x["id"]==w["targetId"] for x in works):
                works.append({"id":w["targetId"],"title":w.get("targetName") or "Untitled"})
        for wc in rawrec.get("workCreditCandidates",[]):
            pid=add_person(wc.get("musicbrainzArtistId"),wc.get("personName"),wc.get("birthDate"),wc.get("deathDate"),wc.get("personAliases"),wc.get("personDisambiguation"))
            if pid:
                credits.append({"personId":pid,"role":(wc.get("relationshipType") or "other").lower().replace(" ","_"),
                    "instruments":[],"workTitle":wc.get("workTitle"),"status":"candidate","source":wc.get("source")})
            wid=wc.get("workMusicBrainzId")
            if wid and not any(x["id"]==wid for x in works): works.append({"id":wid,"title":wc.get("workTitle") or "Untitled"})
        releases=[{"releaseId":r.get("musicbrainzReleaseId") or "","title":r.get("title") or "Untitled release",
            "date":r.get("date"),"datePrecision":r.get("datePrecision","unknown"),
            "releaseGroupId":r.get("musicbrainzReleaseGroupId"),"releaseGroupFirstReleaseDate":r.get("releaseGroupFirstReleaseDate"),
            "country":r.get("country"),"status":r.get("status")} for r in rawrec.get("releases",[])]
        groups=rawrec.get("releaseGroups",[])
        if not groups:
            seen=set()
            for r in rawrec.get("releases",[]):
                gid,date=r.get("musicbrainzReleaseGroupId"),r.get("releaseGroupFirstReleaseDate")
                if gid and date and (gid,date) not in seen:
                    seen.add((gid,date)); groups.append({"musicbrainzReleaseGroupId":gid,"title":r.get("releaseGroupTitle"),"firstReleaseDate":date})
        candidates=[{"date":g["firstReleaseDate"],"releaseGroupId":g.get("musicbrainzReleaseGroupId"),
            "releaseGroupTitle":g.get("title"),"status":"candidate","source":"MusicBrainz release-group first-release-date"}
            for g in groups if g.get("firstReleaseDate")]
        rid=rawrec.get("musicbrainzRecordingId")
        recordings.append({"id":rid,"title":rawrec.get("title") or "Untitled","disambiguation":rawrec.get("disambiguation"),
            "titleReviewFlags":rawrec.get("titleReviewFlags",[]),"durationMs":rawrec.get("lengthMs"),
            "recordingDate":{"display":None,"start":None,"end":None,"precision":"unknown","status":"unknown","confidence":"unknown","sourceIds":[],"note":"No verified recording/session date established in the current import."},
            "recordingDateCandidates":rawrec.get("recordingDateCandidates",[]),
            "earliestReleaseDate":{"display":None,"start":None,"end":None,"precision":"unknown","status":"unknown","confidence":"unknown","sourceIds":[],"note":"Historical earliest issue not established; see source-reported release-group candidates."},
            "earliestReleaseCandidates":candidates,"credits":credits,"works":works,"genres":[],"styles":[],
            "releases":releases,"identifiers":{"musicbrainz":rid},
            "sources":[{"source":"MusicBrainz","sourceId":rid,"url":(rawrec.get("source") or {}).get("recordingUrl"),"note":"Discovery record; candidate credits and dates require review."}],
            "reviewStatus":"unreviewed","spotify":{"status":"not_checked"}})
    payload={"schemaVersion":2,"generatedAt":raw.get("generatedAt"),"sourceDataset":raw.get("dataset"),
             "recordings":recordings,"people":list(people.values())}
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding="utf-8")
    print("Wrote",len(recordings),"recordings and",len(people),"people to",output)
if __name__=="__main__": main()
