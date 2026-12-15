#!/usr/bin/env python3
"""Direct Spotify matching for the Jazz Recording Archive's existing recordings.

Uses Spotify's Client Credentials API directly (no MetaBrainz cross-reference).
MusicBrainz is queried only to enrich missing ISRCs. Search failures remain
lookup_error; not_found_on_spotify is written only after successful searches.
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

ARCHIVE_PATH = Path("src/data/archive.json")
SPOTIFY_TOKEN_URL = "https://accounts.spotify.com/api/token"
SPOTIFY_SEARCH_URL = "https://api.spotify.com/v1/search"
MB_URL = "https://musicbrainz.org/ws/2"
MARKET = os.environ.get("SPOTIFY_MARKET", "US").upper()
MATCHER_VERSION = 2
USER_AGENT = "JazzRecordingArchive/1.0 (direct Spotify matching pilot)"
_last_mb_request = 0.0


class LookupDeferred(Exception):
    pass


def log(message):
    print(message, flush=True)


def norm(value):
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(ch for ch in value if not unicodedata.combining(ch)).casefold()
    return re.sub(r"[^a-z0-9]+", " ", value.replace("&", " and ")).strip()


def clean_title(value):
    value = re.sub(r"\([^)]*\)|\[[^]]*\]", " ", value or "")
    value = re.sub(
        r"\s-\s(?=.*\b(remaster|mono|stereo|version|take|live|edit|mix|"
        r"rehears|altern|demo|outtake|bonus|session|rvg)\b).*$", "", value, flags=re.I
    )
    return norm(value)


def version_flags(*values):
    value = " ".join(values).casefold()
    return {
        "live": bool(re.search(r"\b(live|in concert)\b", value)),
        "alternate": bool(re.search(
            r"\b(take\s*\d+|alt(?:ernate)?\.?(?:\s+take)?|rehearsal|outtakes?|"
            r"demo|false start|breakdown|unissued|unreleased)\b", value
        )),
    }


def mb_get_isrcs(session, recording):
    global _last_mb_request
    mbid = (recording.get("identifiers") or {}).get("musicbrainz") or recording.get("id")
    if not mbid:
        return [], "No MusicBrainz recording ID is available for ISRC enrichment."
    wait = 1.1 - (time.monotonic() - _last_mb_request)
    if wait > 0:
        time.sleep(wait)
    response = session.get(
        f"{MB_URL}/recording/{mbid}",
        params={"fmt": "json", "inc": "isrcs"},
        timeout=40,
    )
    _last_mb_request = time.monotonic()
    response.raise_for_status()
    payload = response.json()
    codes = []
    for value in payload.get("isrcs") or []:
        code = re.sub(r"[^A-Z0-9]", "", str(value).upper())
        if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}\d{7}", code):
            codes.append(code)
    return list(dict.fromkeys(codes)), None


class Spotify:
    def __init__(self, client_id, client_secret):
        self.session = requests.Session()
        self.client_id = client_id
        self.client_secret = client_secret
        self.token = None
        self.token_expires = 0
        self.next_search_at = 0.0
        self.cache = {}
        self.search_count = 0

    def get_token(self):
        if self.token and time.time() < self.token_expires - 60:
            return self.token
        response = requests.post(
            SPOTIFY_TOKEN_URL,
            data={"grant_type": "client_credentials"},
            auth=(self.client_id, self.client_secret),
            timeout=30,
        )
        if response.status_code != 200:
            raise RuntimeError(
                f"Spotify token request failed: HTTP {response.status_code} "
                f"{response.text[:250]}"
            )
        payload = response.json()
        self.token = payload["access_token"]
        self.token_expires = time.time() + int(payload.get("expires_in", 3600))
        return self.token

    def search(self, query, offset=0):
        key = (query, offset)
        if key in self.cache:
            return self.cache[key]
        for attempt in range(6):
            wait = self.next_search_at - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self.next_search_at = time.monotonic() + 0.65
            response = self.session.get(
                SPOTIFY_SEARCH_URL,
                params={
                    "q": query, "type": "track", "limit": 10,
                    "offset": offset, "market": MARKET,
                },
                headers={"Authorization": "Bearer " + self.get_token()},
                timeout=35,
            )
            self.search_count += 1
            if response.status_code == 200:
                tracks = response.json().get("tracks", {}).get("items", [])
                self.cache[key] = tracks
                return tracks
            if response.status_code == 401:
                self.token = None
                continue
            if response.status_code == 429:
                try:
                    retry_after = int(response.headers.get("Retry-After", "5"))
                except ValueError:
                    retry_after = 5
                if retry_after > 120:
                    raise LookupDeferred(
                        f"Spotify requested a {retry_after}s cooldown; stopping politely."
                    )
                log(f"  Spotify rate limit: waiting {retry_after + 1}s")
                time.sleep(retry_after + 1)
                continue
            if response.status_code in (500, 502, 503, 504):
                time.sleep(3 * (attempt + 1))
                continue
            raise RuntimeError(
                f"Spotify search failed: HTTP {response.status_code} "
                f"{response.text[:250]}"
            )
        raise RuntimeError("Spotify search retries exhausted")


def get_artists(recording, people_by_id):
    names = []
    for credit in recording.get("credits") or []:
        role = (credit.get("role") or "").casefold().replace("_", " ")
        if role not in {
            "artist credit", "performer", "performing", "instrument", "vocal",
            "album artist", "recording",
        }:
            continue
        person = people_by_id.get(credit.get("personId"))
        if person:
            name = person.get("name")
            if name and name not in names:
                names.append(name)
        credited_as = credit.get("creditedAs")
        if credited_as and credited_as not in names:
            names.append(credited_as)
    return names[:8]


def artist_match(wanted, spotify_artists):
    wanted_norm = [norm(x) for x in wanted if norm(x)]
    actual_norm = [norm(x.get("name")) for x in spotify_artists or []]
    exact = any(w == a for w in wanted_norm for a in actual_norm)
    contains = any(
        len(w) >= 5 and len(a) >= 5 and (w in a or a in w)
        for w in wanted_norm for a in actual_norm
    )
    return exact or contains, exact


def album_match(releases, spotify_album):
    actual = clean_title((spotify_album or {}).get("name"))
    if not actual:
        return False
    for release in releases or []:
        wanted = clean_title(release.get("title"))
        if wanted and (
            wanted == actual or
            (len(wanted) >= 6 and wanted in actual) or
            (len(actual) >= 6 and actual in wanted)
        ):
            return True
    return False


def score_candidate(recording, track, wanted_artists, isrcs):
    external_isrc = re.sub(
        r"[^A-Z0-9]", "", str((track.get("external_ids") or {}).get("isrc") or "").upper()
    )
    exact_isrc = bool(external_isrc and external_isrc in isrcs)
    title_wanted = clean_title(recording.get("title"))
    title_actual = clean_title(track.get("name"))
    exact_title = bool(title_wanted and title_wanted == title_actual)
    close_title = bool(
        title_wanted and title_actual and (
            title_wanted.startswith(title_actual + " ") or
            title_actual.startswith(title_wanted + " ")
        )
    )
    artist_ok, artist_exact = artist_match(wanted_artists, track.get("artists"))
    album_ok = album_match(recording.get("releases"), track.get("album"))
    if not exact_isrc and not (exact_title or close_title) :
        return None
    if not exact_isrc and not artist_ok:
        return None

    score = 0
    evidence = []
    if exact_isrc:
        score += 100
        evidence.append("Exact ISRC")
    if exact_title:
        score += 55
        evidence.append("Exact normalized title")
    elif close_title:
        score += 40
        evidence.append("Very close title")
    if artist_exact:
        score += 35
        evidence.append("Exact artist")
    elif artist_ok:
        score += 25
        evidence.append("Artist name overlap")
    if album_ok:
        score += 30
        evidence.append("Album/release title agrees")

    duration = recording.get("durationMs")
    track_duration = track.get("duration_ms")
    if duration and track_duration and abs(int(duration) - int(track_duration)) <= 2500:
        score += 8
        evidence.append("Duration within 2.5 seconds")

    wanted_flags = version_flags(recording.get("title"), recording.get("disambiguation", ""))
    actual_flags = version_flags(
        track.get("name", ""), (track.get("album") or {}).get("name", "")
    )
    version_conflict = (
        wanted_flags["live"] != actual_flags["live"] or
        wanted_flags["alternate"] != actual_flags["alternate"]
    )
    if version_conflict and not exact_isrc:
        score -= 25
        evidence.append("Possible live/alternate-version mismatch")

    return {
        "trackId": track.get("id"),
        "score": score,
        "exactIsrc": exact_isrc,
        "exactTitle": exact_title,
        "artistMatch": artist_ok,
        "artistExact": artist_exact,
        "albumMatch": album_ok,
        "versionConflict": version_conflict,
        "evidence": evidence,
    }


def queries_for(recording, wanted_artists, isrcs):
    queries = []
    for code in isrcs[:3]:
        queries.append(("isrc:" + code, "isrc"))
    title = (recording.get("title") or "").replace('"', " ").replace("'", " ")
    for artist in wanted_artists[:3]:
        clean_artist = artist.replace('"', " ").replace("'", " ")
        queries.append((f'track:"{title}" artist:"{clean_artist}"', "title_artist"))
    if wanted_artists:
        queries.append((f'{title} {wanted_artists[0]}', "broad_title_artist"))
    for release in (recording.get("releases") or [])[:2]:
        album = (release.get("title") or "").replace('"', " ")
        if album and wanted_artists:
            queries.append((f'{title} {album} {wanted_artists[0]}', "title_album_artist"))
    # Preserve query order while avoiding duplicate API calls.
    seen = set()
    return [(q, method) for q, method in queries if q and not (q in seen or seen.add(q))]


def match_recording(spotify, recording, people_by_id, mb_session):
    isrcs = list((recording.get("identifiers") or {}).get("isrcs") or [])
    isrc_note = None
    if not isrcs:
        try:
            isrcs, isrc_note = mb_get_isrcs(mb_session, recording)
        except requests.RequestException as exc:
            isrc_note = f"MusicBrainz ISRC enrichment failed: {str(exc)[:180]}"
    recording.setdefault("identifiers", {})["isrcs"] = isrcs

    wanted_artists = get_artists(recording, people_by_id)
    candidates = {}
    queries = queries_for(recording, wanted_artists, isrcs)
    for query, method in queries:
        items = spotify.search(query, 0)
        # Structured searches can return a full first page; inspect page two as well.
        if method == "title_artist" and len(items) == 10:
            items = items + spotify.search(query, 10)
        for track in items:
            scored = score_candidate(recording, track, wanted_artists, isrcs)
            if not scored:
                continue
            old = candidates.get(scored["trackId"])
            if old is None or scored["score"] > old["score"]:
                scored["method"] = method
                candidates[scored["trackId"]] = scored

    ranked = sorted(candidates.values(), key=lambda x: (x["score"], x["exactIsrc"], x["albumMatch"]), reverse=True)
    top = ranked[0] if ranked else None
    checked = datetime.now(timezone.utc).isoformat()
    result = {
        "source": "Spotify Web API direct search",
        "checkedAt": checked,
        "market": MARKET,
        "matcherVersion": MATCHER_VERSION,
        "queryCount": len(queries),
        "isrcs": isrcs,
    }
    if isrc_note:
        result["isrcNote"] = isrc_note
    if not top:
        result.update({
            "status": "not_found_on_spotify",
            "note": "Spotify searches completed successfully; no candidate met the title/artist or exact-ISRC matching rules.",
        })
        return result

    result["candidateMatches"] = [
        {
            "trackId": item["trackId"],
            "confidenceRank": rank,
            "rankingSource": "Direct Spotify API candidate scoring",
            "score": item["score"],
            "method": item["method"],
            "evidence": item["evidence"],
        }
        for rank, item in enumerate(ranked[:5], start=1)
    ]
    # A match is accepted only with an exact ISRC, or with title + artist + album agreement.
    strong = top["exactIsrc"] or (top["exactTitle"] and top["artistMatch"] and top["albumMatch"])
    close_competitor = (
        len(ranked) > 1 and not top["exactIsrc"] and
        ranked[1]["score"] >= top["score"] - 8
    )
    if strong and not close_competitor:
        result.update({
            "status": "matched",
            "trackId": top["trackId"],
            "matchConfidence": "high" if top["exactIsrc"] else "medium",
            "matchMethod": "exact_isrc" if top["exactIsrc"] else "title_artist_album",
            "note": "Automatically accepted using " + (
                "an exact ISRC match." if top["exactIsrc"] else
                "agreement on normalized title, artist and album/release."
            ),
        })
    else:
        result.update({
            "status": "ambiguous",
            "suggestedTrackId": top["trackId"],
            "note": (
                "Plausible Spotify candidates found, but evidence is insufficient "
                "for automatic acceptance. Review the candidate links before playback."
            ),
        })
    return result


def main():
    client_id = os.environ.get("SPOTIFY_CLIENT_ID", "").strip()
    client_secret = os.environ.get("SPOTIFY_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        log("ERROR: Add SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET as repository Actions secrets.")
        return 2
    if not ARCHIVE_PATH.is_file():
        log(f"ERROR: {ARCHIVE_PATH} not found.")
        return 2

    archive = json.loads(ARCHIVE_PATH.read_text(encoding="utf-8"))
    recordings = archive.get("recordings") or []
    people_by_id = {p["id"]: p for p in archive.get("people") or []}
    if len(recordings) != 20:
        log(f"ERROR: Expected exactly 20 recordings, found {len(recordings)}. Refusing to modify archive.")
        return 2

    spotify = Spotify(client_id, client_secret)
    # Validate credentials before making any archive changes.
    spotify.get_token()
    mb_session = requests.Session()
    mb_session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})

    counts = {}
    deferred = False
    for index, recording in enumerate(recordings, start=1):
        log(f"[{index}/20] {recording.get('title')} — direct Spotify search")
        try:
            recording["spotify"] = match_recording(spotify, recording, people_by_id, mb_session)
        except LookupDeferred as exc:
            deferred = True
            recording["spotify"] = {
                "status": "lookup_error",
                "source": "Spotify Web API direct search",
                "checkedAt": datetime.now(timezone.utc).isoformat(),
                "market": MARKET,
                "matcherVersion": MATCHER_VERSION,
                "note": str(exc) + " This recording and later recordings need another run.",
            }
            for remaining in recordings[index:]:
                remaining["spotify"] = {
                    "status": "lookup_error",
                    "source": "Spotify Web API direct search",
                    "checkedAt": datetime.now(timezone.utc).isoformat(),
                    "market": MARKET,
                    "matcherVersion": MATCHER_VERSION,
                    "note": "Not searched because Spotify requested a cooldown during this run; retry later.",
                }
            break
        except (requests.RequestException, RuntimeError, ValueError, KeyError) as exc:
            recording["spotify"] = {
                "status": "lookup_error",
                "source": "Spotify Web API direct search",
                "checkedAt": datetime.now(timezone.utc).isoformat(),
                "market": MARKET,
                "matcherVersion": MATCHER_VERSION,
                "note": f"Search could not be completed: {str(exc)[:220]}",
            }
        status = recording["spotify"]["status"]
        counts[status] = counts.get(status, 0) + 1
        log(f"  result: {status}; queries: {recording['spotify'].get('queryCount', 0)}")

    archive["generatedAt"] = datetime.now(timezone.utc).isoformat()
    archive["sourceDataset"] = "canonical-musicbrainz-20-recording-pilot; direct-spotify-matcher-v2"
    ARCHIVE_PATH.write_text(json.dumps(archive, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log(f"Completed {sum(counts.values())}/20 records; Spotify API searches: {spotify.search_count}")
    log("Status totals: " + json.dumps(counts, sort_keys=True))
    if deferred:
        log("Partial run saved with lookup_error states; rerun after Spotify cooldown.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
