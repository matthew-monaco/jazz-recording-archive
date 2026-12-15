#!/usr/bin/env python3
"""Match the archive's existing recordings directly against Spotify's Search API.

Only Spotify track IDs and matching evidence are persisted. Ambiguous results are
kept for review rather than silently selecting a weak candidate.
"""
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

import requests

API = "https://api.spotify.com/v1"
TOKEN_URL = "https://accounts.spotify.com/api/token"
MARKET = os.getenv("SPOTIFY_MARKET", "US")
VERSION = 2


def norm(value):
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(c for c in value if not unicodedata.combining(c)).casefold()
    return re.sub(r"[^a-z0-9]+", " ", value.replace("&", " and ")).strip()


def clean_title(value):
    value = re.sub(r"\([^)]*\)|\[[^]]*\]", " ", str(value or ""))
    value = re.sub(r"\s+-\s+.*$", "", value)
    return norm(value)


def isrcs(recording):
    values = recording.get("identifiers", {}).get("isrcs") or []
    return [x.upper() for x in values if isinstance(x, str)]


def artists_for(recording, people):
    names = []
    for credit in recording.get("credits", []):
        role = (credit.get("role") or "").casefold().replace("_", " ")
        if role not in ("artist credit", "artist_credit", "performer", "instrument", "vocal", "recording"):
            continue
        person = people.get(credit.get("personId"))
        name = (person or {}).get("name") or credit.get("creditedAs")
        if name and name not in names:
            names.append(name)
    if not names:
        names = [x.get("creditedAs") for x in recording.get("credits", []) if x.get("creditedAs")]
    return names[:3]


class Spotify:
    def __init__(self):
        cid = os.getenv("SPOTIFY_CLIENT_ID", "").strip()
        secret = os.getenv("SPOTIFY_CLIENT_SECRET", "").strip()
        if not cid or not secret:
            raise RuntimeError("SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET are required")
        response = requests.post(TOKEN_URL, data={"grant_type": "client_credentials"},
                                 auth=(cid, secret), timeout=30)
        response.raise_for_status()
        self.token = response.json()["access_token"]
        self.session = requests.Session()
        self.calls = 0
        self.last_call = 0.0

    def search(self, query):
        # Conservative pacing plus bounded retries for Spotify's rate limits.
        for attempt in range(6):
            wait = 0.55 - (time.monotonic() - self.last_call)
            if wait > 0:
                time.sleep(wait)
            response = self.session.get(
                API + "/search",
                headers={"Authorization": "Bearer " + self.token},
                params={"q": query, "type": "track", "limit": 10, "market": MARKET},
                timeout=30,
            )
            self.last_call = time.monotonic()
            self.calls += 1
            if response.status_code == 401 and attempt == 0:
                raise RuntimeError("Spotify access token was rejected (HTTP 401)")
            if response.status_code == 429:
                delay = int(response.headers.get("Retry-After", "5") or 5)
                if delay > 120:
                    raise RuntimeError(f"Spotify requested a {delay}s rate-limit pause; stop and retry later")
                time.sleep(delay + 1)
                continue
            if response.status_code in (500, 502, 503, 504):
                time.sleep(min(30, 2 ** (attempt + 1)))
                continue
            response.raise_for_status()
            return response.json().get("tracks", {}).get("items", [])
        raise RuntimeError("Spotify search retries exhausted")


def evaluate(recording, track, requested_artists, use_isrc):
    title = clean_title(recording.get("title"))
    candidate_title = clean_title(track.get("name"))
    if not title or not candidate_title:
        return None
    exact_isrc = set(isrcs(recording)) & {
        str(x).upper() for x in (track.get("external_ids") or {}).get("isrc", [])
    }
    title_ok = title == candidate_title or title.startswith(candidate_title + " ") or candidate_title.startswith(title + " ")
    track_artists = [norm(x.get("name")) for x in track.get("artists", [])]
    artist_ok = any(
        wanted and any(wanted == actual or (len(wanted) > 3 and len(actual) > 3 and
                    (wanted in actual or actual in wanted)) for actual in track_artists)
        for wanted in requested_artists
    )
    if use_isrc and exact_isrc:
        score = 100
        evidence = ["ISRC exact match"]
        method = "isrc"
    else:
        if not title_ok or not artist_ok:
            return None
        score = 40 if title == candidate_title else 25
        evidence = ["title match", "artist match"]
        method = "title_artist"
        album_names = [clean_title(x.get("title")) for x in recording.get("releases", [])]
        candidate_album = clean_title((track.get("album") or {}).get("name"))
        if candidate_album and any(a and (a == candidate_album or
                (len(a) >= 5 and a in candidate_album) or
                (len(candidate_album) >= 5 and candidate_album in a)) for a in album_names):
            score += 25
            evidence.append("album match")
            method = "title_artist_album"
        rec_years = []
        for release in recording.get("releases", []):
            year = re.match(r"\d{4}", release.get("date") or "")
            if year:
                rec_years.append(int(year.group(0)))
        spotify_year = re.match(r"\d{4}", ((track.get("album") or {}).get("release_date") or ""))
        if spotify_year and rec_years:
            delta = min(abs(int(spotify_year.group(0)) - year) for year in rec_years)
            if delta == 0:
                score += 10
                evidence.append("release year agrees")
            elif delta == 1:
                score += 5
                evidence.append("release year within one year")
    return {
        "trackId": track.get("id"), "score": score, "method": method,
        "evidence": evidence,
    }


