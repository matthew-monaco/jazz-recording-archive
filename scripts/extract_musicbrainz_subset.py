#!/usr/bin/env python3
"""Extract a recording-scoped, lossless subset from a MusicBrainz schema-31 core dump."""
import argparse, gzip, json, re, shutil, tarfile, tempfile
from datetime import datetime, timezone
from pathlib import Path

MBID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
C = {
"recording":["id","gid","name","artist_credit","length","comment","edits_pending","last_updated","video"],
"isrc":["id","recording","isrc","edits_pending","created"],
"artist":["id","gid","name","sort_name","begin_date_year","begin_date_month","begin_date_day","end_date_year","end_date_month","end_date_day","type","area","gender","comment","edits_pending","last_updated","ended","begin_area","end_area"],
"artist_credit":["id","name","artist_count","ref_count","created","edits_pending","gid"],
"artist_alias":["id","artist","name","locale","edits_pending","last_updated","type","sort_name","begin_date_year","begin_date_month","begin_date_day","end_date_year","end_date_month","end_date_day","primary_for_locale","ended"],
"artist_alias_type":["id","name","parent","child_order","description","gid"],
"artist_type":["id","name","parent","child_order","description","gid"],
"work_type":["id","name","parent","child_order","description","gid"],
"artist_credit_name":["artist_credit","position","artist","name","join_phrase"],
"work":["id","gid","name","type","comment","edits_pending","last_updated"],
"track":["id","gid","recording","medium","position","number","name","artist_credit","length","edits_pending","last_updated","is_data_track"],
"medium":["id","release","position","format","name","edits_pending","last_updated","track_count","gid"],
"release":["id","gid","name","artist_credit","release_group","status","packaging","language","script","barcode","comment","edits_pending","quality","last_updated"],
"release_group":["id","gid","name","artist_credit","type","comment","edits_pending","last_updated"],
"release_status":["id","name","parent","child_order","description","gid"],
"release_packaging":["id","name","parent","child_order","description","gid"],
"release_group_primary_type":["id","name","parent","child_order","description","gid"],
"medium_format":["id","name","parent","child_order","year","has_discids","description","gid"],
"release_country":["release","country","date_year","date_month","date_day"],
"release_unknown_country":["release","date_year","date_month","date_day"],

"release_label":["id","release","label","catalog_number","last_updated"],
"label":["id","gid","name","begin_date_year","begin_date_month","begin_date_day","end_date_year","end_date_month","end_date_day","label_code","type","area","comment","edits_pending","last_updated","ended"],
"label_type":["id","name","parent","child_order","description","gid"],
"l_artist_recording":["id","link","entity0","entity1","edits_pending","last_updated","link_order","entity0_credit","entity1_credit"],
"l_artist_work":["id","link","entity0","entity1","edits_pending","last_updated","link_order","entity0_credit","entity1_credit"],
"l_recording_work":["id","link","entity0","entity1","edits_pending","last_updated","link_order","entity0_credit","entity1_credit"],
"l_recording_url":["id","link","entity0","entity1","edits_pending","last_updated","link_order","entity0_credit","entity1_credit"],
"l_recording_recording":["id","link","entity0","entity1","edits_pending","last_updated","link_order","entity0_credit","entity1_credit"],
"l_recording_release":["id","link","entity0","entity1","edits_pending","last_updated","link_order","entity0_credit","entity1_credit"],
"l_event_recording":["id","link","entity0","entity1","edits_pending","last_updated","link_order","entity0_credit","entity1_credit"],
"l_event_place":["id","link","entity0","entity1","edits_pending","last_updated","link_order","entity0_credit","entity1_credit"],
"l_place_recording":["id","link","entity0","entity1","edits_pending","last_updated","link_order","entity0_credit","entity1_credit"],
"l_area_recording":["id","link","entity0","entity1","edits_pending","last_updated","link_order","entity0_credit","entity1_credit"],
"link":["id","link_type","begin_date_year","begin_date_month","begin_date_day","end_date_year","end_date_month","end_date_day","attribute_count","created","ended"],
"link_type":["id","parent","child_order","gid","entity_type0","entity_type1","name","description","link_phrase","reverse_link_phrase","long_link_phrase","last_updated","is_deprecated","has_dates","entity0_cardinality","entity1_cardinality"],
"link_attribute":["link","attribute_type","created"],
"link_attribute_type":["id","parent","root","child_order","gid","name","description","last_updated"],
"link_attribute_credit":["link","attribute_type","credited_as"],
"link_attribute_text_value":["link","attribute_type","text_value"],
"link_creditable_attribute_type":["attribute_type"],
"link_text_attribute_type":["attribute_type"],
"url":["id","gid","url","edits_pending","last_updated"],
"event":["id","gid","name","begin_date_year","begin_date_month","begin_date_day","end_date_year","end_date_month","end_date_day","time","type","cancelled","setlist","comment","edits_pending","last_updated","ended"],
"event_type":["id","name","parent","child_order","description","gid"],
"place":["id","gid","name","type","address","area","coordinates","comment","edits_pending","last_updated","begin_date_year","begin_date_month","begin_date_day","end_date_year","end_date_month","end_date_day","ended"],
"place_type":["id","name","parent","child_order","description","gid"],
"area":["id","gid","name","type","edits_pending","last_updated","begin_date_year","begin_date_month","begin_date_day","end_date_year","end_date_month","end_date_day","ended","comment"],
"area_type":["id","name","parent","child_order","description","gid"],
"instrument":["id","gid","name","type","edits_pending","last_updated","comment","description"],
"instrument_type":["id","name","parent","child_order","description","gid"],
"country_area":["area"],"iso_3166_1":["area","code"],
}
REQUIRED={"recording"}  # Optional source tables are reported in the manifest; derived tables are not in mbdump.tar.bz2.
GENERATED_OUTPUTS={"manifest.json","missing_mbids.txt","requested_mbids.txt","recording_scope.tsv","schema.sql","indexes.sql","load.sh"} | {t+".tsv" for t in C}
REL={
"l_artist_recording":("entity1","entity0","artist"),"l_recording_work":("entity0","entity1","work"),
"l_recording_url":("entity0","entity1","url"),"l_event_recording":("entity1","entity0","event"),
"l_place_recording":("entity1","entity0","place"),"l_area_recording":("entity1","entity0","area"),
"l_recording_release":("entity0","entity1","release"),
}

