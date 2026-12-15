# Evidence-first database generator

## Purpose

This workflow is a separate research generator. It does not replace, call, modify,
or publish the existing MusicBrainz artist-browse workflow. It produces a bounded
cross-source validation artifact so we can evaluate evidence quality before scaling.

## Run it

1. Open the repository's **Actions** tab.
2. Select **Generate cross-source evidence validation sample**.
3. Choose the maximum recordings per seed artist (start with 5).
4. Select **Run workflow**.
5. When complete, download the **jazz-evidence-validation** artifact.

The workflow is manual only. It does not write to the live website, modify
`src/data/archive.json`, or commit generated data.

## What it does

- Resolves a fixed set of 12 jazz artist names to exact MusicBrainz artist identities.
  Ambiguous names are recorded for review and skipped rather than guessed.
- Browses MusicBrainz recordings and takes a small deterministic sample spread across
  the returned first-release-date ordering.
- Stores MusicBrainz titles, artist credits and first-release-date values as separate,
  source-attributed assertions. It never interprets first-release-date as a session date.
- Queries Wikidata in one batch using exact MusicBrainz artist identifiers (P434).
  Birth/death dates are retained as person candidates, not automatically verified facts.
- Searches the Library of Congress catalogue for each recording title and credited artist.
  Search hits are candidates only; they are not automatically linked to a recording or take.
- Records source roles, licence cautions, errors, limitations and review states.

## Source policy in this first version

| Source | Current role | Ingestion policy |
|---|---|---|
| MusicBrainz | Recording/person identity backbone | Core data is CC0; keep other data categories and their licences distinct |
| Wikidata | Person identity and life-date candidates | CC0; exact MusicBrainz artist identifier match; review candidates |
| Library of Congress | Historical catalogue search candidates | Check item-level rights; catalogue search is not proof of a performance match |
| DAHR | Planned historical session/master evidence | Do not bulk-copy or scrape until reuse and access terms are clear |
| Discogs | Planned release/edition corroboration | API and dump terms differ; no persistent API bulk ingestion in this version |

## Evidence model

Each assertion records:

- Entity type and entity identifier
- Field and value
- Source and source-record identifier
- Source URL and retrieval timestamp
- Evidence type
- Confidence and review status
- A note explaining what the assertion does—and does not—establish

Candidate matches are stored separately from assertions about canonical entities. This
prevents a search result or similarly titled recording from becoming a false fact.

Review statuses used by this prototype include `unreviewed`,
`candidate_requires_review`, and `unknown`. A future curation layer can add
`verified`, `probable`, and `conflicting` without changing the raw evidence.

## Known limitations

- The artist seed list is a small validation sample, not a complete jazz census.
- Artist credits are not assumed to be complete session personnel.
- The initial MusicBrainz browse is capped at 100 returned rows per artist before
  deterministic sampling; it is not a full artist discography export.
- Library of Congress search candidates may be unrelated editions or similarly titled
  works; human review is required.
- DAHR integration is intentionally deferred pending permitted access/reuse review.
- Discogs is intentionally deferred pending a clear policy for persistent storage and
  redistribution.
- No external value is automatically promoted to a verified recording date, earliest
  issue date, personnel credit or instrument credit.

## Why this is separate

The existing MusicBrainz artist-browse workflow remains untouched. This generator has
its own script, workflow name and artifact name. Do not remove the older workflow unless
the project owner explicitly approves that change after reviewing the comparison.