def match_one(spotify, recording, people):
    artist_names = artists_for(recording, people)
    artist_norms = [norm(x) for x in artist_names if norm(x)]
    all_tracks = {}
    queries = []
    for code in isrcs(recording)[:2]:
        queries.append(("isrc:" + code, True))
    title = (recording.get("title") or "").replace('"', " ").replace("'", " ")
    for artist in artist_names[:2]:
        artist = artist.replace('"', " ").replace("'", " ")
        queries.append((f'track:"{title}" artist:"{artist}"', False))
    if artist_names:
        queries.append((f'{title} {artist_names[0]}', False))
    errors = []
    for query, by_isrc in queries:
        try:
            for track in spotify.search(query):
                if track.get("id"):
                    candidate = evaluate(recording, track, artist_norms, by_isrc)
                    if candidate:
                        old = all_tracks.get(candidate["trackId"])
                        if old is None or candidate["score"] > old["score"]:
                            candidate["queryType"] = "isrc" if by_isrc else "text"
                            all_tracks[candidate["trackId"]] = candidate
            # An exact ISRC result is sufficient to stop broadening.
            if by_isrc and any(x["score"] == 100 for x in all_tracks.values()):
                break
        except Exception as exc:
            errors.append(str(exc)[:180])
            if "rate-limit pause" in str(exc) or "retries exhausted" in str(exc):
                raise
    ranked = sorted(all_tracks.values(), key=lambda x: (-x["score"], x["trackId"]))
    if not ranked:
        return {
            "status": "lookup_error" if errors else "not_found",
            "note": "; ".join(errors) if errors else "Spotify searches completed; no candidate met title and artist checks.",
        }
    # Keep alternatives and do not auto-select close-scoring candidates.
    top = ranked[0]
    near = [x for x in ranked if top["score"] - x["score"] < 8]
    matches = [
        {"trackId": x["trackId"], "confidenceRank": i + 1, "score": x["score"],
         "method": x["method"], "evidence": x["evidence"], "rankingSource": "local Spotify candidate scoring"}
        for i, x in enumerate(ranked[:5])
    ]
    common = {
        "candidateTrackIds": [x["trackId"] for x in ranked[:5]],
        "candidateMatches": matches,
        "suggestedTrackId": top["trackId"],
        "source": "Spotify Web API Search",
        "rankingMethod": "ISRC exact match first; otherwise title, artist, album and release-year evidence. Close candidates are not auto-selected.",
    }
    if len(near) > 1:
        return {"status": "ambiguous", **common,
                "note": f"{len(near)} candidates are within 7 points of the top score; manual review required."}
    confidence = "high" if top["method"] == "isrc" else "medium"
    return {
        "status": "matched", "trackId": top["trackId"], "matchConfidence": confidence,
        "matchMethod": top["method"], **common,
    }


def main():
    path = Path("src/data/archive.json")
    archive = json.loads(path.read_text(encoding="utf-8"))
    recordings = archive.get("recordings", [])
    if len(recordings) != 20:
        raise RuntimeError(f"Safety check: expected exactly 20 existing recordings, found {len(recordings)}")
    people = {p["id"]: p for p in archive.get("people", [])}
    spotify = Spotify()
    checked_at = datetime.now(timezone.utc).isoformat()
    found = ambiguous = missing = errors = 0
    for i, recording in enumerate(recordings, 1):
        result = match_one(spotify, recording, people)
        result.update({
            "checkedAt": checked_at, "market": MARKET,
            "matcherVersion": VERSION, "queryCount": spotify.calls,
        })
        recording["spotify"] = result
        if result["status"] == "matched":
            found += 1
        elif result["status"] == "ambiguous":
            ambiguous += 1
        elif result["status"] == "not_found":
            missing += 1
        else:
            errors += 1
        print(f"{i:02d}/20 {recording.get('title')}: {result['status']}", flush=True)
    if found + ambiguous + missing + errors != 20:
        raise RuntimeError("Spotify result accounting did not total 20")
    archive["generatedAt"] = checked_at
    archive["sourceDataset"] = "musicbrainz-metadata+direct-spotify-search-v2"
    path.write_text(json.dumps(archive, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"SUMMARY: matched={found}, ambiguous={ambiguous}, not_found={missing}, errors={errors}, searches={spotify.calls}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FATAL: {exc}", file=sys.stderr, flush=True)
        sys.exit(1)