def val(row,table,col):
    b=row[C[table].index(col)]
    return None if b==b"\\N" else b.decode("utf-8")

def rows(path,table):
    n=len(C[table])
    with path.open("rb") as f:
        for i,line in enumerate(f,1):
            fields=line.rstrip(b"\r\n").split(b"\t")
            if len(fields)!=n: raise ValueError(f"{table} row {i}: expected {n} columns, got {len(fields)}")
            yield fields,line

def targets_from(args):
    ids=set()
    if args.archive_json:
        d=json.loads(args.archive_json.read_text(encoding="utf-8"))
        for r in d.get("recordings",[]):
            x=r.get("id") or r.get("identifiers",{}).get("musicbrainz")
            if x:
                if not MBID.fullmatch(x): raise ValueError(f"Invalid archive recording MBID: {x}")
                ids.add(x.lower())
    for p in args.mbid_list:
        for line in p.read_text(encoding="utf-8").splitlines():
            x=line.split("#",1)[0].strip()
            if x and not MBID.fullmatch(x): raise ValueError(f"Invalid MBID in {p}: {x}")
            if x: ids.add(x.lower())
    if args.jazz_search_json_gz:
        with gzip.open(args.jazz_search_json_gz,"rt",encoding="utf-8") as f: d=json.load(f)
        for r in d.get("recs",[]):
            x=r.get("i")
            if x:
                if not MBID.fullmatch(x): raise ValueError(f"Invalid Jazz Search recording MBID: {x}")
                ids.add(x.lower())
    if not ids: raise ValueError("No MBIDs supplied.")
    return ids

