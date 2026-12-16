export type DatePrecision = 'day' | 'month' | 'year' | 'decade' | 'range' | 'unknown'
export type DateStatus = 'documented' | 'estimated' | 'unknown'
export type Confidence = 'high' | 'medium' | 'low' | 'unknown'
export interface HistoricalDate {
  display: string | null; start: string | null; end: string | null
  precision: DatePrecision; status: DateStatus; confidence: Confidence
  sourceIds: string[]; note?: string
}
export interface Person {
  id: string; name: string; aliases: string[]
  birthDate?: string | null; deathDate?: string | null; disambiguation?: string | null
  identifiers: { musicbrainz?: string }
}
export interface RecordingCredit {
  personId: string; role: string; instruments: string[]
  creditedAs?: string; workTitle?: string; status?: 'source_credit' | 'candidate'; source?: string
}
export interface ReleaseReference {
  releaseId: string; title: string; date?: string | null; datePrecision?: DatePrecision
  releaseGroupId?: string | null; releaseGroupFirstReleaseDate?: string | null
  country?: string | null; status?: string | null
}
export interface WorkReference {
  id: string; title: string; composerIds?: string[]; lyricistIds?: string[]
  compositionDate?: HistoricalDate; firstReleaseDate?: string | null
}
export interface SpotifyCandidate { trackId: string; confidenceRank: number; rankingSource?: string; score?: number; method?: string; evidence?: string[] }
export interface RecordingDateCandidate {
  display?: string | null; value?: string | null; start?: string | null; end?: string | null
  precision: string; status: string; confidence?: string; note?: string
  source?: string; sourceIds?: string[]; sourceUrl?: string
}
export interface Recording {
  id: string; title: string; disambiguation?: string; titleReviewFlags?: string[]
  durationMs?: number; recordingDate: HistoricalDate
  recordingDateCandidates: RecordingDateCandidate[]
  earliestReleaseDate: HistoricalDate
  earliestReleaseCandidates: { date: string; releaseGroupId?: string; releaseGroupTitle?: string; status: string; source?: string }[]
  credits: RecordingCredit[]; works: WorkReference[]
  genres: string[]; styles: string[]; releases: ReleaseReference[]
  identifiers: { musicbrainz?: string; isrcs?: string[] }
  sources: { source: string; sourceId: string; url?: string; note?: string }[]
  reviewStatus: 'unreviewed' | 'needs_review' | 'curated'
  spotify?: { status: 'not_checked' | 'matched' | 'ambiguous' | 'not_found' | 'not_found_on_spotify' | 'lookup_error'; trackId?: string; note?: string; source?: string; candidateTrackIds?: string[]; candidateMatches?: SpotifyCandidate[]; suggestedTrackId?: string; rankingMethod?: string; checkedAt?: string; market?: string; matcherVersion?: number; queryCount?: number; isrcs?: string[]; isrcNote?: string; matchConfidence?: 'high' | 'medium'; matchMethod?: string }
}
export interface ArchiveData { schemaVersion: number; generatedAt: string; sourceDataset?: string; recordings: Recording[]; people: Person[] }
