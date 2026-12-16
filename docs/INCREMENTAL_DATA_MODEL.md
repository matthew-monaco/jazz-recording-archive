# Incremental archive data model

## Decision

Do not replace the current archive or restart collection. Keep src/data/archive.json as the website-facing export and preserve its stable recording IDs. Introduce a separate, additive evidence layer and generate the site export from it over time.

The first migration should be reversible: import the current archive as a baseline, write a manifest recording its commit and checksum, and keep the original JSON unchanged until the new export has passed validation.

## Recommended layers

1. Current site export — src/data/archive.json. This remains the read-optimized format consumed by the React app.
2. Append-only evidence ledger — newline-delimited JSON assertions, partitioned by source and/or import date. Git-friendly, reviewable, and suitable for incremental commits.
3. Build-time SQLite index — rebuilt from the ledger for fast joins, deduplication candidates, and report generation. Treat this as a disposable index, not the authoritative store.
4. Review decisions — explicit, versioned human decisions linking or separating entities. Never infer a merge merely from title, artist, duration, or a similarity score.

## Identity rules

- Preserve every existing archive recording ID as its stable internal ID.
- Store MusicBrainz, ISRC, Spotify, Discogs, and other IDs as typed external identifiers with source and scope.
- Keep composition, session, performance/recording, release, and release appearance as distinct entities.
- A release appearance links a recording to a particular release/track position. It does not imply that the release is the first issue.
- A MusicBrainz recording MBID is a source identity, not proof that two different MBIDs are the same historical take.
- Unknown identity remains unresolved; candidate links are stored separately from confirmed links.

## Assertion format

Each source claim is a separate assertion with at least:

- assertion ID (deterministic and idempotent)
- entity type and stable internal entity ID
- field name and asserted value
- source name, source record ID, and source URL
- retrieval timestamp and source snapshot/commit
- confidence/status and optional note
- supersedes/contradicts links when applicable

If two sources disagree about a session date, both assertions remain. A reviewed display value is a separate resolution decision pointing to the assertions that support it. New imports add evidence; they do not overwrite old claims.

## Idempotent imports

For a repeated import of the same source snapshot, the importer should recognize the same assertion ID and avoid duplicating it. If a source changes its value later, the changed value produces a new assertion; the old assertion remains available for audit. Store source snapshot commit/checksum so a build is reproducible.

## Suggested SQLite tables

- recordings — stable archive identity and display metadata
- compositions — musical works
- sessions — historically situated recording sessions
- performances — a particular performance/take/recording
- release_appearances — release, medium, track position, country, date, label/catalogue data
- people and person_identifiers
- credits — person, entity, role, instrument, source assertion
- identifiers — typed external IDs and their entity scope
- source_assertions — append-only claims
- entity_links — candidate or confirmed links between source entities and archive entities
- review_decisions — who/what was reviewed, decision, rationale, timestamp, and supporting assertions

SQLite is rebuilt from the JSONL ledger at the start of each workflow. It provides indexes and joins without making a binary database file the only copy of the archive's history.

## Safe update sequence

1. Download the pinned source snapshot.
2. Import only new/changed source assertions into the ledger.
3. Rebuild SQLite and indexes.
4. Generate candidate links and a review report.
5. Apply only explicit reviewed decisions.
6. Generate a candidate archive.json export.
7. Run schema, referential-integrity, no-loss, and duplicate tests.
8. Compare candidate export with the live export.
9. Publish only after explicit approval.

The first crosswalk workflow deliberately stops before steps 2, 5, and 9: it is read-only and cannot change the site data.

## Why this is preferable

- It retains the work already done and the current site contract.
- Better source choices can be added later without a destructive rebuild.
- Corrections are traceable; conflicting historical claims are not erased.
- A new importer can coexist with the old one until it proves itself.
- SQLite can be replaced by PostgreSQL or another engine later because the evidence ledger and entity model are not tied to one database engine.

## First incremental pilot

The two-recording pilot is deliberately limited to Ko-Ko and I Know You Know, which the crosswalk identified by exact MusicBrainz recording ID. It uses the pinned Jazz Search compact snapshot and never searches by title alone.

The pilot writes three review artifacts: a candidate archive export, a JSONL file of deterministic source assertions, and a report. It adds Jazz Search evidence under an additive `externalEvidence.jazzSearch` property and appends a source reference. It does not replace existing credits, recording dates, release appearances, identifiers, or stable archive IDs. Assertions are marked `source_assertion_not_reviewed`; they are not silently promoted to verified facts.

The import is idempotent for the same pinned snapshot: the same evidence entry and assertion IDs are generated on repeat runs. The workflow has read-only repository permissions, does not commit the candidate, and does not deploy. A successful pilot demonstrates safe evidence ingestion, not approval to publish the candidate.


## Date and release-title semantics in the incremental pilot

The Jazz Search compact export uses `yk=0` when it derives a year from a MusicBrainz relationship whose type contains the word "record" and whose target is a place, event, or area. That is a **recording-related year clue**, not a verified session date. The pilot stores it as `recordingRelatedYearClue` with year precision and an unreviewed status; it never writes it to the archive's `recordingDate` field.

When `yk=1`, the exported year is taken from the recording's first-release-date or the release date as a fallback. The pilot stores this only as `releaseYearFallback`. It must not be used as a recording date.

The compact export's `al` value is the selected/earliest-dated release title in that crawl. The pilot records it as `candidateReleaseTitle`, not `originalRelease` or `firstIssue`. It lacks the full issue-level evidence needed to establish an original pressing, country, label/catalogue number, or exact first-issue date.

Person names in the compact export may include a life-date suffix. The pilot preserves the exact source label and separately derives a display-only name for readability. It does not create structured birth/death assertions from those labels. The compact export also contains no duration, so it cannot contribute duration-based identity evidence.


## Conflict and accumulation pilot

The next isolated test exercises the append-only ledger rule with two source assertions about the same recording and field that disagree. The importer must retain both values, deduplicate a repeated assertion by its deterministic ID, and emit a `conflict_requires_review` item. It must not choose a winner or rewrite the display value.

Assertions carry the stable archive `entityId` in addition to the source record ID. This allows assertions from different sources and source-specific record IDs to be grouped against the same archive entity. The test uses synthetic competing claims; it does not assert that either value is historically correct.

The generated report includes conflict counts and conflict details. The candidate archive remains an additive evidence-only output; nothing is published.


The workflow now emits a separate, explicitly synthetic conflict fixture. It contains two different session-date claims for one synthetic recording. The expected result is two retained assertions, one `conflict_requires_review` item, and no selected winner. This fixture is kept separate from the real candidate archive and source ledger so test data cannot be mistaken for jazz-history evidence.