def stage(archive,tmp,expected):
    found=set(); schema=None; replication=None
    with tarfile.open(archive,"r|bz2") as tar:
        for m in tar:
            if not m.isfile(): continue
            if m.name in ("SCHEMA_SEQUENCE","REPLICATION_SEQUENCE"):
                f=tar.extractfile(m); x=f.read().decode("ascii").strip() if f else ""
                if m.name=="SCHEMA_SEQUENCE": schema=x
                else: replication=x
            elif m.name.startswith("mbdump/") and m.name[7:] in C:
                t=m.name[7:]; src=tar.extractfile(m)
                if src:
                    with (tmp/(t+".tsv")).open("wb") as dst: shutil.copyfileobj(src,dst,8*1024*1024)
                    found.add(t); print("Staged",t,flush=True)
    if not schema or not schema.isdigit() or int(schema)!=expected: raise ValueError(f"Expected schema {expected}, found {schema!r}")
    metadata={"schema_sequence":int(schema),"replication_sequence":replication,"staged_tables":sorted(found),
              "archive_name":archive.name,"archive_size_bytes":archive.stat().st_size}
    (tmp/"stage_metadata.json").write_text(json.dumps(metadata,indent=2)+"\n",encoding="utf-8")
    missing=REQUIRED-found
    if missing: raise ValueError("Missing required core dump tables: "+", ".join(sorted(missing)))
    return int(schema),replication,found

def select(t,tmp,out,predicate,cb=None,counts=None):
    src=tmp/(t+".tsv")
    if not src.exists(): return 0
    dest=out/(t+".tsv"); n=0
    with dest.open("wb") as w:
        for r,raw in rows(src,t):
            if predicate(r):
                w.write(raw); n+=1
                if cb: cb(r)
    if not n: dest.unlink(missing_ok=True)
    if counts is not None: counts[t]=n
    return n

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--archive",required=True,type=Path)
    ap.add_argument("--output",required=True,type=Path)
    ap.add_argument("--archive-json",type=Path)
    ap.add_argument("--mbid-list",type=Path,action="append",default=[])
    ap.add_argument("--jazz-search-json-gz",type=Path)
    ap.add_argument("--expected-schema",type=int,default=31)
    ap.add_argument("--keep-staging",action="store_true")
    ap.add_argument("--reuse-staging",action="store_true",help="Resume filtering from the single retained .mb-stage-* directory inside --output; skips archive decompression.")
    ap.add_argument("--replication-sequence",help="Replication sequence to record when reusing staging from a prior failed run.")
    a=ap.parse_args(); archive=a.archive.resolve()
    if not archive.is_file(): ap.error(f"Archive not found: {archive}")
    wanted=targets_from(a); out=a.output.resolve(); out.mkdir(parents=True,exist_ok=True)
    existing=list(out.iterdir())
    if a.reuse_staging:
        stages=[p for p in existing if p.is_dir() and p.name.startswith(".mb-stage-")]
        extras=[p for p in existing if p not in stages and (p.name not in GENERATED_OUTPUTS or not p.is_file())]
        if len(stages)!=1 or extras:
            ap.error(f"--reuse-staging requires exactly one .mb-stage-* directory and no unrecognized output entries; found {len(stages)} staging directories and {len(extras)} unrecognized entries.")
        tmp=stages[0]
        staged={p.stem for p in tmp.glob("*.tsv") if p.stem in C}
        if "recording" not in staged:
            ap.error(f"Retained staging directory lacks recording.tsv: {tmp}")
        metadata_path=tmp/"stage_metadata.json"
        metadata=json.loads(metadata_path.read_text(encoding="utf-8")) if metadata_path.is_file() else None
        schema=int(metadata["schema_sequence"]) if metadata else a.expected_schema
        replication=metadata.get("replication_sequence") if metadata else a.replication_sequence
        if schema!=a.expected_schema:
            ap.error(f"Retained staging schema {schema} does not match expected schema {a.expected_schema}.")
        if metadata:
            if metadata.get("archive_name")!=archive.name or metadata.get("archive_size_bytes")!=archive.stat().st_size:
                ap.error("Retained staging metadata does not match the supplied archive name and size.")
            if set(metadata.get("staged_tables",[]))!=staged:
                ap.error("Retained staging table files do not match stage_metadata.json.")
            if a.replication_sequence and str(a.replication_sequence)!=str(replication):
                ap.error("Supplied replication sequence does not match retained stage metadata.")
        else:
            if a.replication_sequence is None:
                ap.error("This retained staging predates stage metadata; supply --replication-sequence explicitly.")
            if out.parent.resolve()!=archive.parent.resolve():
                ap.error("Legacy retained staging can only be resumed when --output is directly inside the supplied dump snapshot directory.")
        # A previous filtering attempt may have left generated output files. Remove only known
        # extractor outputs; unknown files are rejected above and are never touched.
        for p in existing:
            if p is not tmp and p.name in GENERATED_OUTPUTS and p.is_file():
                p.unlink()
    else:
        if existing: ap.error(f"Output directory must be empty unless --reuse-staging is supplied: {out}")
        tmp=Path(tempfile.mkdtemp(prefix=".mb-stage-",dir=out))
        staged=set()
        schema=None
        replication=None
    ok=False
    try:
        print(f"Requested MBIDs: {len(wanted):,}",flush=True)
        if not a.reuse_staging:
            schema,replication,staged=stage(archive,tmp,a.expected_schema)
        else:
            print(f"Reusing {len(staged):,} staged core tables; archive decompression skipped.",flush=True)
            if not (tmp/"stage_metadata.json").is_file():
                print("Using explicit replication sequence for legacy staging without metadata.",flush=True)
        missing_source_tables=sorted(set(C)-staged)
        if missing_source_tables: print("WARNING: source tables absent from dump: "+", ".join(missing_source_tables),flush=True)
        counts={}; primary=set(); credits=set()
        for r,_ in rows(tmp/"recording.tsv","recording"):
            gid=val(r,"recording","gid")
            if gid and gid.lower() in wanted:
                primary.add(val(r,"recording","id"))
                c=val(r,"recording","artist_credit")
                if c: credits.add(c)
        if not primary: raise ValueError("No requested MBIDs occur in this dump.")
        recids=set(primary); links=set(); works=set(); artists=set(); urls=set()
        events=set(); places=set(); areas=set(); instruments=set(); releases=set(); groups=set()
        mediums=set(); labels=set(); linktypes=set(); attrs=set()
        type_ids={k:set() for k in ("artist_type","artist_alias_type","work_type","release_status","release_packaging","release_group_primary_type","medium_format","label_type","event_type","place_type","area_type","instrument_type")}

        def rr(r):
            for c in ("entity0","entity1"):
                x=val(r,"l_recording_recording",c)
                if x and x not in primary: recids.add(x)
            x=val(r,"l_recording_recording","link")
            if x: links.add(x)
        select("l_recording_recording",tmp,out,
            lambda r: val(r,"l_recording_recording","entity0") in primary or val(r,"l_recording_recording","entity1") in primary,rr,counts)

        mbid_by_id={}
        def rec_cb(r):
            rid=val(r,"recording","id"); gid=val(r,"recording","gid"); c=val(r,"recording","artist_credit")
            if rid and gid: mbid_by_id[rid]=gid.lower()
            if c: credits.add(c)
        select("recording",tmp,out,lambda r: val(r,"recording","id") in recids,rec_cb,counts)

        def rel_cb(t,other_set,other_col):
            def cb(r):
                x=val(r,t,other_col)
                if x: other_set.add(x)
                x=val(r,t,"link")
                if x: links.add(x)
            return cb
        for t,(rec_col,other_col,kind) in REL.items():
            dest={"artist":artists,"work":works,"url":urls,"event":events,"place":places,"area":areas,"instrument":instruments,"release":releases,"release_group":groups}[kind]
            select(t,tmp,out,lambda r,t=t,rec_col=rec_col: val(r,t,rec_col) in recids,rel_cb(t,dest,other_col),counts)

        def event_place_cb(r):
            x=val(r,"l_event_place","entity1")
            if x: places.add(x)
            x=val(r,"l_event_place","link")
            if x: links.add(x)
        select("l_event_place",tmp,out,lambda r: val(r,"l_event_place","entity0") in events,event_place_cb,counts)

        def aw(r):
            x=val(r,"l_artist_work","entity0"); y=val(r,"l_artist_work","link")
            if x: artists.add(x)
            if y: links.add(y)
        select("l_artist_work",tmp,out,lambda r: val(r,"l_artist_work","entity1") in works,aw,counts)

        def tr(r):
            x=val(r,"track","medium"); y=val(r,"track","artist_credit")
            if x: mediums.add(x)
            if y: credits.add(y)
        select("track",tmp,out,lambda r: val(r,"track","recording") in recids,tr,counts)
        def medium_cb(r):
            x=val(r,"medium","release"); y=val(r,"medium","format")
            if x: releases.add(x)
            if y: type_ids["medium_format"].add(y)
        select("medium",tmp,out,lambda r: val(r,"medium","id") in mediums,medium_cb,counts)
        def rel(r):
            x=val(r,"release","release_group"); y=val(r,"release","artist_credit")
            status=val(r,"release","status"); packaging=val(r,"release","packaging")
            if x: groups.add(x)
            if y: credits.add(y)
            if status: type_ids["release_status"].add(status)
            if packaging: type_ids["release_packaging"].add(packaging)
        select("release",tmp,out,lambda r: val(r,"release","id") in releases,rel,counts)
        def group_cb(r):
            x=val(r,"release_group","artist_credit"); y=val(r,"release_group","type")
            if x: credits.add(x)
            if y: type_ids["release_group_primary_type"].add(y)
        select("release_group",tmp,out,lambda r: val(r,"release_group","id") in groups,group_cb,counts)
        select("release_label",tmp,out,lambda r: val(r,"release_label","release") in releases,
            lambda r: labels.add(val(r,"release_label","label")) if val(r,"release_label","label") else None,counts)
        def label_cb(r):
            x=val(r,"label","area"); y=val(r,"label","type")
            if x: areas.add(x)
            if y: type_ids["label_type"].add(y)
        select("label",tmp,out,lambda r: val(r,"label","id") in labels,label_cb,counts)
        select("artist_credit_name",tmp,out,lambda r: val(r,"artist_credit_name","artist_credit") in credits,
            lambda r: artists.add(val(r,"artist_credit_name","artist")) if val(r,"artist_credit_name","artist") else None,counts)
        select("artist_credit",tmp,out,lambda r: val(r,"artist_credit","id") in credits,counts=counts)
        def artist_cb(r):
            for col in ("area","begin_area","end_area"):
                x=val(r,"artist",col)
                if x: areas.add(x)
            x=val(r,"artist","type")
            if x: type_ids["artist_type"].add(x)
        select("artist",tmp,out,lambda r: val(r,"artist","id") in artists,artist_cb,counts)
        def alias_cb(r):
            x=val(r,"artist_alias","type")
            if x: type_ids["artist_alias_type"].add(x)
        select("artist_alias",tmp,out,lambda r: val(r,"artist_alias","artist") in artists,alias_cb,counts)
        select("work",tmp,out,lambda r: val(r,"work","id") in works,
            lambda r: type_ids["work_type"].add(val(r,"work","type")) if val(r,"work","type") else None,counts)
        select("isrc",tmp,out,lambda r: val(r,"isrc","recording") in recids,counts=counts)
        def country(r):
            x=val(r,"release_country","country")
            if x: areas.add(x)
        select("release_country",tmp,out,lambda r: val(r,"release_country","release") in releases,country,counts)
        select("release_unknown_country",tmp,out,lambda r: val(r,"release_unknown_country","release") in releases,counts=counts)
        select("url",tmp,out,lambda r: val(r,"url","id") in urls,counts=counts)
        select("link",tmp,out,lambda r: val(r,"link","id") in links,
            lambda r: linktypes.add(val(r,"link","link_type")) if val(r,"link","link_type") else None,counts)
        select("link_attribute",tmp,out,lambda r: val(r,"link_attribute","link") in links,
            lambda r: attrs.add(val(r,"link_attribute","attribute_type")) if val(r,"link_attribute","attribute_type") else None,counts)
        select("link_type",tmp,out,lambda r: val(r,"link_type","id") in linktypes,counts=counts)
        select("link_attribute_type",tmp,out,lambda r: val(r,"link_attribute_type","id") in attrs,counts=counts)
        select("link_attribute_credit",tmp,out,lambda r: val(r,"link_attribute_credit","link") in links and val(r,"link_attribute_credit","attribute_type") in attrs,counts=counts)
        select("link_attribute_text_value",tmp,out,lambda r: val(r,"link_attribute_text_value","link") in links and val(r,"link_attribute_text_value","attribute_type") in attrs,counts=counts)
        select("link_creditable_attribute_type",tmp,out,lambda r: val(r,"link_creditable_attribute_type","attribute_type") in attrs,counts=counts)
        select("link_text_attribute_type",tmp,out,lambda r: val(r,"link_text_attribute_type","attribute_type") in attrs,counts=counts)
        for t,ids,type_table in (("event",events,"event_type"),("place",places,"place_type"),("area",areas,"area_type")):
            def entity_cb(r,t=t,type_table=type_table):
                x=val(r,t,"type")
                if x: type_ids[type_table].add(x)
                if t=="place":
                    x=val(r,"place","area")
                    if x: areas.add(x)
            select(t,tmp,out,lambda r,t=t,ids=ids: val(r,t,"id") in ids,entity_cb,counts)
        for t,ids in type_ids.items():
            select(t,tmp,out,lambda r,t=t,ids=ids: val(r,t,"id") in ids,counts=counts)
        select("country_area",tmp,out,lambda r: val(r,"country_area","area") in areas,counts=counts)
        select("iso_3166_1",tmp,out,lambda r: val(r,"iso_3166_1","area") in areas,counts=counts)

        with (out/"recording_scope.tsv").open("w",encoding="ascii",newline="") as f:
            for rid in sorted(mbid_by_id,key=int):
                f.write(f"{rid}\t{mbid_by_id[rid]}\t{'requested' if rid in primary else 'related_one_hop'}\n")
        written=sorted(t for t,n in counts.items() if n)
        schema_lines=["-- Scoped MusicBrainz schema 31 subset; source COPY columns preserved as TEXT.","CREATE SCHEMA musicbrainz_extract;"]
        for t in written:
            cols=",\n".join(f'"{x}" text' for x in C[t])
            schema_lines.append(f'CREATE TABLE musicbrainz_extract."{t}" (\n{cols}\n);')
        schema_lines.append("CREATE TABLE musicbrainz_extract.recording_scope (source_recording_id text PRIMARY KEY, recording_mbid text NOT NULL, scope text NOT NULL);")
        (out/"schema.sql").write_text("\n\n".join(schema_lines)+"\n",encoding="utf-8")
        index_specs=[("recording","gid"),("artist","gid"),("work","gid"),("track","recording"),("medium","release"),("artist_credit_name","artist_credit"),("l_artist_recording","entity1"),("l_recording_work","entity0"),("l_artist_work","entity1"),("link_attribute","link"),("l_recording_url","entity0"),("isrc","recording")]
        idx=[f'CREATE INDEX ON musicbrainz_extract."{t}" ("{col}");' for t,col in index_specs if t in written]
        (out/"indexes.sql").write_text("\n".join(idx)+"\n",encoding="utf-8")
        load=['#!/usr/bin/env bash','set -euo pipefail','if ! printenv MB_DATABASE_URL >/dev/null; then echo "Set MB_DATABASE_URL first." >&2; exit 1; fi','HERE="$(cd "$(dirname "$0")" && pwd)"','exists="$(psql "$MB_DATABASE_URL" -X -A -t -c "SELECT EXISTS (SELECT 1 FROM information_schema.schemata WHERE schema_name = \'musicbrainz_extract\')")"','if [[ "$exists" == "t" ]]; then echo "Refusing to overwrite musicbrainz_extract." >&2; exit 1; fi','psql "$MB_DATABASE_URL" -X -v ON_ERROR_STOP=1 -f "$HERE/schema.sql"']
        for t in written: load.append(f'psql "$MB_DATABASE_URL" -X -v ON_ERROR_STOP=1 -c "\\copy musicbrainz_extract.{t} FROM \'$HERE/{t}.tsv\' WITH (FORMAT text)"')
        load += ['psql "$MB_DATABASE_URL" -X -v ON_ERROR_STOP=1 -c "\\copy musicbrainz_extract.recording_scope FROM \'$HERE/recording_scope.tsv\' WITH (FORMAT text)"','psql "$MB_DATABASE_URL" -X -v ON_ERROR_STOP=1 -f "$HERE/indexes.sql"']
        (out/"load.sh").write_text("\n".join(load)+"\n",encoding="utf-8"); (out/"load.sh").chmod(0o755)
        found=set(mbid_by_id.values()) & wanted; missing=sorted(wanted-found)
        (out/"requested_mbids.txt").write_text("\n".join(sorted(wanted))+"\n",encoding="utf-8")
        (out/"missing_mbids.txt").write_text("\n".join(missing)+("\n" if missing else ""),encoding="utf-8")
        manifest={"source":"MusicBrainz official core dump","archive":archive.name,"snapshot_id":archive.parent.name if re.fullmatch(r"\d{8}-\d{6}",archive.parent.name) else None,"archive_size_bytes":archive.stat().st_size,"schema_sequence":schema,"replication_sequence":replication,"generated_at_utc":datetime.now(timezone.utc).isoformat(),"requested_mbid_count":len(wanted),"matched_requested_mbid_count":len(found),"missing_requested_mbid_count":len(missing),"related_one_hop_recording_count":len(recids-primary),"recording_count_in_extract":len(mbid_by_id),"staged_tables":sorted(staged),"missing_source_tables":missing_source_tables,"extraction_status":"partial" if missing_source_tables else "complete","output_table_row_counts":counts,"date_policy":"MusicBrainz first-release and release dates are release evidence candidates, not session dates or proof of earliest historical issue.","identity_policy":"One-hop recording links are retained as related candidates, never auto-merged.","storage_policy":"Selected source rows are copied verbatim; no source values are promoted or normalized."}
        (out/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
        print(json.dumps({"requested":len(wanted),"matched":len(found),"missing":len(missing),"related":len(recids-primary),"tables":len(written),"rows":sum(counts.values()),"bundle":str(out)},indent=2),flush=True)
        ok=True
    finally:
        if a.keep_staging or not ok: print("Staging retained at:",tmp,flush=True)
        else: shutil.rmtree(tmp,ignore_errors=True)

if __name__=="__main__": main()
